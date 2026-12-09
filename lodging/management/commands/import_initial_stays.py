from django.core.management.base import BaseCommand, CommandError

from lodging.management.commands._csv_utils import as_date, read_rows, value
from lodging.models import Bed, Employee, Stay


class Command(BaseCommand):
    help = "Импортирует начальные проживания из CSV (разделитель ;)."

    def add_arguments(self, parser):
        parser.add_argument("csv_file")

    def handle(self, *args, **options):
        try:
            rows = read_rows(options["csv_file"])
        except (OSError, UnicodeError) as exc:
            raise CommandError(str(exc)) from exc
        count = 0
        for row in rows:
            tab = value(row, "Таб. №", "Таб №", "Табельный номер", "tab_number")
            bed_code = value(row, "Койко-место", "Код койко-места", "Койка", "bed")
            employee = Employee.objects.filter(tab_number=tab).first()
            bed = Bed.objects.filter(code=bed_code).first()
            if not employee or not bed:
                continue
            check_in = as_date(value(row, "Дата заезда", "Заезд", "check_in"))
            check_out = as_date(value(row, "Дата выезда", "Выезд", "check_out"))
            Stay.objects.update_or_create(
                employee=employee, bed=bed, check_in=check_in,
                defaults={"check_out": check_out},
            )
            count += 1
        self.stdout.write(self.style.SUCCESS(f"Импортировано проживаний: {count}"))
