from .fares import Fares
from .discovery import Assistant, Discover
from django.urls import path
from .views import Collection, Convert, Detail

urlpatterns = [
    path("fares/", Fares.as_view()),
    path("discover/", Discover.as_view()),
    path("assistant/", Assistant.as_view()),
    path("", Collection.as_view()),
    path("<uuid:pk>/", Detail.as_view()),
    path("from-poll/<uuid:pk>/", Convert.as_view()),
]
