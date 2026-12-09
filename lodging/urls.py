from django.urls import path

from . import views

app_name = "lodging"
urlpatterns = [
    path("", views.rooms_overview, name="overview"),
    path("rooms/", views.rooms_overview, name="rooms"),
    path("upload-shift/", views.upload_shift, name="upload"),
    path("upload-shift/result/<int:batch_id>/", views.allocation_result, name="allocation_result"),
    path("upload-shift/<int:batch_id>/cancel/", views.cancel_allocation, name="cancel_allocation"),
    path("upload/", views.upload_shift, name="upload_legacy"),
    path("rooms/<int:room_id>/", views.room_detail, name="room_detail"),
    path("unassigned/", views.unassigned, name="unassigned"),
    path("stays/", views.manage_stays, name="manage_stays"),
    path("stays/<int:stay_id>/delete/", views.delete_stay, name="delete_stay"),
]
