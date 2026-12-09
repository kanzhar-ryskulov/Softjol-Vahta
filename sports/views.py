from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render

from .models import Attendance, Booking, SportSlot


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
    slot_data = []
    for slot in slots:
        booked = Booking.objects.filter(slot=slot, status="CONFIRMED").count()
        own_booking = Booking.objects.filter(slot=slot, employee=employee, status="CONFIRMED").exists()
        slot_data.append({"slot": slot, "booked": booked, "capacity": slot.sport_object.capacity,
                          "has_space": booked < slot.sport_object.capacity, "is_booked": own_booking})
    return render(request, "sports/schedule.html", {"slots": slot_data, "employee": employee})


@staff_member_required(login_url="core:login")
def slot_attendance(request, slot_id):
    slot = get_object_or_404(SportSlot.objects.select_related("sport_object"), pk=slot_id)
    bookings = list(
        Booking.objects.filter(slot=slot, status="CONFIRMED")
        .select_related("employee")
        .order_by("employee__full_name")
    )
    if request.method == "POST":
        present_ids = {int(value) for value in request.POST.getlist("present") if value.isdigit()}
        for booking in bookings:
            Attendance.objects.update_or_create(
                booking=booking,
                defaults={"status": "PRESENT" if booking.pk in present_ids else "ABSENT"},
            )
        messages.success(request, "Посещаемость сохранена.")
        return redirect("sports:attendance", slot_id=slot.id)

    attendance_by_booking = {
        item.booking_id: item for item in Attendance.objects.filter(booking__in=bookings)
    }
    participants = [
        {"booking": booking, "attendance": attendance_by_booking.get(booking.id)}
        for booking in bookings
    ]
    return render(request, "sports/slot_attendance.html", {"slot": slot, "participants": participants})
