import hashlib
from io import BytesIO

from django.db import transaction
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.db import OperationalError, transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from openpyxl import load_workbook

from .forms import ManualStayForm, ShiftUploadForm
from .models import AllocationBatch, Bed, EmployeeNotification, Room, Stay, UnassignedRecord
from .services.allocation import auto_allocate


def _sheet_rows(sheet):
    values = list(sheet.iter_rows(values_only=True))
    def normalize(value):
        return "".join(char.lower() for char in str(value or "").replace("ё", "е") if char.isalnum())

    def is_data_header(row):
        cells = {normalize(cell) for cell in row if cell is not None}
        has_tab = any(
            cell.startswith("таб") and ("номер" in cell or cell in {"таб", "таб№", "табельный"})
            for cell in cells
        )
        has_name = any("фио" in cell for cell in cells)
        return has_tab and has_name

    header_index = next((index for index, row in enumerate(values) if is_data_header(row)), None)
    if header_index is None:
        return []
    headers = [str(value).strip() if value is not None else "" for value in values[header_index]]
    return [
        {header: value for header, value in zip(headers, row) if header}
        for row in values[header_index + 1:]
        if row and any(value is not None for value in row)
    ]


def _employee_rows(rows):
    def normalize(value):
        return "".join(char.lower() for char in str(value or "").replace("ё", "е") if char.isalnum())

    valid = []
    for row in rows:
        fields = {normalize(key): value for key, value in row.items() if key}
        name = next((fields[key] for key in ("фио", "фамилияимяотчество", "fullname") if key in fields), None)
        tab = next((fields[key] for key in (
            "таб№", "таб№сотрудника", "табельныйномер", "табельный", "табномер", "tabnumber"
        ) if key in fields), None)
        if name not in (None, "") and (tab not in (None, "") or any(
            fields.get(key) not in (None, "") for key in ("лагерь", "название лагеря", "camp")
        )):
            valid.append(row)
    return valid


@staff_member_required(login_url="core:login")
def upload_shift(request):
    form = ShiftUploadForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        uploaded = form.cleaned_data["file"]
        workbook = None
        try:
            file_content = uploaded.read()
            file_hash = hashlib.sha256(file_content).hexdigest()
            already_done = AllocationBatch.objects.filter(
                file_hash=file_hash, status="COMPLETED"
            ).first()
            if already_done:
                messages.warning(
                    request,
                    f"Этот файл уже обработан {already_done.uploaded_at:%d.%m.%Y %H:%M}. "
                    "Повторное расселение не выполнялось.",
                )
                return redirect("lodging:allocation_result", batch_id=already_done.id)

            workbook = load_workbook(BytesIO(file_content), read_only=True, data_only=True)
            preferred_arrival_sheet = next((
                name for name in workbook.sheetnames
                if name.strip().lower() == "заезд" or name.strip().lower().startswith("заезд ")
            ), None)
            departure_sheet = next((name for name in workbook.sheetnames if name.strip().lower().startswith("выезд")), None)
            candidates = []
            for name in workbook.sheetnames:
                if name == departure_sheet:
                    continue
                parsed = _sheet_rows(workbook[name])
                valid_rows = _employee_rows(parsed)
                if valid_rows:
                    candidates.append((name, parsed, valid_rows))
            if preferred_arrival_sheet:
                chosen = next((candidate for candidate in candidates if candidate[0] == preferred_arrival_sheet), None)
            else:
                chosen = None
            if not chosen and candidates:
                chosen = max(candidates, key=lambda candidate: len(candidate[2]))
            if not chosen:
                raise ValueError(
                    "Не найден лист с таблицей сотрудников. Нужны столбцы «Таб. №» и «ФИО»; "
                    "проверьте, что загружен правильный Excel-файл."
                )
            arrival_sheet, arrivals, valid_arrivals = chosen
            if len(valid_arrivals) != len(arrivals):
                arrivals = valid_arrivals
            departures = _sheet_rows(workbook[departure_sheet]) if departure_sheet else []
            if not arrivals:
                raise ValueError(f"На листе «{arrival_sheet}» нет строк сотрудников.")
            tabs = [str(value).strip() for row in arrivals for key, value in row.items()
                    if key and "".join(c.lower() for c in key if c.isalnum()) in {"таб№", "табельныйномер"}
                    and value not in (None, "")]
            if len(tabs) != len(set(tabs)):
                raise ValueError("В файле есть повторяющиеся табельные номера. Исправьте список и загрузите его снова.")

            with transaction.atomic():
                already_done = AllocationBatch.objects.filter(
                    file_hash=file_hash, status="COMPLETED"
                ).first()
                if already_done:
                    messages.warning(
                        request,
                        f"Этот файл уже обработан {already_done.uploaded_at:%d.%m.%Y %H:%M}. "
                        "Повторное расселение не выполнялось.",
                    )
                    return redirect("lodging:allocation_result", batch_id=already_done.id)
                batch = AllocationBatch.objects.create(
                    source_filename=uploaded.name[:255],
                    file_hash=file_hash,
                    uploaded_by=request.user,
                    employee_count=len(arrivals),
                )
                allocated, unassigned = auto_allocate(
                    arrivals, timezone.localdate(), departures, batch=batch
                )
                batch.allocated_count = len(allocated)
                batch.unassigned_count = len(unassigned)
                batch.save(update_fields=["allocated_count", "unassigned_count"])
            messages.success(
                request,
                f"Загрузка сохранена. Размещено: {len(allocated)}; без места: {len(unassigned)}.",
            )
            return redirect("lodging:allocation_result", batch_id=batch.id)
        except OperationalError as exc:
            if "locked" in str(exc).lower() or "busy" in str(exc).lower():
                form.add_error("file", "База данных занята другой операцией. Подождите несколько секунд и загрузите файл ещё раз.")
            else:
                form.add_error("file", f"Ошибка базы данных: {exc}")
        except (ValueError, KeyError, OSError) as exc:
            form.add_error("file", str(exc))
        except Exception as exc:
            # Invalid or unreadable workbooks should return to the form with a useful message.
            form.add_error("file", f"Не удалось обработать файл: {exc}")
        finally:
            if workbook:
                workbook.close()
    return render(request, "lodging/upload_shift.html", {"form": form})


@staff_member_required(login_url="core:login")
def allocation_result(request, batch_id):
    batch = get_object_or_404(AllocationBatch, pk=batch_id)
    stays = Stay.objects.filter(allocation_batch=batch).select_related(
        "employee", "bed__room__building__camp"
    ).order_by("employee__full_name")
    unassigned = UnassignedRecord.objects.filter(allocation_batch=batch).order_by("full_name")
    return render(request, "lodging/allocation_result.html", {
        "batch": batch,
        "stays": stays,
        "unassigned": unassigned,
        "allocated_count": batch.allocated_count,
        "unassigned_count": batch.unassigned_count,
    })


@staff_member_required(login_url="core:login")
@require_POST
def cancel_allocation(request, batch_id):
    with transaction.atomic():
        batch = get_object_or_404(AllocationBatch.objects.select_for_update(), pk=batch_id)
        if batch.status == "COMPLETED":
            EmployeeNotification.objects.filter(stay__allocation_batch=batch).delete()
            batch.stays.all().delete()
            batch.unassigned.all().delete()
            batch.status = "CANCELLED"
            batch.cancelled_at = timezone.now()
            batch.cancelled_by = request.user
            batch.save(update_fields=["status", "cancelled_at", "cancelled_by"])
            messages.success(request, "Загрузка отменена: её заселения и уведомления удалены. История отмены сохранена.")
        else:
            messages.info(request, "Эта загрузка уже отменена.")
    return redirect("lodging:allocation_result", batch_id=batch.id)


@staff_member_required(login_url="core:login")
def rooms_overview(request):
    rooms = Room.objects.select_related("building__camp").order_by("building__camp__name", "building__code", "number")
    return render(request, "lodging/rooms_overview.html", {"rooms": rooms})


@staff_member_required(login_url="core:login")
def room_detail(request, room_id):
    room = get_object_or_404(Room.objects.select_related("building__camp"), pk=room_id)
    beds = Bed.objects.filter(room=room).prefetch_related("stay_set__employee").order_by("code")
    return render(request, "lodging/room_detail.html", {"room": room, "beds": beds})


@staff_member_required(login_url="core:login")
def unassigned(request):
    employees = UnassignedRecord.objects.all()
    return render(request, "lodging/unassigned.html", {"employees": employees})


@staff_member_required(login_url="core:login")
def manage_stays(request):
    form = ManualStayForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            stay = form.save()
            employee = stay.employee
            room = stay.bed.room
            EmployeeNotification.objects.create(
                employee=employee,
                stay=stay,
                title="Назначено место проживания",
                message=(
                    f"Вас заселили в лагерь «{room.building.camp.name}», "
                    f"корпус {room.building.code}, комната {room.number}, место {stay.bed.code}. "
                    f"Даты проживания: {stay.check_in:%d.%m.%Y} — {stay.check_out:%d.%m.%Y}."
                ),
            )
        messages.success(request, f"{employee.full_name} заселён(а) в комнату {room.number}.")
        return redirect("lodging:manage_stays")

    stays = Stay.objects.select_related(
        "employee", "bed__room__building__camp", "allocation_batch"
    ).order_by("-check_in", "employee__full_name")
    search = request.GET.get("q", "").strip()
    if search:
        from django.db.models import Q

        stays = stays.filter(
            Q(employee__full_name__icontains=search)
            | Q(employee__tab_number__icontains=search)
            | Q(bed__room__number__icontains=search)
        )
    return render(request, "lodging/manage_stays.html", {
        "form": form,
        "stays": stays[:300],
        "search": search,
        "today": timezone.localdate(),
    })


@staff_member_required(login_url="core:login")
@require_POST
def delete_stay(request, stay_id):
    stay = get_object_or_404(Stay.objects.select_related("employee", "bed__room"), pk=stay_id)
    employee_name = stay.employee.full_name
    room_number = stay.bed.room.number
    batch = stay.allocation_batch
    with transaction.atomic():
        EmployeeNotification.objects.filter(stay=stay).delete()
        stay.delete()
        if batch:
            batch.allocated_count = batch.stays.count()
            batch.save(update_fields=["allocated_count"])
    messages.success(request, f"Проживание {employee_name} в комнате {room_number} удалено.")
    return redirect("lodging:manage_stays")
