import secrets

from django.contrib.auth import get_user_model, login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.password_validation import validate_password
from django.core import signing
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .models import Attendance, ClassSession, Course, Student

signer = signing.TimestampSigner(salt="checkin")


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
    if not student:
        courses = Course.objects.filter(lecturer=request.user)
        return render(request, "attendance/dashboard.html", {"courses": courses})
    rows = [(c, student.records.filter(session__course=c).count(), c.sessions.count())
            for c in student.courses.all()]
    return render(request, "attendance/my_attendance.html", {"student": student, "rows": rows})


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
    if request.method == "POST":  # for a student without a phone
        number = request.POST.get("admission_number", "").strip().upper()
        student = session.course.students.filter(admission_number=number).first()
        if student:
            Attendance.objects.get_or_create(session=session, student=student)
        return redirect("session", session_id=session.pk)
    return render(request, "attendance/session.html", {"session": session})


@login_required
def session_status(request, session_id):
    session = own_session(request, session_id)
    path = reverse("checkin", args=[signer.sign(str(session.pk))])
    return JsonResponse({
        "url": request.build_absolute_uri(path),
        "total": session.course.students.count(),
        "names": [r.student.full_name for r in
                  session.records.select_related("student").order_by("-scanned_at")],
    })


@login_required
def checkin(request, token):
    device = request.COOKIES.get("device") or secrets.token_hex(16)
    ok, message = False, ""
    try:
        session = ClassSession.objects.get(pk=signer.unsign(token, max_age=30))
    except (signing.BadSignature, ClassSession.DoesNotExist):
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
