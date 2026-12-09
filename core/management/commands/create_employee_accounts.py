import csv
import os
import secrets
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from lodging.models import Employee


class Command(BaseCommand):
    help = "Создаёт аккаунты сотрудникам и сохраняет временные пароли в защищённый CSV."

    def add_arguments(self, parser):
        parser.add_argument(
            "--output",
            default="employee_initial_credentials.csv",
            help="Файл с логинами и начальными паролями (не публикуйте его).",
        )
        parser.add_argument(
            "--resume-existing",
            action="store_true",
            help="Использовать логины и пароли из уже созданного файла учетных данных.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        user_model = get_user_model()
        output = Path(options["output"]).expanduser().resolve()
        resume = options["resume_existing"]
        if output.exists() and not resume:
            raise CommandError(f"Файл уже существует: {output}. Укажите другой путь.")
        saved_passwords = {}
        if resume:
            if not output.exists():
                raise CommandError(f"Файл для продолжения не найден: {output}")
            with output.open(encoding="utf-8-sig", newline="") as file:
                for row in csv.DictReader(file, delimiter=";"):
                    saved_passwords[row["Табельный номер"]] = row["Начальный пароль"]

        employees = list(Employee.objects.filter(user__isnull=True).order_by("tab_number"))
        pending = []
        for employee in employees:
            username = employee.tab_number
            if user_model.objects.filter(username=username).exists():
                raise CommandError(
                    f"Логин {username} уже занят. Сначала проверьте пользователя в админке."
                )
            password = saved_passwords.get(employee.tab_number) if resume else secrets.token_urlsafe(15)
            if not password:
                raise CommandError(f"Для табельного номера {employee.tab_number} нет пароля в файле.")
            pending.append((employee, username, password))

        if not resume:
            output.parent.mkdir(parents=True, exist_ok=True)
            descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            try:
                file_context = os.fdopen(descriptor, "w", encoding="utf-8-sig", newline="")
            except Exception:
                os.close(descriptor)
                raise
            with file_context as file:
                writer = csv.writer(file, delimiter=";")
                writer.writerow(("Табельный номер", "ФИО", "Логин", "Начальный пароль"))
                for employee, username, password in pending:
                    writer.writerow((employee.tab_number, employee.full_name, username, password))

        try:
            for employee, username, password in pending:
                user = user_model.objects.create_user(
                    username=username,
                    password=password,
                    first_name=employee.full_name[:150],
                )
                employee.user = user
                employee.save(update_fields=["user"])
        except Exception:
            if not resume:
                output.unlink(missing_ok=True)
            raise

        self.stdout.write(self.style.SUCCESS(
            f"Создано аккаунтов: {len(pending)}. Данные сохранены в {output} (доступ только владельцу файла)."
        ))
