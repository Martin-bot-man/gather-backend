from rest_framework.permissions import BasePermission


class IsEmailVerified(BasePermission):

    message = (
        "Please verify your email address "
        "before accessing this feature."
    )

    def has_permission(self, request, view):
        user = request.user

        return bool(
            user
            and user.is_authenticated
            and user.is_active
            and user.is_email_verified
        )