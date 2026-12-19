import csv
import io
import secrets

from .models import ClassGroup, Course, Student

# Header names accepted for each column (case and spaces ignored)
ALIASES = {
    "admission_number": {"admission_number", "admission", "adm", "adm_no", "adm_number", "admno", "reg_no"},
    "full_name": {"full_name", "name", "names", "student_name", "fullname"},
    "course_code": {"course_code", "course", "code", "unit_code", "unit"},
    "class": {"class", "class_name", "group", "stream"},
}


def ensure_code(student):
    if not student.join_code and student.user_id is None:
        student.join_code = secrets.token_hex(4)
        student.save(update_fields=["join_code"])


def add_student(number, name, courses=(), group=None):
    student, created = Student.objects.get_or_create(admission_number=number, defaults={"full_name": name})
    ensure_code(student)
    if group:
        student.class_group = group
        student.save(update_fields=["class_group"])
        student.courses.add(*group.units.all())
    student.courses.add(*courses)
    return student, created


def sync_class(group, removed=()):
    """After a class's units change: enrol its students in new units, drop removed ones."""
    for student in group.students.all():
        student.courses.add(*group.units.all())
        if removed:
            student.courses.remove(*removed)


def import_text(text):
    result = {"created": 0, "existing": 0, "errors": []}
    lines = text.splitlines()
    if not lines:
        result["errors"].append("The file is empty.")
        return result
    delimiter = max(",;\t", key=lines[0].count)  # Excel in some regions saves with ;
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    header = next(reader, [])
    keys = [h.strip().lower().replace(" ", "_").replace("-", "_") for h in header]
    index = {f: keys.index(k) for f, names in ALIASES.items() for k in keys if k in names}
    missing = [f for f in ("admission_number", "full_name") if f not in index]
    if missing or not ({"course_code", "class"} & set(index)):
        result["errors"].append(f"Missing column(s): {', '.join(missing) or 'course_code or class'}. "
                                f"Your first row says: {', '.join(h.strip() for h in header)}")
        return result
    for line, row in enumerate(reader, start=2):
        if not any(cell.strip() for cell in row):
            continue
        get = lambda f: row[index[f]].strip() if f in index and index[f] < len(row) else ""
        number, name, code, class_name = get("admission_number"), get("full_name"), get("course_code"), get("class")
        course = Course.objects.filter(code__iexact=code).first() if code else None
        if not number or not name:
            result["errors"].append(f"Line {line}: admission number and name are required")
        elif not code and not class_name:
            result["errors"].append(f"Line {line}: needs a course_code or a class")
        elif code and not course:
            result["errors"].append(f"Line {line}: there is no course with code '{code}'")
        else:
            group = None
            if class_name:
                group = (ClassGroup.objects.filter(name__iexact=class_name).first()
                         or ClassGroup.objects.create(name=class_name))
            _, created = add_student(number.upper(), name, [course] if course else [], group)
            result["created" if created else "existing"] += 1
    return result
