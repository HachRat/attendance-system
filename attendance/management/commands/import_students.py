import csv
import secrets

from django.core.management.base import BaseCommand

from attendance.models import Course, Student


class Command(BaseCommand):
    help = "CSV columns: admission_number,full_name,course_code"

    def add_arguments(self, parser):
        parser.add_argument("file")

    def handle(self, *args, **options):
        with open(options["file"], newline="", encoding="utf-8-sig") as source:
            for row in csv.DictReader(source):
                course = Course.objects.filter(code=row["course_code"].strip()).first()
                if not course:
                    self.stderr.write(f"No such course: {row['course_code']}")
                    continue
                student, _ = Student.objects.get_or_create(
                    admission_number=row["admission_number"].strip().upper(),
                    defaults={"full_name": row["full_name"].strip()})
                if not student.join_code:
                    student.join_code = secrets.token_hex(4)
                    student.save()
                course.students.add(student)
        with open("registration_codes.csv", "w", newline="", encoding="utf-8") as out:
            writer = csv.writer(out)
            writer.writerow(["admission_number", "full_name", "code"])
            writer.writerows(Student.objects.filter(user=None).values_list(
                "admission_number", "full_name", "join_code"))
        self.stdout.write("Done. Codes saved in registration_codes.csv")
