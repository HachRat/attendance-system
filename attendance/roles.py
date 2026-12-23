from .models import Course, Department, PasswordRequest, Setting

ROLE_LABELS = {"admin": "Administrator", "hod": "Head of department",
               "lecturer": "Lecturer", "student": "Student"}


def role_of(user):
    """admin, hod, lecturer or student. A head of department who also teaches is still 'hod'."""
    if user.is_superuser:
        return "admin"
    if getattr(user, "student", None) is not None:
        return "student"
    if user.headed_departments.exists():
        return "hod"
    return "lecturer"


def can_view_course(user, course):
    """The course's lecturer, the head of its department, or the administrator."""
    return (user.is_superuser or course.lecturer_id == user.id
            or (course.department_id is not None and course.department.head_id == user.id))


def can_view_department(user, department):
    return user.is_superuser or department.head_id == user.id


def nav(request):
    """Context for the left menu, available in every template."""
    user = request.user
    if not user.is_authenticated:
        return {}
    role = role_of(user)
    heads = list(Department.objects.filter(head=user))
    context = {"role": role, "role_label": ROLE_LABELS[role], "my_departments": heads,
               "all_departments": list(Department.objects.all()) if role == "admin" else heads}
    if role == "admin":
        context["pending_resets"] = PasswordRequest.objects.filter(done=False).count()
    if role == "student":
        context["choose_units"] = Setting.get().mode == Setting.CHOOSE
    if role == "hod":
        context["teaches"] = Course.objects.filter(lecturer=user).exists()
    return context
