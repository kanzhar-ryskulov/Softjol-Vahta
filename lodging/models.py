from django.conf import settings
from django.db import models


class Camp(models.Model):
    name = models.CharField(max_length=100)

    class Meta:
        verbose_name = "вахтовый городок"
        verbose_name_plural = "вахтовые городки"

    def __str__(self):
        return self.name


class Building(models.Model):
    camp = models.ForeignKey(Camp, on_delete=models.CASCADE)
    code = models.CharField(max_length=10)  # П1, П2, Л1

    class Meta:
        verbose_name = "корпус"
        verbose_name_plural = "корпуса"
        constraints = [models.UniqueConstraint(fields=("camp", "code"), name="unique_building_code_per_camp")]

    def __str__(self):
        return f"{self.code} ({self.camp.name})"


class Room(models.Model):
    STATUS_CHOICES = [("ACTIVE", "Работает"), ("REPAIR", "На ремонте")]

    building = models.ForeignKey(Building, on_delete=models.CASCADE)
    number = models.CharField(max_length=10)  # П1-101
    floor = models.IntegerField()
    beds_capacity = models.IntegerField()
    is_female_floor = models.BooleanField(default=False)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="ACTIVE")

    class Meta:
        verbose_name = "комната"
        verbose_name_plural = "комнаты"
        constraints = [models.UniqueConstraint(fields=("building", "number"), name="unique_room_number_per_building")]

    def __str__(self):
        return self.number


class Employee(models.Model):
    GENDER_CHOICES = [("M", "М"), ("F", "Ж")]
    SHIFT_CHOICES = [("DAY", "Дневная"), ("NIGHT", "Ночная")]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="employee_profile",
        verbose_name="аккаунт пользователя",
    )
    tab_number = models.CharField(max_length=10, unique=True)
    full_name = models.CharField(max_length=200)
    gender = models.CharField(max_length=1, choices=GENDER_CHOICES)
    camp = models.ForeignKey(Camp, on_delete=models.PROTECT)
    shift_type = models.CharField(max_length=5, choices=SHIFT_CHOICES)
    shift_partner = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        verbose_name = "сотрудник"
        verbose_name_plural = "сотрудники"

    def __str__(self):
        return f"{self.tab_number} {self.full_name}"


class Bed(models.Model):
    room = models.ForeignKey(Room, on_delete=models.CASCADE)
    code = models.CharField(max_length=20)  # П2-101-1
    primary_worker_tab = models.CharField(max_length=10, blank=True)
    secondary_worker_tab = models.CharField(max_length=10, blank=True)

    class Meta:
        verbose_name = "койко-место"
        verbose_name_plural = "койко-места"
        constraints = [models.UniqueConstraint(fields=("code",), name="unique_bed_code")]

    def __str__(self):
        return self.code


class AllocationBatch(models.Model):
    STATUS_CHOICES = [("COMPLETED", "Выполнена"), ("CANCELLED", "Отменена")]

    source_filename = models.CharField(max_length=255, verbose_name="файл")
    file_hash = models.CharField(max_length=64, db_index=True, verbose_name="контрольная сумма файла")
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="allocation_batches", verbose_name="загрузил",
    )
    uploaded_at = models.DateTimeField(auto_now_add=True, verbose_name="дата загрузки")
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="COMPLETED", verbose_name="статус")
    employee_count = models.PositiveIntegerField(default=0, verbose_name="сотрудников в файле")
    allocated_count = models.PositiveIntegerField(default=0, verbose_name="размещено")
    unassigned_count = models.PositiveIntegerField(default=0, verbose_name="без места")
    cancelled_at = models.DateTimeField(null=True, blank=True, verbose_name="дата отмены")
    cancelled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="cancelled_allocation_batches", verbose_name="отменил",
    )

    class Meta:
        verbose_name = "загрузка вахты"
        verbose_name_plural = "загрузки вахты"
        ordering = ("-uploaded_at",)

    def __str__(self):
        return f"{self.source_filename} · {self.uploaded_at:%d.%m.%Y %H:%M}"


class Stay(models.Model):
    bed = models.ForeignKey(Bed, on_delete=models.PROTECT)
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT)
    allocation_batch = models.ForeignKey(
        AllocationBatch, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="stays", verbose_name="загрузка вахты",
    )
    check_in = models.DateField()
    check_out = models.DateField()

    class Meta:
        verbose_name = "проживание"
        verbose_name_plural = "проживания"

    def __str__(self):
        return f"{self.employee} @ {self.bed}"


class EmployeeNotification(models.Model):
    employee = models.ForeignKey(
        Employee, on_delete=models.CASCADE, related_name="notifications", verbose_name="сотрудник"
    )
    stay = models.ForeignKey(
        Stay, null=True, blank=True, on_delete=models.SET_NULL, verbose_name="проживание"
    )
    title = models.CharField(max_length=150, verbose_name="заголовок")
    message = models.TextField(verbose_name="сообщение")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="создано")
    is_read = models.BooleanField(default=False, verbose_name="прочитано")

    class Meta:
        verbose_name = "уведомление сотрудника"
        verbose_name_plural = "уведомления сотрудников"
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.employee}: {self.title}"


class UnassignedRecord(models.Model):
    SHIFT_CHOICES = Employee.SHIFT_CHOICES

    full_name = models.CharField(max_length=200)
    tab_number = models.CharField(max_length=30, blank=True)
    camp_name = models.CharField(max_length=100, blank=True)
    shift_type = models.CharField(max_length=5, choices=SHIFT_CHOICES, blank=True)
    reason = models.CharField(max_length=250)
    allocation_batch = models.ForeignKey(
        AllocationBatch, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="unassigned", verbose_name="загрузка вахты",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "сотрудник без места"
        verbose_name_plural = "сотрудники без места"
        ordering = ("-created_at", "full_name")

    def __str__(self):
        return f"{self.tab_number} {self.full_name}".strip()
