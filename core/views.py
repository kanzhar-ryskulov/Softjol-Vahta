import io
import os
import tempfile
import uuid
from pathlib import Path

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView
from django.core.management import call_command
from django.http import FileResponse, Http404
from django.shortcuts import redirect, render
from django.utils import timezone

from lodging.models import EmployeeNotification, Stay

IMPORTS = {
    "employees": ("Сотрудники", "import_employees", "Загрузите CSV со списком сотрудников."),
    "rooms": ("Комнаты и корпуса", "import_rooms", "Загрузите CSV с лагерями, корпусами и комнатами."),
    "beds": ("Койко-места", "import_beds", "Сначала импортируйте комнаты."),
    "stays": ("Начальное заселение", "import_initial_stays", "Загрузите CSV с текущими проживающими."),
    "sports": ("Спортивные объекты и расписание", "import_sports", "Нужны два CSV: объекты и расписание."),
}


def index(request):
    return render(request, "core/index.html")


class PortalLoginView(LoginView):
    template_name = "core/login.html"
    redirect_authenticated_user = True


class PortalLogoutView(LogoutView):
    next_page = "core:index"


@login_required
def account(request):
    employee = getattr(request.user, "employee_profile", None)
    instructor = getattr(request.user, "sport_instructor_profile", None)
    stays = []
    bookings = []
    notifications = []
    current_stay = None
    next_stay = None
    unread_notifications = 0
    if employee:
        today = timezone.localdate()
        employee_stays = Stay.objects.filter(employee=employee, check_out__gte=today).select_related(
            "bed__room__building__camp"
        ).order_by("check_in", "check_out")
        from sports.models import Booking

        bookings = Booking.objects.filter(
            employee=employee, status="CONFIRMED"
        ).select_related("slot__sport_object").order_by(
            "slot__weekday", "slot__start_time"
        )
        notifications = EmployeeNotification.objects.filter(employee=employee)[:20]
        unread_notifications = EmployeeNotification.objects.filter(
            employee=employee, is_read=False
        ).count()
        current_stay = employee_stays.filter(check_in__lte=today, check_out__gt=today).first()
        next_stay = employee_stays.filter(check_in__gt=today).first()
        stays = employee_stays[:20]
    else:
        today = timezone.localdate()
    return render(request, "core/account.html", {
        "employee": employee,
        "stays": stays,
        "bookings": bookings,
        "notifications": notifications,
        "today": today,
        "current_stay": current_stay,
        "next_stay": next_stay,
        "unread_notifications": unread_notifications,
        "instructor": instructor,
    })


@staff_member_required(login_url="core:login")
def management(request):
    from lodging.models import AllocationBatch, Bed, Camp, Employee, Room, Stay
    from sports.models import SportObject, SportSlot

    counts = {
        "camps": Camp.objects.count(), "employees": Employee.objects.count(),
        "rooms": Room.objects.count(), "beds": Bed.objects.count(),
        "stays": Stay.objects.count(), "sport_objects": SportObject.objects.count(),
        "sport_slots": SportSlot.objects.count(),
        "allocation_batches": AllocationBatch.objects.count(),
    }
    batches = AllocationBatch.objects.select_related("uploaded_by", "cancelled_by")[:20]
    recent_stays = Stay.objects.select_related(
        "employee", "bed__room__building__camp"
    ).order_by("-check_in")[:8]
    return render(request, "core/management.html", {
        "imports": IMPORTS, "counts": counts, "batches": batches,
        "recent_stays": recent_stays,
    })


@staff_member_required(login_url="core:login")
def import_data(request, kind):
    from .forms import CSVImportForm

    if kind not in IMPORTS:
        raise Http404
    title, command, description = IMPORTS[kind]
    form = CSVImportForm(request.POST or None, request.FILES or None, sports=(kind == "sports"))
    output = ""
    credentials_key = None
    if request.method == "POST" and form.is_valid():
        try:
            with tempfile.TemporaryDirectory(prefix="camp-import-") as temporary_dir:
                csv_path = Path(temporary_dir) / "upload.csv"
                with csv_path.open("wb") as target:
                    for chunk in form.cleaned_data["file"].chunks():
                        target.write(chunk)
                stdout = io.StringIO()
                if kind == "sports":
                    schedule_path = Path(temporary_dir) / "schedule.csv"
                    with schedule_path.open("wb") as target:
                        for chunk in form.cleaned_data["schedule_file"].chunks():
                            target.write(chunk)
                    call_command(command, str(csv_path), str(schedule_path), stdout=stdout)
                else:
                    call_command(command, str(csv_path), stdout=stdout)
                output = stdout.getvalue()
            if kind == "employees":
                from lodging.models import Employee

                if Employee.objects.filter(user__isnull=True).exists():
                    credentials_key = f"employee_credentials_{uuid.uuid4().hex}.csv"
                    credentials_path = Path.cwd() / credentials_key
                    account_output = io.StringIO()
                    call_command("create_employee_accounts", output=str(credentials_path), stdout=account_output)
                    os.chmod(credentials_path, 0o600)
                    request.session["latest_credentials_file"] = credentials_key
                    output += account_output.getvalue()
                messages.success(request, "Сотрудники импортированы." + (" Подготовлен защищённый файл с логинами и начальными паролями новых аккаунтов." if credentials_key else " Для импортированных сотрудников аккаунты уже существуют."))
            else:
                messages.success(request, "Импорт завершён.")
        except Exception as exc:
            form.add_error(None, f"Импорт не выполнен: {exc}")
    return render(request, "core/import_data.html", {
        "form": form, "kind": kind, "title": title, "description": description,
        "output": output, "credentials_ready": bool(credentials_key),
    })


@staff_member_required(login_url="core:login")
def download_credentials(request):
    filename = request.session.get("latest_credentials_file", "")
    if not filename or Path(filename).name != filename or not filename.startswith("employee_credentials_"):
        raise Http404
    path = Path.cwd() / filename
    if not path.is_file():
        raise Http404
    return FileResponse(path.open("rb"), as_attachment=True, filename="учётные_данные_сотрудников.csv")
