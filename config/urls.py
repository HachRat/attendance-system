from django.contrib import admin
from django.contrib.auth import views as auth
from django.urls import path

from attendance import views, views_manage as manage, views_reports as reports


urlpatterns = [
    path("manage/", manage.overview, name="manage"),
    path("manage/departments/", manage.departments, name="manage_departments"),
    path("manage/passwords/", manage.passwords, name="manage_passwords"),
    path("manage/lecturers/", manage.lecturers, name="manage_lecturers"),
    path("manage/courses/", manage.courses, name="manage_courses"),
    path("manage/students/", manage.students, name="manage_students"),
    path("manage/students/template.csv", manage.students_template, name="students_template"),
    path("manage/students/codes.csv", manage.codes_csv, name="codes_csv"),
    path("manage/timetable/", manage.timetable, name="manage_timetable"),
    path("manage/timetable/template.csv", manage.timetable_template, name="timetable_template"),
    path("manage/classes/", manage.classes, name="manage_classes"),
    path("units/", views.my_units, name="my_units"),
    path("admin/", admin.site.urls),
    path("", views.home, name="home"),
    path("login/", auth.LoginView.as_view(template_name="attendance/login.html"), name="login"),
    path("logout/", auth.LogoutView.as_view(next_page="login"), name="logout"),
    path("register/", views.register, name="register"),
    path("forgot/", views.forgot_password, name="forgot_password"),
    path("password/", views.change_password, name="change_password"),
    path("teaching/", reports.teaching, name="teaching"),
    path("department/<int:dept_id>/", reports.department, name="department"),
    path("courses/<int:course_id>/report/", reports.course_report, name="course_report"),
    path("courses/<int:course_id>/report/student/<int:student_id>/", reports.student_report, name="student_report"),
    path("excuse/<int:session_id>/<int:student_id>/", reports.save_excuse, name="save_excuse"),
    path("courses/<int:course_id>/start/", views.start_session, name="start_session"),
    path("sessions/<int:session_id>/", views.session_page, name="session"),
    path("sessions/<int:session_id>/status/", views.session_status, name="session_status"),
    path("courses/<int:course_id>/records/", views.records, name="records"),
    path("courses/<int:course_id>/records/delete/", views.delete_records, name="delete_records"),
    path("checkin/<str:token>/", views.checkin, name="checkin"),
]
