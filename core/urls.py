from django.urls import path

from . import views

app_name = "core"
urlpatterns = [
    path("", views.index, name="index"),
    path("accounts/login/", views.PortalLoginView.as_view(), name="login"),
    path("accounts/logout/", views.PortalLogoutView.as_view(), name="logout"),
    path("account/", views.account, name="account"),
    path("management/", views.management, name="management"),
    path("management/import/<str:kind>/", views.import_data, name="import_data"),
    path("management/credentials/", views.download_credentials, name="download_credentials"),
]
