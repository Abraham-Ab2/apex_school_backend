from django.http import JsonResponse


class MustChangePasswordMiddleware:
    """
    Enforce a global check that prevents authenticated users with
    profile.must_change_password=True from accessing API endpoints
    other than a small whitelist required to change the password or logout.
    """

    WHITELIST_PATH_PREFIXES = (
        '/api/accounts/auth/change-password/',
        '/api/accounts/auth/logout/',
        '/api/accounts/auth/user/',
    )

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Only enforce for API requests
        path = request.path
        if path.startswith('/api/'):
            user = getattr(request, 'user', None)
            if user and user.is_authenticated:
                # Skip whitelisted endpoints
                if not any(path.startswith(pfx) for pfx in self.WHITELIST_PATH_PREFIXES):
                    try:
                        profile = user.profile
                        if getattr(profile, 'must_change_password', False):
                            return JsonResponse({
                                'detail': 'password_change_required',
                                'message': 'You must change your password before continuing.'
                            }, status=403)
                    except Exception:
                        # If no profile, allow
                        pass
        return self.get_response(request)
