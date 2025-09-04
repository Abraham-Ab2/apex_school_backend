"""WebSocket token authentication middleware.

Allows DRF authtoken-based authentication for Channels connections by
supplying ?token=<key> in the websocket URL query string.

Usage (frontend):
  const ws = new WebSocket(`${BASE_WS_URL}/ws/permissions/${userId}/?token=${token}`)
Falls back to session-based auth if no token provided.
"""
from urllib.parse import parse_qs
from django.contrib.auth.models import AnonymousUser
from rest_framework.authtoken.models import Token


class TokenAuthMiddleware:
    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):  # type: ignore[override]
        # Start with existing user (may be Anonymous from previous middleware)
        user = scope.get('user', AnonymousUser())
        if getattr(user, 'is_authenticated', False):
            return await self.inner(scope, receive, send)

        # Parse token from query string
        query_string = scope.get('query_string', b'').decode('utf-8')
        params = parse_qs(query_string)
        token_values = params.get('token')
        if token_values:
            token_key = token_values[0]
            if token_key:
                try:
                    token_obj = Token.objects.select_related('user').get(key=token_key)
                    scope['user'] = token_obj.user
                except Token.DoesNotExist:
                    # Leave as anonymous; consumer will close if required.
                    pass
        return await self.inner(scope, receive, send)


def TokenAuthMiddlewareStack(inner):  # helper factory
    from channels.auth import AuthMiddlewareStack
    return TokenAuthMiddleware(AuthMiddlewareStack(inner))
