from django.core.management.base import BaseCommand, CommandError

from lodging.management.commands._csv_utils import read_rows, value
from lodging.models import Bed, Room


class Command(BaseCommand):
    help = "Импортирует койко-места из CSV (разделитель ;)."

    def add_arguments(self, parser):
        parser.add_argument("csv_file")

    def handle(self, *args, **options):
        try:
            rows = read_rows(options["csv_file"])
        except (OSError, UnicodeError) as exc:
            raise CommandError(str(exc)) from exc
        count = 0
        for row in rows:
            code = value(row, "Койко-место", "Код койко-места", "Код", "code", "bed")
            room_number = value(row, "Комната", "Номер комнаты", "room", "room_number")
            if not room_number and code:
                room_number = "-".join(code.split("-")[:-1])
            room = Room.objects.filter(number=room_number).first()
            if not code or not room:
                continue
            Bed.objects.update_or_create(
                code=code,
                defaults={
                    "room": room,
                    "primary_worker_tab": value(
                        row, "Закреплено за (таб. №)", "Закреплено за", "Основной",
                        "Основной сотрудник", "primary_worker_tab",
                    ),
                    "secondary_worker_tab": value(row, "Сменщик", "Сменщик (таб. №)", "secondary_worker_tab"),
                },
            )
            count += 1
        self.stdout.write(self.style.SUCCESS(f"Импортировано койко-мест: {count}"))
