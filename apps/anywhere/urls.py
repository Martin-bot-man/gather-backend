from django.urls import path
from .views import Compare, Guest, Manage, Polls

urlpatterns = [
    path("compare/", Compare.as_view()),
    path("polls/", Polls.as_view()),
    path("polls/<uuid:pk>/", Manage.as_view()),
    path("guest/", Guest.as_view()),
]
