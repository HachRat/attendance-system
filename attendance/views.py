import time
from datetime import date, timedelta

from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac
from django.views.decorators.http import require_POST

from .models import Attendance, ClassSession, Course, Setting, Student
from .timetable import course_stats

QR_MINUTES = 2
BUCKET = QR_MINUTES * 60


def make_token(session_id, bucket=None):
    bucket = int(time.time() // BUCKET) if bucket is None else bucket
    mac = salted_hmac("checkin", f"{session_id}:{bucket}").hexdigest()[:20]
    return f"{session_id}-{bucket}-{mac}"


def read_token(token):
    """Returns the session id, or None. A code works for its 2 minutes plus the next 2."""
    try:
        session_id, bucket, mac = token.split("-")
        session_id, bucket = int(session_id), int(bucket)
    except ValueError:
        return None
    if bucket not in (int(time.time() // BUCKET), int(time.time() // BUCKET) - 1):
        return None
    good = make_token(session_id, bucket).rsplit("-", 1)[1]
    return session_id if constant_time_compare(mac, good) else None


def register(request):
    error = ""
    if request.method == "POST":
        number = request.POST.get("admission_number", "").strip().upper()
        password = request.POST.get("password", "")
        student = Student.objects.filter(
            admission_number=number, user=None,
            join_code=request.POST.get("code", "").strip().lower()).exclude(join_code="").first()
        User = get_user_model()
        if not student or User.objects.filter(username=number).exists():
            error = "Those details don't match, or you already have an account."
        else:
            try:
                validate_password(password)
            except ValidationError as problem:
                error = " ".join(problem.messages)
            else:
                student.user = User.objects.create_user(username=number, password=password)
                student.save()
                login(request, student.user)
                return redirect("home")
    return render(request, "attendance/register.html", {"error": error})


@login_required
def home(request):
    student = Student.objects.filter(user=request.user).first()
    courses = student.courses.all() if student else Course.objects.filter(lecturer=request.user)
    rows = [(c, course_stats(c, student), list(c.slots.all())) for c in courses]
    if student:
        return render(request, "attendance/my_attendance.html", {"student": student, "rows": rows,
                                                           "choose": Setting.get().mode == Setting.CHOOSE})
    return render(request, "attendance/dashboard.html", {"rows": rows})


@require_POST
@login_required
def start_session(request, course_id):
    course = get_object_or_404(Course, pk=course_id, lecturer=request.user)
    return redirect("session", session_id=ClassSession.objects.create(course=course).pk)


def own_session(request, session_id):
    return get_object_or_404(ClassSession, pk=session_id, course__lecturer=request.user)


@login_required
def session_page(request, session_id):
    session = own_session(request, session_id)
    if request.method == "POST":  # a student without a phone
        number = request.POST.get("admission_number", "").strip().upper()
        student = session.course.students.filter(admission_number=number).first()
        if not student:
            messages.error(request, f"No student with admission number '{number}' is enrolled in {session.course.code}.")
        else:
            _, created = Attendance.objects.get_or_create(session=session, student=student)
            messages.success(request, f"{student.full_name} marked present." if created
                             else f"{student.full_name} was already present.")
        return redirect("session", session_id=session.pk)
    return render(request, "attendance/session.html", {"session": session, "minutes": QR_MINUTES})


@login_required
def session_status(request, session_id):
    session = own_session(request, session_id)
    path = reverse("checkin", args=[make_token(session.pk)])
    return JsonResponse({
        "url": request.build_absolute_uri(path),
        "total": session.course.students.count(),
        "names": [r.student.full_name for r in
                  session.records.select_related("student").order_by("-scanned_at")],
    })


@login_required
def checkin(request, token):
    import secrets
    device = request.COOKIES.get("device") or secrets.token_hex(16)
    ok, message = False, ""
    session_id = read_token(token)
    session = ClassSession.objects.filter(pk=session_id).first() if session_id else None
    if not session:
        message = "This code has expired. Scan the screen again."
    else:
        student = session.course.students.filter(user=request.user).first()
        if not student:
            message = "You are not enrolled in this course."
        elif session.records.filter(student=student).exists():
            ok, message = True, f"You are already marked present for {session.course.code}."
        else:
            try:
                with transaction.atomic():
                    Attendance.objects.create(session=session, student=student, device=device)
                ok, message = True, f"You are present for {session.course.code}."
            except IntegrityError:
                message = "This phone has already signed in another student."
    response = render(request, "attendance/result.html", {"ok": ok, "message": message})
    response.set_cookie("device", device, max_age=31536000, httponly=True, samesite="Lax")
    return response


@login_required
def records(request, course_id):
    course = get_object_or_404(Course, pk=course_id, lecturer=request.user)
    weeks = {}
    for s in course.sessions.prefetch_related("records__student").order_by("-starts_at"):
        when = timezone.localtime(s.starts_at)
        start = when.date() - timedelta(days=when.weekday())
        week = weeks.setdefault(start, {"start": start, "end": start + timedelta(days=6), "days": {}, "count": 0})
        day = week["days"].setdefault(when.date(), {"date": when.date(), "sessions": []})
        names = sorted(r.student.full_name for r in s.records.all())
        day["sessions"].append({"time": when, "names": names})
        week["count"] += len(names)
    for week in weeks.values():
        week["days"] = list(week["days"].values())
    return render(request, "attendance/records.html",
                  {"course": course, "weeks": list(weeks.values()), "total": course.students.count()})


@require_POST
@login_required
def delete_records(request, course_id):
    course = get_object_or_404(Course, pk=course_id, lecturer=request.user)
    scope, sessions = request.POST.get("scope"), course.sessions.all()
    try:
        chosen = date.fromisoformat(request.POST.get("date", ""))
    except ValueError:
        chosen = None
    if scope == "day" and chosen:
        sessions = sessions.filter(starts_at__date=chosen)
    elif scope == "week" and chosen:
        start = chosen - timedelta(days=chosen.weekday())
        sessions = sessions.filter(starts_at__date__range=(start, start + timedelta(days=6)))
    elif scope != "all":
        return redirect("records", course_id=course.pk)
    count = sessions.count()
    sessions.delete()  # this also deletes their attendance records
    messages.success(request, f"Deleted {count} class session(s) and their records.")
    return redirect("records", course_id=course.pk)


@login_required
def my_units(request):
    student = Student.objects.filter(user=request.user).first()
    if not student or Setting.get().mode != Setting.CHOOSE:
        return redirect("home")
    if request.method == "POST":
        ids = [i for i in request.POST.getlist("units") if i.isdecimal()]
        student.courses.set(Course.objects.filter(pk__in=ids))
        messages.success(request, "Your units are saved.")
        return redirect("home")
    return render(request, "attendance/my_units.html", {
        "courses": Course.objects.select_related("lecturer"),
        "mine": set(student.courses.values_list("pk", flat=True))})
