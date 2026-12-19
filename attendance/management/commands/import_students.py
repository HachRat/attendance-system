from django.core.management.base import BaseCommand

from attendance.importer import import_text


class Command(BaseCommand):
    help = "CSV columns: admission_number,full_name,course_code"

    def add_arguments(self, parser):
        parser.add_argument("file")

    def handle(self, *args, **options):
        with open(options["file"], encoding="utf-8-sig") as source:
            result = import_text(source.read())
        for error in result["errors"]:
            self.stderr.write(error)
        self.stdout.write(f"{result['created']} new, {result['existing']} already existed.")
