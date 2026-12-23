from django.shortcuts import redirect
from django.urls import reverse


class ForcePasswordChange:
    """A student who signed in with the admission number as password must choose a new one first."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = request.user
        if user.is_authenticated:
            student = getattr(user, "student", None)
            if student is not None and student.must_change_password:
                allowed = (reverse("change_password"), reverse("logout"))
                if request.path not in allowed and not request.path.startswith("/static/"):
                    return redirect("change_password")
        return self.get_response(request)
