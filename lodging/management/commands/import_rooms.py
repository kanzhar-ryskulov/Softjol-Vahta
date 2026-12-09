from django.core.management.base import BaseCommand, CommandError

from lodging.management.commands._csv_utils import as_bool, read_rows, value
from lodging.models import Building, Camp, Room


class Command(BaseCommand):
    help = "Импортирует лагеря, корпуса и комнаты из CSV (разделитель ;)."

    def add_arguments(self, parser):
        parser.add_argument("csv_file")

    def handle(self, *args, **options):
        try:
            rows = read_rows(options["csv_file"])
        except (OSError, UnicodeError) as exc:
            raise CommandError(str(exc)) from exc
        count = 0
        for row in rows:
            camp_name = value(row, "Лагерь", "Название лагеря", "camp", "camp_name")
            building_code = value(row, "Корпус", "Код корпуса", "building", "building_code")
            number = value(row, "Комната", "Номер комнаты", "number", "room")
            if not camp_name or not building_code or not number:
                continue
            camp, _ = Camp.objects.get_or_create(name=camp_name)
            building, _ = Building.objects.get_or_create(camp=camp, code=building_code)
            floor_text = value(row, "Этаж", "floor", default="0")
            try:
                floor = int(floor_text)
                capacity = int(value(row, "Количество мест", "Количество коек", "Койко-мест", "Мест", "Вместимость", "beds_capacity", default="0"))
            except ValueError as exc:
                raise CommandError(f"Некорректный этаж или вместимость комнаты {number}") from exc
            status_text = value(row, "Статус", "status", default="ACTIVE").upper()
            status = "REPAIR" if status_text in {"REPAIR", "РЕМОНТ", "НА РЕМОНТЕ"} else "ACTIVE"
            Room.objects.update_or_create(
                building=building, number=number,
                defaults={
                    "floor": floor, "beds_capacity": capacity,
                    "is_female_floor": as_bool(value(row, "Женский этаж", "is_female_floor")),
                    "status": status,
                },
            )
            count += 1
        self.stdout.write(self.style.SUCCESS(f"Импортировано комнат: {count}"))
