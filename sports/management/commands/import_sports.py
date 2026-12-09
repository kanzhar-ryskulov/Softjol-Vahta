from datetime import time

from django.core.management.base import BaseCommand, CommandError

from lodging.management.commands._csv_utils import read_rows, value
from lodging.models import Camp
from sports.models import SportObject, SportSlot


def parse_time(text):
    try:
        return time.fromisoformat(text.strip())
    except ValueError as exc:
        raise CommandError(f"Некорректное время: {text}") from exc


class Command(BaseCommand):
    help = "Импортирует спортивные объекты и расписание из двух CSV-файлов."

    def add_arguments(self, parser):
        parser.add_argument("objects_csv")
        parser.add_argument("schedule_csv")

    def handle(self, *args, **options):
        try:
            objects_rows = read_rows(options["objects_csv"])
            schedule_rows = read_rows(options["schedule_csv"])
        except (OSError, UnicodeError) as exc:
            raise CommandError(str(exc)) from exc

        objects_count = 0
        for row in objects_rows:
            name = value(row, "Спортивный объект", "Объект", "Название", "name")
            camp_name = value(row, "Лагерь", "Название лагеря", "camp")
            camp = Camp.objects.filter(name__iexact=camp_name).first()
            if not name or not camp:
                continue
            try:
                capacity = int(value(row, "Вместимость", "Количество мест", "capacity", default="0"))
            except ValueError as exc:
                raise CommandError(f"Некорректная вместимость объекта {name}") from exc
            SportObject.objects.update_or_create(
                camp=camp, name=name,
                defaults={
                    "capacity": capacity,
                    "instructor_name": value(row, "Инструктор", "ФИО инструктора", "instructor_name"),
                },
            )
            objects_count += 1

        slots_count = 0
        weekdays = {
            "пн": "MON", "понедельник": "MON", "mon": "MON",
            "вт": "TUE", "вторник": "TUE", "tue": "TUE",
            "ср": "WED", "среда": "WED", "wed": "WED",
            "чт": "THU", "четверг": "THU", "thu": "THU",
            "пт": "FRI", "пятница": "FRI", "fri": "FRI",
            "сб": "SAT", "суббота": "SAT", "sat": "SAT",
            "вс": "SUN", "воскресенье": "SUN", "sun": "SUN",
        }
        for row in schedule_rows:
            name = value(row, "Спортивный объект", "Объект", "Название", "name")
            camp_name = value(row, "Лагерь", "Название лагеря", "camp")
            camp = Camp.objects.filter(name__iexact=camp_name).first()
            sport_object = SportObject.objects.filter(camp=camp, name=name).first() if camp else None
            if not sport_object:
                continue
            weekday_text = value(row, "День недели", "День", "weekday").strip().lower()
            weekday = weekdays.get(weekday_text)
            if not weekday:
                raise CommandError(f"Неизвестный день недели: {weekday_text}")
            start = parse_time(value(row, "Начало", "Время начала", "start_time"))
            end = parse_time(value(row, "Окончание", "Время окончания", "end_time"))
            slot_type = value(row, "Тип занятия", "Тип", "slot_type", default="Секция")
            SportSlot.objects.update_or_create(
                sport_object=sport_object, weekday=weekday, start_time=start,
                defaults={"end_time": end, "slot_type": slot_type},
            )
            slots_count += 1
        self.stdout.write(self.style.SUCCESS(
            f"Импортировано объектов: {objects_count}; занятий: {slots_count}"
        ))
