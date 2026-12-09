from datetime import date, datetime
import time
from uuid import uuid4

from django.db import OperationalError, transaction
from django.db.models import Q

from lodging.models import AllocationBatch, Bed, Camp, Employee, EmployeeNotification, Stay, UnassignedRecord


def _as_date(value, default=None):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if value:
        for fmt in ("%d.%m.%Y", "%Y-%m-%d", "%d/%m/%Y"):
            try:
                return datetime.strptime(str(value).strip(), fmt).date()
            except ValueError:
                pass
    return default


def _value(row, *names, default=""):
    def normalize(text):
        return "".join(char.lower() for char in str(text).replace("ё", "е") if char.isalnum())

    normalized = {normalize(key): value for key, value in row.items() if key}
    for name in names:
        key = normalize(name)
        if key in normalized and normalized[key] not in (None, ""):
            return normalized[key]
    return default


def _gender(value):
    value = str(value or "").strip().lower()
    if value in {"ж", "жен", "женский", "f", "female"}:
        return "F"
    if value in {"м", "муж", "мужской", "m", "male"}:
        return "M"
    return ""


def _shift(value):
    value = str(value or "").strip().lower()
    if value in {"день", "дневная", "дневная смена", "day", "д"}:
        return "DAY"
    if value in {"ночь", "ночная", "ночная смена", "night", "н"}:
        return "NIGHT"
    return ""


def _room_allowed(bed, camp, gender):
    room = bed.room
    if room.building.camp_id != camp.id or room.status != "ACTIVE":
        return False
    return room.is_female_floor if gender == "F" else not room.is_female_floor


def _bed_available(bed, employee, tab_number, check_in, check_out):
    if Stay.objects.filter(
        bed=bed,
        check_in__lt=check_out,
        check_out__gt=check_in,
    ).exclude(employee=employee).exists():
        return False

    room_conflicts = Stay.objects.filter(
        bed__room=bed.room,
        check_in__lt=check_out,
        check_out__gt=check_in,
        employee__shift_type=employee.shift_type,
    ).exclude(employee=employee)
    return not room_conflicts.exists()


def _find_or_create_employee(row):
    tab_number = str(_value(row, "Таб. №", "Таб №", "Табельный №", "Табельный номер", "tab_number")).strip()
    employee = Employee.objects.filter(tab_number=tab_number).first() if tab_number else None
    if employee:
        return employee

    full_name = str(_value(row, "ФИО", "Ф.И.О.", "full_name", default="Без имени")).strip()
    camp_name = str(_value(row, "Лагерь", "Вахтовый городок", "Название лагеря", "camp", default="")).strip()
    camp = Camp.objects.filter(name__iexact=camp_name).first() if camp_name else None
    gender = _gender(_value(row, "Пол", "gender"))
    shift_type = _shift(_value(row, "Смена", "Тип смены", "shift_type"))
    if not camp or not gender or not shift_type:
        return None

    if not tab_number:
        tab_number = f"TMP{uuid4().hex[:7].upper()}"
    employee, _ = Employee.objects.get_or_create(
        tab_number=tab_number,
        defaults={"full_name": full_name, "gender": gender, "camp": camp, "shift_type": shift_type},
    )
    return employee


def _close_departures(departures, current_date):
    closed = 0
    for row in departures:
        tab_number = str(_value(row, "Таб. №", "Таб №", "Табельный №", "Табельный номер", "tab_number")).strip()
        employee = Employee.objects.filter(tab_number=tab_number).first() if tab_number else None
        if not employee:
            continue
        departure_date = _as_date(
            _value(row, "Дата выезда", "Дата", "departure_date"), current_date
        )
        for stay in Stay.objects.filter(employee=employee, check_out__gt=departure_date):
            if departure_date > stay.check_in:
                stay.check_out = departure_date
                stay.save(update_fields=["check_out"])
                closed += 1
    return closed


def auto_allocate(arrivals, current_date=None, departures=None, batch=None):
    for attempt in range(4):
        try:
            return _auto_allocate_once(arrivals, current_date, departures, batch)
        except OperationalError as exc:
            message = str(exc).lower()
            if attempt == 3 or not ("locked" in message or "busy" in message):
                raise
            time.sleep(0.25 * (2 ** attempt))


@transaction.atomic
def _auto_allocate_once(arrivals, current_date=None, departures=None, batch=None):
    """Create stays for arrival rows and retain people who could not be placed."""
    current_date = current_date or date.today()
    _close_departures(departures or [], current_date)
    allocated, unassigned = [], []

    for row in arrivals:
        employee = _find_or_create_employee(row)
        full_name = str(_value(row, "ФИО", "Ф.И.О.", "full_name", default="Без имени")).strip()
        tab_number = str(_value(row, "Таб. №", "Таб №", "Табельный №", "Табельный номер", "tab_number")).strip()
        camp_name = str(_value(row, "Лагерь", "Вахтовый городок", "Название лагеря", "camp", default="")).strip()
        shift_type = _shift(_value(row, "Смена", "Тип смены", "shift_type"))
        check_in = _as_date(_value(row, "Дата заезда", "Заезд", "arrival_date"), current_date)
        check_out = _as_date(_value(row, "Дата выезда", "Выезд", "departure_date"))

        reason = "нет мест по правилам"
        if not employee:
            reason = "не удалось определить лагерь, пол или тип смены сотрудника"
        elif not check_out or check_out <= check_in:
            reason = "не указана корректная дата выезда"
        else:
            existing_stay = Stay.objects.filter(
                employee=employee, check_in__lt=check_out, check_out__gt=check_in
            ).order_by("check_in").first()
            existing_conflict = False
            if existing_stay and existing_stay.allocation_batch_id != getattr(batch, "id", None):
                reason = (
                    f"уже есть проживание {existing_stay.check_in:%d.%m.%Y}–"
                    f"{existing_stay.check_out:%d.%m.%Y}; сначала отмените или скорректируйте прежнюю загрузку"
                )
                existing_stay = None
                existing_conflict = True
            beds = Bed.objects.select_related("room__building__camp").order_by("room__number", "code")
            fixed = beds.filter(
                Q(primary_worker_tab=tab_number) | Q(secondary_worker_tab=tab_number)
            ) if tab_number else beds.none()
            fixed_ids = set(fixed.values_list("id", flat=True))
            candidates = list(fixed)
            if existing_stay and existing_stay.bed_id not in fixed_ids:
                candidates.append(existing_stay.bed)
            candidates += [bed for bed in beds if bed.id not in fixed_ids and (
                not existing_stay or bed.id != existing_stay.bed_id
            )]
            placed = False
            for bed in candidates if employee and not existing_conflict else []:
                if _room_allowed(bed, employee.camp, employee.gender) and _bed_available(
                    bed, employee, tab_number, check_in, check_out
                ):
                    if existing_stay:
                        stay = existing_stay
                        stay.bed = bed
                        stay.check_in = check_in
                        stay.check_out = check_out
                        stay.save(update_fields=["bed", "check_in", "check_out"])
                    else:
                        stay = Stay.objects.create(
                            bed=bed, employee=employee, check_in=check_in, check_out=check_out,
                            allocation_batch=batch,
                        )
                    room = bed.room
                    notification = EmployeeNotification.objects.filter(
                        employee=employee, stay=stay
                    ).first()
                    notification_values = {
                        "title": "Вам назначено место",
                        "message": (
                            f"Вы заселены в лагерь «{room.building.camp.name}», "
                            f"корпус {room.building.code}, комнату {room.number}, "
                            f"койко-место {bed.code} с {check_in:%d.%m.%Y} "
                            f"по {check_out:%d.%m.%Y}."
                        ),
                    }
                    if notification:
                        for field, value in notification_values.items():
                            setattr(notification, field, value)
                        notification.is_read = False
                        notification.save(update_fields=[*notification_values.keys(), "is_read"])
                    else:
                        EmployeeNotification.objects.create(
                            employee=employee, stay=stay, **notification_values
                        )
                    allocated.append(stay)
                    placed = True
                    break
            if placed:
                continue

        unassigned.append(UnassignedRecord.objects.create(
            full_name=full_name,
            tab_number=tab_number,
            camp_name=camp_name or (employee.camp.name if employee else ""),
            shift_type=shift_type or (employee.shift_type if employee else ""),
            reason=reason,
            allocation_batch=batch,
        ))

    return allocated, unassigned
