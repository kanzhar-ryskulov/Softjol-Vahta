from django.urls import path

from . import views

app_name = "sports"
urlpatterns = [
    path("", views.schedule, name="home"),
    path("schedule/", views.schedule, name="schedule"),
    path("slot/<int:slot_id>/attendance/", views.slot_attendance, name="attendance"),
    path("slots/<int:slot_id>/attendance/", views.slot_attendance, name="attendance_legacy"),
]
