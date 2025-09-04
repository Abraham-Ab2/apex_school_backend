from rest_framework.permissions import BasePermission


class MustChangePasswordPermission(BasePermission):
    """
    Deny access to all authenticated endpoints if the user's profile has
    must_change_password=True, except for specific whitelisted endpoints
    that allow the user to change their password or fetch minimal user info.
    """

    # Paths that remain accessible when must_change_password is set
    WHITELIST_PATH_PREFIXES = (
        '/api/accounts/auth/change-password/',
        '/api/accounts/auth/logout/',
        '/api/accounts/auth/user/',
    )

    def has_permission(self, request, view):
        user = request.user
        # Unauthenticated users are unaffected
        if not user or not user.is_authenticated:
            return True

        # Whitelisted paths still allowed
        path = request.path
        if any(path.startswith(pfx) for pfx in self.WHITELIST_PATH_PREFIXES):
            return True

        # If user has a profile requiring password change, block
        try:
            profile = user.profile
            if getattr(profile, 'must_change_password', False):
                return False
        except Exception:
            pass
        return True
