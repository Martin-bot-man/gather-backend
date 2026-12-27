from django.urls import path
from .views import Collection, Convert, Detail

urlpatterns = [
    path("", Collection.as_view()),
    path("<uuid:pk>/", Detail.as_view()),
    path("from-poll/<uuid:pk>/", Convert.as_view()),
]
