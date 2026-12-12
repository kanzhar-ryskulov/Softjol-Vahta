from django.contrib import admin

from .models import Attendance, Booking, SportInstructor, SportObject, SportSlot


@admin.register(SportObject)
class SportObjectAdmin(admin.ModelAdmin):
    list_display = ("name", "camp", "capacity", "instructor_name")
    list_filter = ("camp",)
    search_fields = ("name", "camp__name", "instructor_name")


@admin.register(SportSlot)
class SportSlotAdmin(admin.ModelAdmin):
    list_display = ("sport_object", "weekday", "start_time", "end_time", "slot_type")
    list_filter = ("weekday", "slot_type", "sport_object__camp", "sport_object")
    search_fields = ("sport_object__name", "slot_type")


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = ("employee", "slot", "status")
    list_filter = ("status", "slot__weekday", "slot__sport_object__camp")
    search_fields = ("employee__tab_number", "employee__full_name", "slot__sport_object__name")
    autocomplete_fields = ("employee",)


@admin.register(Attendance)
class AttendanceAdmin(admin.ModelAdmin):
    list_display = ("booking", "session_date", "status", "checked_in_at", "marked_by")
    list_filter = ("status", "session_date", "booking__slot__weekday")
    search_fields = ("booking__employee__tab_number", "booking__employee__full_name")


@admin.register(SportInstructor)
class SportInstructorAdmin(admin.ModelAdmin):
    list_display = ("full_name", "user")
    search_fields = ("full_name", "user__username")
    filter_horizontal = ("sport_objects",)
