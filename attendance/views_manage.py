import csv
import io
from urllib.parse import urlencode

from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import user_passes_test
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.contrib import messages
from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone

from .importer import add_student, import_text, sync_class
from .reports import recent_activity, school_summary
from .roles import ROLE_LABELS, role_of
from .timetable import import_slots, parse_time
from .models import (WEEKDAYS, Attendance, ClassGroup, ClassSession, Course, Department, PasswordRequest, Semester,
                     Setting, Student, TimetableSlot)

admin_only = user_passes_test(lambda u: u.is_superuser, login_url="login")
User = get_user_model()


def lecturers_qs():
    return User.objects.filter(is_superuser=False, student=None).order_by("username")


def pick(value):
    """A posted id as a number, or 0 when it is empty or not a number."""
    return int(value) if value and value.isdecimal() else 0


def split_department(text):
    """Takes the 'department' column out of an import file, so the importer sees the columns it knows.
    Returns the cleaned text and {admission number: department name}."""
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        return text, {}
    header = [h.strip().lower() for h in rows[0]]
    if "department" not in header or "admission_number" not in header:
        return text, {}
    d, a = header.index("department"), header.index("admission_number")
    found = {}
    for row in rows[1:]:
        if len(row) > max(d, a) and row[a].strip() and row[d].strip():
            found[row[a].strip().upper()] = row[d].strip()
    out = io.StringIO()
    csv.writer(out).writerows([[c for i, c in enumerate(row) if i != d] for row in rows])
    return out.getvalue(), found


def apply_departments(found):
    count = 0
    for number, name in found.items():
        dept = Department.objects.filter(name__iexact=name).first() or Department.objects.create(name=name)
        count += Student.objects.filter(admission_number=number).update(department=dept)
    return count


@admin_only
def overview(request):
    today = timezone.localdate()
    stats = [
        ("Departments", Department.objects.count()),
        ("Lecturers", lecturers_qs().count()),
        ("Courses", Course.objects.count()),
        ("Students", Student.objects.count()),
        ("Registered", Student.objects.exclude(user=None).count()),
        ("Sessions today", ClassSession.objects.filter(starts_at__date=today).count()),
        ("Check-ins today", Attendance.objects.filter(scanned_at__date=today).count()),
    ]
    return render(request, "attendance/manage.html", {
        "stats": stats, "tab": "overview", "report": school_summary(),
        "activity": recent_activity(Course.objects.all()),
        "heads": Department.objects.exclude(head=None).select_related("head")})


@admin_only
def departments(request):
    if request.method == "POST":
        action = request.POST.get("action")
        dept = Department.objects.filter(pk=pick(request.POST.get("department"))).first()
        if action == "add":
            name = request.POST.get("name", "").strip()
            if not name or Department.objects.filter(name__iexact=name).exists():
                messages.error(request, "Enter a department name that doesn't exist yet.")
            else:
                Department.objects.create(name=name)
                messages.success(request, f"{name} added.")
        elif action == "head" and dept:
            dept.head = lecturers_qs().filter(pk=pick(request.POST.get("head"))).first()
            dept.save()
            messages.success(request, f"Head of {dept.name}: "
                                      f"{(dept.head.get_full_name() or dept.head.username) if dept.head else 'nobody'}.")
        elif action == "delete" and dept:
            dept.delete()
            messages.success(request, "Department deleted. Its courses and students are kept, without a department.")
        return redirect("manage_departments")
    return render(request, "attendance/manage_departments.html", {
        "items": Department.objects.select_related("head"), "lecturers": lecturers_qs(),
        "tab": "departments"})


@admin_only
def passwords(request):
    """The administrator sets a new password for any lecturer, head of department or student."""
    query = ((request.POST.get("q") if request.method == "POST" else request.GET.get("q")) or "").strip()
    if request.method == "POST":
        user = User.objects.filter(pk=pick(request.POST.get("user")), is_superuser=False).first()
        student = Student.objects.filter(user=user).first() if user else None
        if not user:
            messages.error(request, "That account was not found.")
        elif request.POST.get("action") == "reset":
            if not student:
                messages.error(request, "Only students can be reset to their admission number.")
            else:
                user.set_password(student.admission_number)
                user.save()
                student.must_change_password = True
                student.save()
                PasswordRequest.objects.filter(user=user, done=False).update(done=True)
                messages.success(request, f"{student.full_name}'s password is now their admission number. "
                                          "They must choose a new one when they log in.")
        elif request.POST.get("action") == "dismiss":
            PasswordRequest.objects.filter(user=user, done=False).update(done=True)
            messages.success(request, "Request dismissed.")
        else:
            password = request.POST.get("password", "")
            try:
                validate_password(password, user)
            except ValidationError as problem:
                messages.error(request, " ".join(problem.messages))
            else:
                user.set_password(password)
                user.save()
                if student:
                    student.must_change_password = bool(request.POST.get("force"))
                    student.save()
                PasswordRequest.objects.filter(user=user, done=False).update(done=True)
                messages.success(request, f"New password saved for {student.full_name if student else user.first_name or user.username}.")
        return redirect(reverse("manage_passwords") + (f"?{urlencode({'q': query})}" if query else ""))
    people = User.objects.filter(is_superuser=False).select_related("student").order_by("first_name", "username")
    if query:
        people = people.filter(Q(username__icontains=query) | Q(first_name__icontains=query)
                               | Q(last_name__icontains=query) | Q(student__full_name__icontains=query)
                               | Q(student__admission_number__icontains=query))
    else:
        people = people.filter(Q(student=None) | Q(reset_requests__done=False)).distinct()
    pending = {r.user_id: r for r in PasswordRequest.objects.filter(done=False)}
    rows = []
    for person in people[:30]:
        student = getattr(person, "student", None)
        rows.append({"user": person, "student": student, "role": ROLE_LABELS[role_of(person)],
                     "request": pending.get(person.pk),
                     "name": student.full_name if student else (person.get_full_name() or person.username)})
    rows.sort(key=lambda r: r["request"] is None)  # people waiting for a reset come first
    return render(request, "attendance/manage_passwords.html", {
        "rows": rows, "query": query, "tab": "passwords", "waiting": len(pending)})


@admin_only
def lecturers(request):
    error = ""
    if request.method == "POST":
        username, password = request.POST["username"].strip(), request.POST["password"]
        try:
            if not username or User.objects.filter(username=username).exists():
                raise ValidationError("That username is empty or already taken.")
            validate_password(password)
            User.objects.create_user(username=username, password=password,
                                     first_name=request.POST.get("name", "").strip())
        except ValidationError as problem:
            error = " ".join(problem.messages)
    return render(request, "attendance/manage_lecturers.html",
                  {"items": lecturers_qs(), "error": error, "tab": "lecturers"})


@admin_only
def courses(request):
    error = ""
    if request.method == "POST":
        if request.POST.get("action") == "department":
            course = Course.objects.filter(pk=pick(request.POST.get("course"))).first()
            if course:
                course.department = Department.objects.filter(pk=pick(request.POST.get("department"))).first()
                course.save()
                messages.success(request, f"{course.code} saved.")
            return redirect("manage_courses")
        code = request.POST["code"].strip()
        lecturer = lecturers_qs().filter(pk=request.POST.get("lecturer")).first()
        if not code or not lecturer or Course.objects.filter(code=code).exists():
            error = "Enter a new course code and pick a lecturer."
        else:
            Course.objects.create(code=code, name=request.POST["name"].strip(), lecturer=lecturer,
                                  department=Department.objects.filter(pk=pick(request.POST.get("department"))).first())
    return render(request, "attendance/manage_courses.html", {
        "items": Course.objects.select_related("lecturer", "department"), "lecturers": lecturers_qs(),
        "departments": Department.objects.all(), "error": error, "tab": "courses"})


@admin_only
def students(request):
    if request.method == "POST":
        if request.POST.get("action") == "add":
            number = request.POST.get("admission_number", "").strip().upper()
            name = request.POST.get("full_name", "").strip()
            ids = [i for i in request.POST.getlist("courses") if i.isdecimal()]
            chosen = list(Course.objects.filter(pk__in=ids))
            group = ClassGroup.objects.filter(pk=request.POST.get("class_group") or 0).first()
            if not (number and name and (chosen or group)):
                messages.error(request, "Admission number, full name and a class or at least one course are required.")
            else:
                student, created = add_student(number, name, chosen, group)
                dept = Department.objects.filter(pk=pick(request.POST.get("department"))).first()
                if dept:
                    student.department = dept
                    student.save()
                text = f"{student.full_name} added." if created else f"{number} already existed; courses updated."
                if student.user_id is None:
                    text += f" Registration code: {student.join_code}"
                messages.success(request, text)
        elif request.POST.get("action") == "bulk_department":
            dept = Department.objects.filter(pk=pick(request.POST.get("department"))).first()
            waiting_dept = Student.objects.filter(department=None)
            if request.POST.get("class_group"):
                waiting_dept = waiting_dept.filter(class_group_id=pick(request.POST.get("class_group")))
            if dept:
                messages.success(request, f"{waiting_dept.update(department=dept)} students moved to {dept.name}.")
            else:
                messages.error(request, "Choose a department.")
        elif request.FILES.get("file"):
            raw = request.FILES["file"].read()
            try:
                text = raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = raw.decode("cp1252")
            text, found = split_department(text)
            result = import_text(text)
            apply_departments(found)
            messages.success(request, f"{result['created']} new students added, "
                                      f"{result['existing']} already existed and were enrolled.")
            for error in result["errors"][:10]:
                messages.error(request, error)
            if len(result["errors"]) > 10:
                messages.error(request, f"...and {len(result['errors']) - 10} more problems.")
        return redirect("manage_students")
    waiting = Student.objects.filter(user=None).exclude(join_code="").order_by("admission_number")
    return render(request, "attendance/manage_students.html", {
        "courses": Course.objects.all(), "groups": ClassGroup.objects.all(), "waiting": waiting,
        "departments": Department.objects.all(), "no_department": Student.objects.filter(department=None).count(),
        "total": Student.objects.count(), "tab": "students"})


@admin_only
def students_template(request):
    code = Course.objects.values_list("code", flat=True).first() or "SD101"
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = 'attachment; filename="students_template.csv"'
    csv.writer(response).writerows([["admission_number", "full_name", "course_code", "department"],
                                    ["SD/001/2025", "Jane Wanjiku", code, "Computer Science"]])
    return response


@admin_only
def codes_csv(request):
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = 'attachment; filename="registration_codes.csv"'
    writer = csv.writer(response)
    writer.writerow(["admission_number", "full_name", "code"])
    writer.writerows(Student.objects.filter(user=None).exclude(join_code="")
                     .values_list("admission_number", "full_name", "join_code"))
    return response


@admin_only
def timetable(request):
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "semester":
            name = request.POST.get("name", "").strip()
            start, end = request.POST.get("start_date"), request.POST.get("end_date")
            if not (name and start and end) or start >= end:
                messages.error(request, "Give the semester a name, and a start date before its end date.")
            else:
                Semester.objects.create(name=name, start_date=start, end_date=end)
                messages.success(request, f"{name} is now the current semester.")
        elif action == "slot":
            course = Course.objects.filter(pk=request.POST.get("course") or 0).first()
            start, end = parse_time(request.POST.get("start", "")), parse_time(request.POST.get("end", ""))
            day = request.POST.get("weekday", "")
            if not (course and day.isdecimal() and int(day) < 7 and start and end and start < end):
                messages.error(request, "Course, weekday, and a start time before the end time are required.")
            else:
                TimetableSlot.objects.update_or_create(
                    course=course, weekday=int(day), start_time=start,
                    defaults={"end_time": end, "room": request.POST.get("room", "").strip()})
                messages.success(request, "Class added to the timetable.")
        elif action == "delete_slot":
            TimetableSlot.objects.filter(pk=request.POST.get("slot") or 0).delete()
        elif request.FILES.get("file"):
            raw = request.FILES["file"].read()
            try:
                text = raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = raw.decode("cp1252")
            result = import_slots(text)
            messages.success(request, f"{result['created']} classes added, {result['updated']} updated.")
            for error in result["errors"][:10]:
                messages.error(request, error)
        return redirect("manage_timetable")
    return render(request, "attendance/manage_timetable.html", {
        "semester": Semester.objects.filter(active=True).first(), "courses": Course.objects.all(),
        "slots": TimetableSlot.objects.select_related("course").order_by("course__code", "weekday", "start_time"),
        "weekdays": list(enumerate(WEEKDAYS)), "tab": "timetable"})


@admin_only
def timetable_template(request):
    code = Course.objects.values_list("code", flat=True).first() or "SD101"
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = 'attachment; filename="timetable_template.csv"'
    csv.writer(response).writerows([["course_code", "weekday", "start", "end", "room"],
                                    [code, "Monday", "08:00", "10:00", "Lab 2"],
                                    [code, "Thursday", "14:00", "16:00", "Lab 2"]])
    return response


@admin_only
def classes(request):
    setting = Setting.get()
    if request.method == "POST":
        action = request.POST.get("action")
        ids = [i for i in request.POST.getlist("units") if i.isdecimal()]
        group = ClassGroup.objects.filter(pk=request.POST.get("group") or 0).first()
        if action == "mode" and request.POST.get("mode") in (Setting.FIXED, Setting.CHOOSE):
            setting.mode = request.POST["mode"]
            setting.save()
            messages.success(request, f"Enrolment mode: {setting.get_mode_display()}.")
        elif action == "create":
            name = request.POST.get("name", "").strip()
            if not name or ClassGroup.objects.filter(name__iexact=name).exists():
                messages.error(request, "Enter a class name that doesn't exist yet.")
            else:
                ClassGroup.objects.create(name=name).units.set(Course.objects.filter(pk__in=ids))
                messages.success(request, f"Class {name} created.")
        elif action == "units" and group:
            before = set(group.units.values_list("pk", flat=True))
            group.units.set(Course.objects.filter(pk__in=ids))
            sync_class(group, removed=before - set(group.units.values_list("pk", flat=True)))
            messages.success(request, f"Units for {group.name} saved and its students updated.")
        elif action == "delete" and group:
            group.delete()
            messages.success(request, "Class deleted. Its students keep their current units.")
        return redirect("manage_classes")
    rows = [(g, set(g.units.values_list("pk", flat=True)), g.students.count())
            for g in ClassGroup.objects.prefetch_related("units")]
    return render(request, "attendance/manage_classes.html", {
        "setting": setting, "rows": rows, "courses": Course.objects.all(), "tab": "classes"})
