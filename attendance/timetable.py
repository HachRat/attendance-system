import csv
import io
from datetime import datetime, time, timedelta

from django.utils import timezone

from .models import WEEKDAYS, Course, Semester, TimetableSlot

ALIASES = {
    "course_code": {"course_code", "course", "code", "unit_code"},
    "weekday": {"weekday", "day"},
    "start": {"start", "start_time", "from"},
    "end": {"end", "end_time", "to"},
    "room": {"room", "venue", "location"},
}


def active_semester():
    return Semester.objects.filter(active=True).first()


def count_classes(slots, semester, until=None):
    """Scheduled classes in the semester; with `until`, only those that started by then."""
    total = 0
    for slot in slots:
        day = semester.start_date + timedelta(days=(slot.weekday - semester.start_date.weekday()) % 7)
        while day <= semester.end_date:
            if until is None or timezone.make_aware(datetime.combine(day, slot.start_time)) <= until:
                total += 1
            day += timedelta(days=7)
    return total


def course_stats(course, student=None):
    semester, slots = active_semester(), list(course.slots.all())
    sessions = course.sessions.all()
    scheduled = bool(semester and slots)
    if semester:
        sessions = sessions.filter(starts_at__date__range=(semester.start_date, semester.end_date))
    held = count_classes(slots, semester, timezone.now()) if scheduled else sessions.count()
    attended = []
    if student:
        mine = sessions.filter(records__student=student).order_by("-starts_at")
        attended = [timezone.localtime(s.starts_at) for s in mine]
    return {"held": max(held, len(attended)), "attended": attended,
            "total": count_classes(slots, semester) if scheduled else None}


def parse_day(text):
    for number, name in enumerate(WEEKDAYS):
        if text.strip().lower()[:3] == name[:3].lower() and text.strip():
            return number


def parse_time(text):
    text = text.strip().upper().replace(".", ":")
    for fmt in ("%H:%M", "%H:%M:%S", "%I:%M%p", "%I:%M %p", "%I%p", "%I %p"):
        try:
            return datetime.strptime(text, fmt).time()
        except ValueError:
            pass


def import_slots(text):
    result = {"created": 0, "updated": 0, "errors": []}
    lines = text.splitlines()
    if not lines:
        result["errors"].append("The file is empty.")
        return result
    reader = csv.reader(io.StringIO(text), delimiter=max(",;\t", key=lines[0].count))
    header = next(reader, [])
    keys = [h.strip().lower().replace(" ", "_") for h in header]
    index = {f: keys.index(k) for f, names in ALIASES.items() for k in keys if k in names}
    missing = [f for f in ("course_code", "weekday", "start", "end") if f not in index]
    if missing:
        result["errors"].append(f"Missing column(s): {', '.join(missing)}. "
                                f"Your first row says: {', '.join(h.strip() for h in header)}")
        return result
    for line, row in enumerate(reader, start=2):
        if not any(cell.strip() for cell in row):
            continue
        get = lambda f: row[index[f]].strip() if f in index and index[f] < len(row) else ""
        course = Course.objects.filter(code__iexact=get("course_code")).first()
        day, start, end = parse_day(get("weekday")), parse_time(get("start")), parse_time(get("end"))
        if not course:
            result["errors"].append(f"Line {line}: there is no course with code '{get('course_code')}'")
        elif day is None:
            result["errors"].append(f"Line {line}: '{get('weekday')}' is not a weekday")
        elif not (start and end and start < end):
            result["errors"].append(f"Line {line}: start and end must be times like 08:00 and 10:00")
        else:
            _, created = TimetableSlot.objects.update_or_create(
                course=course, weekday=day, start_time=start,
                defaults={"end_time": end, "room": get("room")})
            result["created" if created else "updated"] += 1
    return result
