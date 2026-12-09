from django.db import models

from lodging.models import Camp, Employee


class SportObject(models.Model):
    name = models.CharField(max_length=100)  # Фитнес-зал, Футбол
    camp = models.ForeignKey(Camp, on_delete=models.CASCADE)
    capacity = models.IntegerField()
    instructor_name = models.CharField(max_length=100)

    class Meta:
        verbose_name = "спортивный объект"
        verbose_name_plural = "спортивные объекты"

    def __str__(self):
        return f"{self.name} ({self.camp.name})"


class SportSlot(models.Model):
    WEEKDAYS = [
        ("MON", "Пн"), ("TUE", "Вт"), ("WED", "Ср"),
        ("THU", "Чт"), ("FRI", "Пт"), ("SAT", "Сб"), ("SUN", "Вс"),
    ]

    sport_object = models.ForeignKey(SportObject, on_delete=models.CASCADE)
    weekday = models.CharField(max_length=3, choices=WEEKDAYS)
    start_time = models.TimeField()
    end_time = models.TimeField()
    slot_type = models.CharField(max_length=50)  # Свободное посещение / Секция

    class Meta:
        verbose_name = "занятие по расписанию"
        verbose_name_plural = "расписание занятий"

    def __str__(self):
        return f"{self.sport_object} {self.weekday} {self.start_time}-{self.end_time}"


class Booking(models.Model):
    STATUS = [("CONFIRMED", "Подтверждена"), ("CANCELLED", "Отменена")]

    slot = models.ForeignKey(SportSlot, on_delete=models.CASCADE)
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE)
    status = models.CharField(max_length=10, choices=STATUS, default="CONFIRMED")

    class Meta:
        verbose_name = "запись на занятие"
        verbose_name_plural = "записи на занятия"
        constraints = [models.UniqueConstraint(fields=("slot", "employee"), name="unique_booking_per_employee_slot")]

    def __str__(self):
        return f"{self.employee} — {self.slot}"


class Attendance(models.Model):
    STATUS = [("PRESENT", "Пришёл"), ("ABSENT", "Не пришёл")]

    booking = models.OneToOneField(Booking, on_delete=models.CASCADE)
    status = models.CharField(max_length=10, choices=STATUS)

    class Meta:
        verbose_name = "посещение"
        verbose_name_plural = "посещаемость"

    def __str__(self):
        return f"{self.booking}: {self.get_status_display()}"
