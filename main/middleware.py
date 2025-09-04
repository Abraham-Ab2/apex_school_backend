from django.utils import timezone


class ServerTimestampMiddleware:
    """Attach a server timestamp header to every HTTP response.

    Adds X-Server-Timestamp with an ISO 8601 timestamp for easier client-side traceability.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        try:
            response["X-Server-Timestamp"] = timezone.now().isoformat()
        except Exception:
            # Don't block response on header errors
            pass
        return response
