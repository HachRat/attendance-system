"""Attendance statistics. Percent = classes attended / classes held. Excused absences are counted separately."""
from datetime import timedelta

from django.db.models import Count
from django.utils import timezone

from .models import Attendance, ClassSession, Course, Excuse, Student

GOOD, FAIR = 75, 50


def percent(part, whole):
    return round(100 * part / whole) if whole else None


def level(value):
    if value is None:
        return "none"
    return "good" if value >= GOOD else "fair" if value >= FAIR else "poor"


def _counts(queryset):
    return {row["student_id"]: row["n"] for row in queryset.values("student_id").annotate(n=Count("id"))}


def split(attended, excused, expected):
    """Present / excused / absent shares for the donut chart."""
    if not expected:
        return {"empty": True, "present": 0, "excused": 0, "absent": 0, "p": 0, "e": 0, "percent": None}
    present = round(100 * attended / expected)
    away = round(100 * excused / expected)
    return {"empty": False, "present": present, "excused": away, "absent": max(100 - present - away, 0),
            "p": present, "e": present + away, "percent": present}


def weekly_trend(courses, weeks=10):
    """Attendance percent for each of the last weeks that had classes."""
    courses = list(courses)
    if not courses:
        return []
    enrolled = {row["pk"]: row["n"] for row in
                Course.objects.filter(pk__in=[c.pk for c in courses]).values("pk").annotate(n=Count("students"))}
    since = timezone.localdate() - timedelta(weeks=weeks)
    buckets = {}
    sessions = (ClassSession.objects.filter(course__in=courses, starts_at__date__gte=since)
                .annotate(n=Count("records")))
    for session in sessions:
        day = timezone.localtime(session.starts_at).date()
        monday = day - timedelta(days=day.weekday())
        bucket = buckets.setdefault(monday, [0, 0])
        bucket[0] += session.n
        bucket[1] += enrolled.get(session.course_id, 0)
    return [{"label": f"{monday:%d %b}", "percent": percent(a, e)}
            for monday, (a, e) in sorted(buckets.items()) if e]


def line_chart(points, width=600, height=210, pad=28):
    """Coordinates for an inline SVG area chart. None when there are fewer than two weeks of data."""
    if len(points) < 2:
        return None
    top, bottom = pad - 8, height - 30
    step = (width - 2 * pad) / (len(points) - 1)
    coords = []
    for i, point in enumerate(points):
        y = bottom - (bottom - top) * point["percent"] / 100
        coords.append({"x": round(pad + i * step, 1), "y": round(y, 1), **point})
    line = "M" + " L".join(f"{c['x']} {c['y']}" for c in coords)
    area = f"{line} L{coords[-1]['x']} {bottom} L{coords[0]['x']} {bottom} Z"
    guides = [{"y": round(bottom - (bottom - top) * v / 100, 1), "label": f"{v}%"} for v in (0, 50, 100)]
    return {"width": width, "height": height, "line": line, "area": area, "points": coords,
            "guides": guides, "bottom": bottom, "left": pad, "right": width - pad}


def course_summary(course):
    held = course.sessions.count()
    students = list(course.students.order_by("admission_number"))
    present = _counts(Attendance.objects.filter(session__course=course))
    excused = _counts(Excuse.objects.filter(session__course=course))
    rows = []
    for student in students:
        attended, away = present.get(student.pk, 0), excused.get(student.pk, 0)
        value = percent(attended, held)
        rows.append({"student": student, "attended": attended, "excused": away,
                     "absent": max(held - attended - away, 0), "percent": value, "level": level(value)})
    attended = sum(r["attended"] for r in rows)
    expected = held * len(students)
    value = percent(attended, expected)
    return {"course": course, "held": held, "enrolled": len(students), "attended": attended,
            "excused": sum(r["excused"] for r in rows), "expected": expected,
            "percent": value, "level": level(value), "rows": rows}


def recent_sessions(course, limit=10):
    enrolled = course.students.count()
    out = []
    for session in course.sessions.annotate(n=Count("records")).order_by("-starts_at")[:limit]:
        value = percent(session.n, enrolled)
        out.append({"session": session, "present": session.n, "enrolled": enrolled,
                    "percent": value, "level": level(value)})
    return out


def group_summary(summaries, student_count):
    """Totals, charts and comparisons for any set of courses: a lecturer's, a department's or the whole school's."""
    lecturers = {}
    for item in summaries:
        teacher = item["course"].lecturer
        group = lecturers.setdefault(teacher.pk, {
            "user": teacher, "name": teacher.get_full_name() or teacher.username,
            "courses": [], "held": 0, "attended": 0, "expected": 0})
        group["courses"].append(item)
        for key in ("held", "attended", "expected"):
            group[key] += item[key]
    for group in lecturers.values():
        group["percent"] = percent(group["attended"], group["expected"])
        group["level"] = level(group["percent"])
    attended = sum(s["attended"] for s in summaries)
    excused = sum(s["excused"] for s in summaries)
    expected = sum(s["expected"] for s in summaries)
    value = percent(attended, expected)
    below = [(row, s["course"]) for s in summaries for row in s["rows"]
             if row["percent"] is not None and row["percent"] < GOOD]
    below.sort(key=lambda pair: pair[0]["percent"])
    ids = [s["course"].pk for s in summaries]
    monday = timezone.localdate() - timedelta(days=timezone.localdate().weekday())
    return {
        "courses": summaries, "lecturers": sorted(lecturers.values(), key=lambda g: g["name"]),
        "percent": value, "level": level(value), "attended": attended, "excused": excused,
        "absent": max(expected - attended - excused, 0), "held": sum(s["held"] for s in summaries),
        "attention": below[:10], "below_count": len(below),
        "courses_below": sum(1 for s in summaries if s["percent"] is not None and s["percent"] < GOOD),
        "sessions_week": ClassSession.objects.filter(course_id__in=ids, starts_at__date__gte=monday).count(),
        "student_count": student_count, "split": split(attended, excused, expected),
        "chart": line_chart(weekly_trend([s["course"] for s in summaries])),
    }


def department_summary(department):
    summaries = [course_summary(c) for c in department.courses.select_related("lecturer").order_by("code")]
    return group_summary(summaries, department.students.count())


def school_summary():
    summaries = [course_summary(c)
                 for c in Course.objects.select_related("lecturer", "department").order_by("code")]
    report = group_summary(summaries, Student.objects.count())
    groups = {}
    for item in summaries:
        dept = item["course"].department
        group = groups.setdefault(dept.pk if dept else None, {
            "pk": dept.pk if dept else None, "name": dept.name if dept else "No department",
            "attended": 0, "expected": 0, "courses": 0})
        group["attended"] += item["attended"]
        group["expected"] += item["expected"]
        group["courses"] += 1
    for group in groups.values():
        group["percent"] = percent(group["attended"], group["expected"])
        group["level"] = level(group["percent"])
    report["departments"] = sorted(groups.values(), key=lambda g: g["name"])
    report["registered"] = Student.objects.exclude(user=None).count()
    return report


def recent_activity(courses, limit=5):
    """Latest classes held and absence reasons, for the side panel."""
    ids = [c.pk for c in courses]
    sessions = (ClassSession.objects.filter(course_id__in=ids).select_related("course__lecturer")
                .annotate(n=Count("records")).order_by("-starts_at")[:limit])
    excuses = (Excuse.objects.filter(session__course_id__in=ids)
               .select_related("student", "session__course", "recorded_by").order_by("-recorded_at")[:limit])
    return {"sessions": list(sessions), "excuses": list(excuses)}
