from django.contrib import admin
from django.db.models import Prefetch
from django.utils import timezone
from django.utils.html import format_html
from django.urls import reverse

from .models import AllocationBatch, Bed, Building, Camp, Employee, EmployeeNotification, Room, Stay, UnassignedRecord


@admin.register(AllocationBatch)
class AllocationBatchAdmin(admin.ModelAdmin):
    list_display = ("source_filename", "uploaded_at", "uploaded_by", "status", "employee_count", "allocated_count", "unassigned_count")
    list_filter = ("status", "uploaded_at")
    search_fields = ("source_filename", "uploaded_by__username")
    readonly_fields = ("file_hash", "uploaded_at", "cancelled_at")

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Camp)
class CampAdmin(admin.ModelAdmin):
    list_display = ("name",)
    search_fields = ("name",)


@admin.register(Building)
class BuildingAdmin(admin.ModelAdmin):
    list_display = ("code", "camp")
    list_filter = ("camp",)
    search_fields = ("code", "camp__name")


@admin.register(Room)
class RoomAdmin(admin.ModelAdmin):
    list_display = ("number", "building", "floor", "beds_capacity", "is_female_floor", "status")
    list_filter = ("status", "is_female_floor", "building__camp", "building")
    search_fields = ("number", "building__code")


@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    list_display = ("tab_number", "full_name", "accommodation", "user", "gender", "camp", "shift_type", "shift_partner")
    list_filter = ("camp", "gender", "shift_type")
    search_fields = ("tab_number", "full_name")
    autocomplete_fields = ("shift_partner", "user")
    list_per_page = 100

    def get_queryset(self, request):
        today = timezone.localdate()
        stays = Stay.objects.filter(check_out__gt=today).select_related(
            "bed__room__building__camp"
        ).order_by("check_in", "check_out")
        return super().get_queryset(request).select_related("camp", "user", "shift_partner").prefetch_related(
            Prefetch("stay_set", queryset=stays, to_attr="admin_upcoming_stays")
        )

    @admin.display(description="Где живёт", ordering="tab_number")
    def accommodation(self, employee):
        today = timezone.localdate()
        stays = employee.admin_upcoming_stays
        stay = next((item for item in stays if item.check_in <= today < item.check_out), None)
        stay = stay or next((item for item in stays if item.check_in >= today), None)
        if not stay:
            return "Не расселён"
        room = stay.bed.room
        label = (
            f"{room.building.camp.name}, {room.building.code}, {room.number}, "
            f"койка {stay.bed.code} · {stay.check_in:%d.%m.%Y}–{stay.check_out:%d.%m.%Y}"
        )
        return format_html('<a href="{}">{}</a>', reverse("admin:lodging_stay_change", args=[stay.pk]), label)


@admin.register(Bed)
class BedAdmin(admin.ModelAdmin):
    list_display = ("code", "room", "primary_worker_tab", "secondary_worker_tab")
    list_filter = ("room__building__camp", "room__building", "room")
    search_fields = ("code", "primary_worker_tab", "secondary_worker_tab")


@admin.register(Stay)
class StayAdmin(admin.ModelAdmin):
    list_display = ("employee", "camp", "room", "bed", "check_in", "check_out", "allocation_batch")
    list_filter = ("check_in", "check_out", "bed__room__building__camp")
    search_fields = ("employee__tab_number", "employee__full_name", "bed__code")
    autocomplete_fields = ("employee", "bed", "allocation_batch")
    date_hierarchy = "check_in"
    actions = ("delete_selected_stays",)

    @admin.display(description="Лагерь")
    def camp(self, stay):
        return stay.bed.room.building.camp

    @admin.display(description="Комната")
    def room(self, stay):
        return stay.bed.room.number

    @admin.action(description="Удалить выбранные заселения и уведомления")
    def delete_selected_stays(self, request, queryset):
        self.delete_queryset(request, queryset)
        self.message_user(request, "Выбранные заселения и связанные уведомления удалены.")

    def delete_model(self, request, obj):
        EmployeeNotification.objects.filter(stay=obj).delete()
        super().delete_model(request, obj)

    def delete_queryset(self, request, queryset):
        EmployeeNotification.objects.filter(stay__in=queryset).delete()
        queryset.delete()


@admin.register(UnassignedRecord)
class UnassignedRecordAdmin(admin.ModelAdmin):
    list_display = ("full_name", "tab_number", "camp_name", "shift_type", "reason", "created_at")
    list_filter = ("shift_type", "camp_name", "created_at")
    search_fields = ("full_name", "tab_number", "camp_name", "reason")


@admin.register(EmployeeNotification)
class EmployeeNotificationAdmin(admin.ModelAdmin):
    list_display = ("employee", "title", "created_at", "is_read")
    list_filter = ("is_read", "created_at")
    search_fields = ("employee__tab_number", "employee__full_name", "title", "message")
