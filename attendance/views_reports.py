from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .models import Attendance, ClassSession, Course, Department, Excuse, Student
from .reports import (course_summary, department_summary, group_summary, level, line_chart, percent,
                      recent_activity, recent_sessions, split, weekly_trend)
from .roles import can_view_course, can_view_department, role_of
from .timetable import course_stats


@login_required
def teaching(request):
    """The lecturer's own courses, with attendance figures."""
    if role_of(request.user) in ("student", "admin"):
        return redirect("home")
    courses = list(Course.objects.filter(lecturer=request.user).select_related("department"))
    summaries = [course_summary(c) for c in courses]
    rows = [(c, course_stats(c, None), list(c.slots.all()), summary) for c, summary in zip(courses, summaries)]
    student_count = Student.objects.filter(courses__in=courses).distinct().count()
    return render(request, "attendance/dashboard.html", {
        "rows": rows, "report": group_summary(summaries, student_count),
        "activity": recent_activity(courses)})


@login_required
def department(request, dept_id):
    dept = get_object_or_404(Department.objects.select_related("head"), pk=dept_id)
    if not can_view_department(request.user, dept):
        raise Http404
    return render(request, "attendance/department.html", {
        "dept": dept, "report": department_summary(dept),
        "activity": recent_activity(dept.courses.all())})


@login_required
def course_report(request, course_id):
    course = get_object_or_404(Course.objects.select_related("lecturer", "department"), pk=course_id)
    if not can_view_course(request.user, course):
        raise Http404
    summary = course_summary(course)
    return render(request, "attendance/course_report.html", {
        "course": course, "summary": summary, "recent": recent_sessions(course),
        "split": split(summary["attended"], summary["excused"], summary["expected"]),
        "chart": line_chart(weekly_trend([course]))})


@login_required
def student_report(request, course_id, student_id):
    course = get_object_or_404(Course.objects.select_related("lecturer", "department"), pk=course_id)
    if not can_view_course(request.user, course):
        raise Http404
    student = get_object_or_404(course.students, pk=student_id)
    sessions = list(course.sessions.order_by("-starts_at"))
    present = set(Attendance.objects.filter(session__course=course, student=student)
                  .values_list("session_id", flat=True))
    excuses = {e.session_id: e for e in
               Excuse.objects.filter(session__course=course, student=student).select_related("recorded_by")}
    rows = []
    for session in sessions:
        if session.pk in present:
            rows.append({"session": session, "status": "present", "excuse": None})
        elif session.pk in excuses:
            rows.append({"session": session, "status": "excused", "excuse": excuses[session.pk]})
        else:
            rows.append({"session": session, "status": "absent", "excuse": None})
    held, away = len(sessions), len(excuses)
    value = percent(len(present), held)
    return render(request, "attendance/student_report.html", {
        "course": course, "student": student, "rows": rows, "held": held, "attended": len(present),
        "excused": away, "absent": max(held - len(present) - away, 0), "percent": value, "level": level(value)})


@require_POST
@login_required
def save_excuse(request, session_id, student_id):
    """The lecturer or the head of department records (or removes) why a student missed a class."""
    session = get_object_or_404(ClassSession.objects.select_related("course__department"), pk=session_id)
    if not can_view_course(request.user, session.course):
        raise Http404
    student = get_object_or_404(session.course.students, pk=student_id)
    reason = request.POST.get("reason", "").strip()[:300]
    if session.records.filter(student=student).exists():
        messages.error(request, f"{student.full_name} was present, so no reason is needed.")
    elif request.POST.get("remove"):
        Excuse.objects.filter(session=session, student=student).delete()
        messages.success(request, "Reason removed.")
    elif not reason:
        messages.error(request, "Type the reason first.")
    else:
        Excuse.objects.update_or_create(session=session, student=student,
                                        defaults={"reason": reason, "recorded_by": request.user})
        messages.success(request, f"Reason saved for {student.full_name}.")
    target = request.POST.get("next", "")
    if not url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}):
        target = ""
    return redirect(target or "course_report", **({} if target else {"course_id": session.course_id}))
