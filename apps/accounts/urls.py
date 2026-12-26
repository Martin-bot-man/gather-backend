
from django.urls import path

from .password_reset_views import (
    ForgotPasswordView,
    ResetPasswordView,
)

from .verification_views import (
    ResendVerificationView,
    VerifyEmailView,
)

from .views import (
    CSRFView,
    RegisterView,
    LoginView,
    LogoutView,
    ProfileView,
)


app_name = "accounts"



urlpatterns = [
    path("csrf/", CSRFView.as_view(), name="csrf"),
    path("register/", RegisterView.as_view(), name="register"),
    path("login/", LoginView.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("me/", ProfileView.as_view(), name="profile"),
    path(
    "resend-verification/",
    ResendVerificationView.as_view(),
    name="resend-verification",
),

path(
    "verify-email/",
    VerifyEmailView.as_view(),
    name="verify-email",
),

]
urlpatterns += [
    path(
        "forgot-password/",
        ForgotPasswordView.as_view(),
        name="forgot-password",
    ),
    path(
        "reset-password/",
        ResetPasswordView.as_view(),
        name="reset-password",
    ),
]
