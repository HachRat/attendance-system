import base64
import secrets

from django.conf import settings
from django.db import models
from django.utils import timezone


def new_secret():  # keep: your first migration refers to this
    return base64.b32encode(secrets.token_bytes(20)).decode()


class Student(models.Model):
    admission_number = models.CharField(max_length=30, unique=True)
    full_name = models.CharField(max_length=100)
    user = models.OneToOneField(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    join_code = models.CharField(max_length=8, blank=True)
    class_group = models.ForeignKey("ClassGroup", null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="students")

    def __str__(self):
        return f"{self.admission_number} - {self.full_name}"


class Course(models.Model):
    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=100)
    lecturer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    students = models.ManyToManyField(Student, blank=True, related_name="courses")

    def __str__(self):
        return f"{self.code} - {self.name}"


class ClassSession(models.Model):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="sessions")
    starts_at = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return f"{self.course.code} @ {timezone.localtime(self.starts_at):%d %b %Y %H:%M}"


class Attendance(models.Model):
    session = models.ForeignKey(ClassSession, on_delete=models.CASCADE, related_name="records")
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name="records")
    scanned_at = models.DateTimeField(default=timezone.now)
    device = models.CharField(max_length=32, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["session", "student"], name="one_record_per_session"),
            models.UniqueConstraint(fields=["session", "device"], condition=~models.Q(device=""),
                                    name="one_phone_per_session"),
        ]

    def __str__(self):
        return f"{self.student} - {self.session}"


WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


class Semester(models.Model):
    name = models.CharField(max_length=50)
    start_date = models.DateField()
    end_date = models.DateField()
    active = models.BooleanField(default=True)

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.active:
            Semester.objects.exclude(pk=self.pk).update(active=False)

    def __str__(self):
        return f"{self.name} ({self.start_date:%d %b} - {self.end_date:%d %b %Y})"


class TimetableSlot(models.Model):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="slots")
    weekday = models.PositiveSmallIntegerField(choices=list(enumerate(WEEKDAYS)))
    start_time = models.TimeField()
    end_time = models.TimeField()
    room = models.CharField(max_length=50, blank=True)

    class Meta:
        ordering = ["weekday", "start_time"]

    @property
    def label(self):
        text = f"{WEEKDAYS[self.weekday][:3]} {self.start_time:%H:%M}-{self.end_time:%H:%M}"
        return f"{text} · {self.room}" if self.room else text

    def __str__(self):
        return f"{self.course.code} {self.label}"


class ClassGroup(models.Model):
    """A class of students, e.g. 'Year 2 Group A', with the units it takes."""
    name = models.CharField(max_length=60, unique=True)
    units = models.ManyToManyField(Course, blank=True, related_name="class_groups")

    def __str__(self):
        return self.name


class Setting(models.Model):
    FIXED, CHOOSE = "fixed", "choose"
    mode = models.CharField(max_length=10, default=FIXED,
                            choices=[(FIXED, "Fixed classes"), (CHOOSE, "Students choose units")])

    @classmethod
    def get(cls):
        return cls.objects.first() or cls.objects.create()
