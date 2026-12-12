import base64
from datetime import datetime
from io import BytesIO

import qrcode
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from .models import Attendance, Booking, SportSlot

CHECKIN_SALT = "sports.session-checkin"
WEEKDAYS = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")


def _instructor_profile(user):
    return getattr(user, "sport_instructor_profile", None)


def _can_manage_sports(user):
    return user.is_authenticated and (user.is_staff or _instructor_profile(user) is not None)


def _can_manage_slot(user, slot):
    if user.is_staff:
        return True
    instructor = _instructor_profile(user)
    return bool(instructor and instructor.sport_objects.filter(pk=slot.sport_object_id).exists())


@login_required
def schedule(request):
    employee = getattr(request.user, "employee_profile", None)
    if not employee:
        messages.info(request, "К этому аккаунту пока не привязан профиль сотрудника.")
        return render(request, "sports/schedule.html", {"slots": [], "employee": None})

    if request.method == "POST":
        slot = get_object_or_404(
            SportSlot.objects.select_related("sport_object"),
            pk=request.POST.get("slot_id"), sport_object__camp=employee.camp,
        )
        from django.db import transaction

        with transaction.atomic():
            slot = SportSlot.objects.select_for_update().select_related("sport_object").get(pk=slot.pk)
            booking = Booking.objects.filter(slot=slot, employee=employee).first()
            if booking and booking.status == "CONFIRMED":
                messages.info(request, "Вы уже записаны на это занятие.")
            else:
                booked = Booking.objects.filter(slot=slot, status="CONFIRMED").count()
                if booked >= slot.sport_object.capacity:
                    messages.error(request, "Свободных мест на это занятие уже нет.")
                elif booking:
                    booking.status = "CONFIRMED"
                    booking.save(update_fields=["status"])
                    messages.success(request, "Запись восстановлена.")
                else:
                    Booking.objects.create(slot=slot, employee=employee)
                    messages.success(request, "Вы записаны на занятие.")
        return redirect("sports:schedule")

    slots = SportSlot.objects.filter(sport_object__camp=employee.camp).select_related("sport_object").order_by(
        "weekday", "start_time", "sport_object__name"
    )
    booking_by_slot = {
        booking.slot_id: booking
        for booking in Booking.objects.filter(employee=employee).select_related("slot")
    }
    attendance_by_booking = {
        attendance.booking_id: attendance
        for attendance in Attendance.objects.filter(
            booking__employee=employee,
            session_date=timezone.localdate(),
            status="PRESENT",
        )
    }
    slot_data = []
    for slot in slots:
        booked = Booking.objects.filter(slot=slot, status="CONFIRMED").count()
        own_booking = booking_by_slot.get(slot.id)
        slot_data.append({
            "slot": slot,
            "booked": booked,
            "capacity": slot.sport_object.capacity,
            "has_space": booked < slot.sport_object.capacity,
            "is_booked": bool(own_booking and own_booking.status == "CONFIRMED"),
            "booking": own_booking,
            "attended_today": bool(own_booking and own_booking.id in attendance_by_booking),
        })
    return render(request, "sports/schedule.html", {"slots": slot_data, "employee": employee})


@login_required
def trainer_dashboard(request):
    if not _can_manage_sports(request.user):
        return HttpResponseForbidden("Эта страница доступна тренерам и руководителям.")
    today = timezone.localdate()
    slots = SportSlot.objects.select_related("sport_object", "sport_object__camp").order_by(
        "weekday", "start_time", "sport_object__name"
    )
    if not request.user.is_staff:
        instructor = _instructor_profile(request.user)
        slots = slots.filter(sport_object__instructors=instructor).distinct()

    entries = []
    for slot in slots:
        confirmed = Booking.objects.filter(slot=slot, status="CONFIRMED")
        entries.append({
            "slot": slot,
            "booked": confirmed.count(),
            "capacity": slot.sport_object.capacity,
            "present": Attendance.objects.filter(
                booking__in=confirmed, session_date=today, status="PRESENT"
            ).count(),
            "is_today": slot.weekday == WEEKDAYS[today.weekday()],
        })
    return render(request, "sports/trainer_dashboard.html", {
        "entries": entries,
        "today": today,
        "instructor": _instructor_profile(request.user),
    })


@login_required
def slot_attendance(request, slot_id):
    slot = get_object_or_404(SportSlot.objects.select_related("sport_object", "sport_object__camp"), pk=slot_id)
    if not _can_manage_slot(request.user, slot):
        return HttpResponseForbidden("У вас нет доступа к посещаемости этого занятия.")

    today = timezone.localdate()
    requested_date = request.POST.get("date", "") if request.method == "POST" else request.GET.get("date", "")
    try:
        session_date = datetime.strptime(requested_date, "%Y-%m-%d").date() if requested_date else today
    except ValueError:
        session_date = today

    bookings = list(
        Booking.objects.filter(slot=slot, status="CONFIRMED")
        .select_related("employee")
        .order_by("employee__full_name")
    )
    if request.method == "POST":
        present_ids = {int(value) for value in request.POST.getlist("present") if value.isdigit()}
        for booking in bookings:
            is_present = booking.pk in present_ids
            Attendance.objects.update_or_create(
                booking=booking,
                session_date=session_date,
                defaults={
                    "status": "PRESENT" if is_present else "ABSENT",
                    "marked_by": request.user,
                    "checked_in_at": timezone.now() if is_present else None,
                },
            )
        messages.success(request, f"Посещаемость за {session_date:%d.%m.%Y} сохранена.")
        return redirect(f"{reverse('sports:attendance', args=[slot.id])}?date={session_date.isoformat()}")

    attendance_by_booking = {
        item.booking_id: item
        for item in Attendance.objects.filter(booking__in=bookings, session_date=session_date)
    }
    participants = [
        {"booking": booking, "attendance": attendance_by_booking.get(booking.id)}
        for booking in bookings
    ]
    return render(request, "sports/slot_attendance.html", {
        "slot": slot,
        "participants": participants,
        "session_date": session_date,
        "today": today,
    })


@login_required
def checkin_qr(request, slot_id):
    slot = get_object_or_404(SportSlot.objects.select_related("sport_object", "sport_object__camp"), pk=slot_id)
    if not _can_manage_slot(request.user, slot):
        return HttpResponseForbidden("У вас нет доступа к этому занятию.")
    today = timezone.localdate()
    if slot.weekday != WEEKDAYS[today.weekday()]:
        messages.error(request, "QR-код можно создать только в день занятия по расписанию.")
        return redirect("sports:trainer_dashboard")

    token = signing.dumps({"slot_id": slot.id, "date": today.isoformat()}, salt=CHECKIN_SALT)
    checkin_url = request.build_absolute_uri(reverse("sports:check_in", kwargs={"token": token}))
    image_buffer = BytesIO()
    qrcode.make(checkin_url).save(image_buffer, format="PNG")
    qr_image = "data:image/png;base64," + base64.b64encode(image_buffer.getvalue()).decode("ascii")
    return render(request, "sports/checkin_qr.html", {
        "slot": slot,
        "today": today,
        "qr_image": qr_image,
        "expires_minutes": 12 * 60,
    })


@login_required
def check_in(request, token):
    employee = getattr(request.user, "employee_profile", None)
    if not employee:
        messages.error(request, "Отметиться по QR-коду может только сотрудник с активным аккаунтом.")
        return redirect("sports:schedule")
    try:
        payload = signing.loads(token, salt=CHECKIN_SALT, max_age=12 * 60 * 60)
        slot_id = int(payload["slot_id"])
        session_date = datetime.strptime(payload["date"], "%Y-%m-%d").date()
    except (signing.BadSignature, signing.SignatureExpired, KeyError, TypeError, ValueError):
        messages.error(request, "QR-код недействителен или срок его действия истёк. Попросите тренера обновить код.")
        return redirect("sports:schedule")

    if session_date != timezone.localdate():
        messages.error(request, "Этот QR-код предназначен для другого дня.")
        return redirect("sports:schedule")
    slot = get_object_or_404(SportSlot.objects.select_related("sport_object"), pk=slot_id)
    booking = Booking.objects.filter(
        slot=slot, employee=employee, status="CONFIRMED"
    ).first()
    if not booking:
        messages.error(request, "Вы не записаны на это занятие. Сначала запишитесь через расписание.")
        return redirect("sports:schedule")

    if request.method != "POST":
        attendance = Attendance.objects.filter(booking=booking, session_date=session_date).first()
        return render(request, "sports/checkin_confirm.html", {
            "slot": slot,
            "booking": booking,
            "session_date": session_date,
            "already_checked_in": bool(attendance and attendance.status == "PRESENT"),
        })

    _, created = Attendance.objects.update_or_create(
        booking=booking,
        session_date=session_date,
        defaults={"status": "PRESENT", "marked_by": None, "checked_in_at": timezone.now()},
    )
    if created:
        messages.success(request, f"Посещение занятия «{slot.slot_type}» отмечено. Хорошей тренировки!")
    else:
        messages.info(request, "Ваше посещение на сегодня уже отмечено.")
    return redirect("sports:schedule")
