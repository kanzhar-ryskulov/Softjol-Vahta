from django.core.management.base import BaseCommand, CommandError

from lodging.management.commands._csv_utils import read_rows, value
from lodging.models import Camp, Employee


class Command(BaseCommand):
    help = "Импортирует сотрудников и связывает сменщиков по табельным номерам."

    def add_arguments(self, parser):
        parser.add_argument("csv_file")

    def handle(self, *args, **options):
        try:
            rows = read_rows(options["csv_file"])
        except (OSError, UnicodeError) as exc:
            raise CommandError(str(exc)) from exc
        partner_links = []
        count = 0
        camps = {camp.name.casefold(): camp for camp in Camp.objects.all()}
        for row in rows:
            tab = value(row, "Таб. №", "Таб №", "Табельный номер", "tab_number")
            name = value(row, "ФИО", "Ф.И.О.", "full_name")
            camp_name = value(row, "Лагерь", "Название лагеря", "camp")
            if not tab or not name or not camp_name:
                continue
            camp = camps.get(camp_name.casefold())
            if not camp:
                camp = Camp.objects.create(name=camp_name)
                camps[camp_name.casefold()] = camp
            gender_text = value(row, "Пол", "gender").lower()
            gender = "F" if gender_text in {"ж", "жен", "женский", "f"} else "M"
            shift_text = value(row, "Смена", "Тип смены", "shift_type").lower()
            shift = "NIGHT" if shift_text in {"ночь", "ночная", "ночная смена", "night", "н"} else "DAY"
            employee, _ = Employee.objects.update_or_create(
                tab_number=tab,
                defaults={"full_name": name, "gender": gender, "camp": camp, "shift_type": shift},
            )
            partner = value(row, "Сменщик (таб. №)", "Таб. № сменщика", "Сменщик", "shift_partner")
            if partner:
                partner_links.append((employee, partner))
            count += 1
        for employee, partner_tab in partner_links:
            employee.shift_partner = Employee.objects.filter(tab_number=partner_tab).first()
            employee.save(update_fields=["shift_partner"])
        self.stdout.write(self.style.SUCCESS(f"Импортировано сотрудников: {count}"))
