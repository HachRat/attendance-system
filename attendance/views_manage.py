import csv

from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import user_passes_test
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone

from .importer import add_student, import_text, sync_class
from .timetable import import_slots, parse_time
from .models import WEEKDAYS, Attendance, ClassGroup, ClassSession, Course, Semester, Setting, Student, TimetableSlot

admin_only = user_passes_test(lambda u: u.is_superuser, login_url="login")
User = get_user_model()


def lecturers_qs():
    return User.objects.filter(is_superuser=False, student=None).order_by("username")


@admin_only
def overview(request):
    today = timezone.localdate()
    stats = [
        ("Lecturers", lecturers_qs().count()),
        ("Courses", Course.objects.count()),
        ("Students", Student.objects.count()),
        ("Registered", Student.objects.exclude(user=None).count()),
        ("Sessions today", ClassSession.objects.filter(starts_at__date=today).count()),
        ("Check-ins today", Attendance.objects.filter(scanned_at__date=today).count()),
    ]
    return render(request, "attendance/manage.html", {"stats": stats, "tab": "overview"})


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
        code = request.POST["code"].strip()
        lecturer = lecturers_qs().filter(pk=request.POST.get("lecturer")).first()
        if not code or not lecturer or Course.objects.filter(code=code).exists():
            error = "Enter a new course code and pick a lecturer."
        else:
            Course.objects.create(code=code, name=request.POST["name"].strip(), lecturer=lecturer)
    return render(request, "attendance/manage_courses.html", {
        "items": Course.objects.select_related("lecturer"), "lecturers": lecturers_qs(),
        "error": error, "tab": "courses"})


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
                text = f"{student.full_name} added." if created else f"{number} already existed; courses updated."
                if student.user_id is None:
                    text += f" Registration code: {student.join_code}"
                messages.success(request, text)
        elif request.FILES.get("file"):
            raw = request.FILES["file"].read()
            try:
                text = raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = raw.decode("cp1252")
            result = import_text(text)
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
        "total": Student.objects.count(), "tab": "students"})


@admin_only
def students_template(request):
    code = Course.objects.values_list("code", flat=True).first() or "SD101"
    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = 'attachment; filename="students_template.csv"'
    csv.writer(response).writerows([["admission_number", "full_name", "course_code"],
                                    ["SD/001/2025", "Jane Wanjiku", code]])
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
