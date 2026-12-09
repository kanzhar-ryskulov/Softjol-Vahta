from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("core.urls")),
    path("lodging/", include("lodging.urls")),
    path("sports/", include("sports.urls")),
]
