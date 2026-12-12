from django.urls import path

from . import views

app_name = "sports"
urlpatterns = [
    path("", views.schedule, name="home"),
    path("schedule/", views.schedule, name="schedule"),
    path("trainer/", views.trainer_dashboard, name="trainer_dashboard"),
    path("slot/<int:slot_id>/attendance/", views.slot_attendance, name="attendance"),
    path("slot/<int:slot_id>/checkin-qr/", views.checkin_qr, name="checkin_qr"),
    path("check-in/<str:token>/", views.check_in, name="check_in"),
    path("slots/<int:slot_id>/attendance/", views.slot_attendance, name="attendance_legacy"),
]
