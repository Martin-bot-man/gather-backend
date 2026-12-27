
from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, path


def health_check(request):
    return JsonResponse({
        "service": "Gather API",
        "version": "1.0.0",
        "status": "online",
    })


urlpatterns = [
    path("", health_check, name="health"),
    path("admin/", admin.site.urls),
    path("api/v1/auth/", include("apps.accounts.urls")),
    path("api/v1/anywhere/", include("apps.anywhere.urls")),
    path("api/v1/trips/", include("apps.trips.urls")),
]
