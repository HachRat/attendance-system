from django.contrib import admin

from .models import Attendance, ClassSession, Course, Student


@admin.register(Student)
class StudentAdmin(admin.ModelAdmin):
    list_display = ("admission_number", "full_name", "join_code", "user")
    search_fields = ("admission_number", "full_name")


@admin.register(Course)
class CourseAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "lecturer")
    filter_horizontal = ("students",)


admin.site.register([ClassSession, Attendance])
