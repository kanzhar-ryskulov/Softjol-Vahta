from django.db import models
from django.conf import settings
from django.utils import timezone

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


class SportInstructor(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="sport_instructor_profile",
        verbose_name="аккаунт пользователя",
    )
    full_name = models.CharField(max_length=200, verbose_name="ФИО тренера")
    sport_objects = models.ManyToManyField(
        SportObject,
        blank=True,
        related_name="instructors",
        verbose_name="спортивные объекты",
    )

    class Meta:
        verbose_name = "тренер"
        verbose_name_plural = "тренеры"
        ordering = ("full_name",)

    def __str__(self):
        return self.full_name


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

    booking = models.ForeignKey(Booking, on_delete=models.CASCADE, related_name="attendance_records")
    session_date = models.DateField(default=timezone.localdate, verbose_name="дата занятия")
    status = models.CharField(max_length=10, choices=STATUS)
    checked_in_at = models.DateTimeField(null=True, blank=True, verbose_name="время отметки")
    marked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="sports_attendance_marks",
        verbose_name="отметил",
    )

    class Meta:
        verbose_name = "посещение"
        verbose_name_plural = "посещаемость"
        ordering = ("-session_date",)
        constraints = [models.UniqueConstraint(
            fields=("booking", "session_date"), name="unique_attendance_per_booking_date"
        )]

    def __str__(self):
        return f"{self.booking}: {self.get_status_display()}"
