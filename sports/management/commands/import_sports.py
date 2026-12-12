from datetime import datetime
import re

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from lodging.management.commands._csv_utils import read_rows, value
from lodging.models import Camp
from sports.models import SportInstructor, SportObject, SportSlot


OBJECT_NAMES = (
    "Спортивный объект", "Название спортивного объекта", "Наименование спортивного объекта",
    "Объект", "Название объекта", "Наименование объекта", "Наименование", "Название",
    "Спортобъект", "Вид спорта", "Фитнес/секция", "name",
)
CAMP_NAMES = ("Лагерь", "Название лагеря", "Вахтовый лагерь", "Вахтовый городок", "camp", "camp_name")
CAPACITY_NAMES = (
    "Вместимость", "Количество мест", "Кол-во мест", "Мест", "Количество участников",
    "capacity",
)
INSTRUCTOR_NAMES = (
    "Инструктор", "ФИО инструктора", "Инструктор (ФИО)", "Тренер", "ФИО тренера", "instructor_name",
)


def normalize(text):
    return "".join(char.lower() for char in str(text or "") if char.isalnum())


def parse_time(text, row_number, column_label):
    normalized = str(text or "").strip().replace(".", ":")
    for fmt in ("%H:%M", "%H:%M:%S"):
        try:
            return datetime.strptime(normalized, fmt).time()
        except ValueError:
            continue
    raise CommandError(
        f"Строка {row_number}: некорректное время в столбце «{column_label}»: {text!r}. "
        "Используйте формат 08:30 или 08:30:00."
    )


def as_time(text, row_number, column_label):
    return parse_time(text, row_number, column_label)


def camp_lookup(camp_name, camps, row_number):
    if not camp_name:
        if len(camps) == 1:
            return next(iter(camps.values()))
        raise CommandError(
            f"Строка {row_number}: не указан лагерь. Сначала импортируйте комнаты и лагерь."
        )
    camp = camps.get(normalize(camp_name))
    if not camp:
        raise CommandError(
            f"Строка {row_number}: лагерь «{camp_name}» не найден в системе. "
            "Сначала импортируйте комнаты и проверьте точное название лагеря."
        )
    return camp


class Command(BaseCommand):
    help = "Импортирует спортивные объекты и расписание из двух CSV-файлов."

    def add_arguments(self, parser):
        parser.add_argument("objects_csv")
        parser.add_argument("schedule_csv")

    @transaction.atomic
    def handle(self, *args, **options):
        try:
            objects_rows = read_rows(options["objects_csv"])
            schedule_rows = read_rows(options["schedule_csv"])
        except (OSError, UnicodeError) as exc:
            raise CommandError(f"Не удалось прочитать CSV: {exc}") from exc
        if not objects_rows:
            raise CommandError("CSV спортивных объектов пуст или в нём нет строки заголовков.")
        if not schedule_rows:
            raise CommandError("CSV расписания пуст или в нём нет строки заголовков.")

        camps = {normalize(camp.name): camp for camp in Camp.objects.all()}
        if not camps:
            raise CommandError("В системе ещё нет лагерей. Сначала импортируйте CSV комнат и корпусов.")

        objects_count = 0
        imported_objects = {}
        for row_number, row in enumerate(objects_rows, start=2):
            name = value(row, *OBJECT_NAMES)
            if not name:
                raise CommandError(
                    f"CSV спортивных объектов, строка {row_number}: не найдено название объекта. "
                    "Поддерживаемые столбцы: «Объект», «Название», «Спортивный объект»."
                )
            camp = camp_lookup(value(row, *CAMP_NAMES), camps, row_number)
            capacity_text = value(row, *CAPACITY_NAMES)
            try:
                capacity_match = re.search(r"-?\d+", capacity_text)
                capacity = int(capacity_match.group()) if capacity_match else 0
            except (TypeError, ValueError) as exc:
                raise CommandError(
                    f"Строка {row_number}: для объекта «{name}» укажите целое число мест."
                ) from exc
            if capacity < 1:
                raise CommandError(f"Строка {row_number}: вместимость должна быть больше нуля.")

            sport_object = SportObject.objects.filter(camp=camp, name__iexact=name).order_by("pk").first()
            if sport_object:
                sport_object.capacity = capacity
                sport_object.instructor_name = value(row, *INSTRUCTOR_NAMES)
                sport_object.save(update_fields=("capacity", "instructor_name"))
            else:
                sport_object = SportObject.objects.create(
                    camp=camp,
                    name=name,
                    capacity=capacity,
                    instructor_name=value(row, *INSTRUCTOR_NAMES),
                )
            imported_objects[(camp.pk, normalize(name))] = sport_object
            instructor_name = sport_object.instructor_name.strip()
            if instructor_name:
                instructor = SportInstructor.objects.filter(full_name__iexact=instructor_name).first()
                if instructor:
                    instructor.sport_objects.add(sport_object)
            objects_count += 1

        weekdays = {
            "пн": "MON", "понедельник": "MON", "mon": "MON", "monday": "MON",
            "вт": "TUE", "вторник": "TUE", "tue": "TUE", "tuesday": "TUE",
            "ср": "WED", "среда": "WED", "wed": "WED", "wednesday": "WED",
            "чт": "THU", "четверг": "THU", "thu": "THU", "thursday": "THU",
            "пт": "FRI", "пятница": "FRI", "fri": "FRI", "friday": "FRI",
            "сб": "SAT", "суббота": "SAT", "sat": "SAT", "saturday": "SAT",
            "вс": "SUN", "воскресенье": "SUN", "sun": "SUN", "sunday": "SUN",
        }
        slots_count = 0
        for row_number, row in enumerate(schedule_rows, start=2):
            name = value(row, *OBJECT_NAMES, "Секция", "Название секции", "Курс", "Дисциплина")
            if not name:
                raise CommandError(f"CSV расписания, строка {row_number}: не найдено название занятия/объекта.")
            camp_name = value(row, *CAMP_NAMES)
            if camp_name:
                camp = camp_lookup(camp_name, camps, row_number)
                sport_object = imported_objects.get((camp.pk, normalize(name)))
                if not sport_object:
                    sport_object = SportObject.objects.filter(camp=camp, name__iexact=name).order_by("pk").first()
            else:
                matches = [obj for obj in imported_objects.values() if normalize(obj.name) == normalize(name)]
                if not matches:
                    matches = list(SportObject.objects.filter(name__iexact=name).select_related("camp"))
                if len(matches) != 1:
                    raise CommandError(
                        f"Строка {row_number}: объект «{name}» не найден или встречается в нескольких лагерях. "
                        "Добавьте в расписание столбец «Лагерь»."
                    )
                sport_object = matches[0]
            if not sport_object:
                raise CommandError(
                    f"Строка {row_number}: спортивный объект «{name}» не найден. "
                    "Проверьте название и лагерь в обоих CSV."
                )

            weekday_text = value(row, "День недели", "День", "Дни", "weekday").strip().lower()
            weekday = weekdays.get(weekday_text)
            if not weekday:
                raise CommandError(
                    f"Строка {row_number}: неизвестный день недели {weekday_text!r}. "
                    "Пример: Пн, Понедельник, MON."
                )
            start_text = value(
                row, "Начало", "Время начала", "Начало занятия", "Начало занятий", "Старт", "С", "start_time"
            )
            end_text = value(
                row, "Окончание", "Время окончания", "Конец занятия", "Конец занятий", "Финиш", "По", "end_time"
            )
            if not start_text or not end_text:
                combined_time = value(row, "Время", "Время занятия", "Время занятий", "Время проведения")
                time_range = re.split(r"\s*[-–—]\s*", combined_time.strip(), maxsplit=1)
                if len(time_range) == 2:
                    start_text = start_text or time_range[0]
                    end_text = end_text or time_range[1]
            start = as_time(start_text, row_number, "Начало")
            end = as_time(end_text, row_number, "Окончание")
            if end <= start:
                raise CommandError(f"Строка {row_number}: время окончания должно быть позже начала.")
            slot_type = value(
                row, "Тип занятия", "Тип", "Курс", "Название секции", "Секция", "slot_type",
                default="Секция",
            )
            slot = SportSlot.objects.filter(
                sport_object=sport_object, weekday=weekday, start_time=start
            ).order_by("pk").first()
            if slot:
                slot.end_time = end
                slot.slot_type = slot_type
                slot.save(update_fields=("end_time", "slot_type"))
            else:
                SportSlot.objects.create(
                    sport_object=sport_object,
                    weekday=weekday,
                    start_time=start,
                    end_time=end,
                    slot_type=slot_type,
                )
            slots_count += 1

        self.stdout.write(self.style.SUCCESS(
            f"Импорт завершён: спортивных объектов — {objects_count}; занятий в расписании — {slots_count}."
        ))
