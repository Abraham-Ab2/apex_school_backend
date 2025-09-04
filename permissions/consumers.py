from channels.generic.websocket import AsyncJsonWebsocketConsumer
from django.contrib.auth.models import AnonymousUser


class PermissionsConsumer(AsyncJsonWebsocketConsumer):
    """Consumer that adds each connection to a user-specific group name so
    backend code can broadcast permission invalidation events to all active
    sessions for that user (and optionally group members)."""

    async def connect(self):
        self.user = self.scope.get('user') or AnonymousUser()
        self.user_id = self.scope['url_route']['kwargs'].get('user_id')
        if not self.user_id:
            await self.close()
            return
        if not self.user.is_authenticated or str(self.user.id) != str(self.user_id):
            await self.close()
            return
        self.group_name = f'user_permissions_{self.user_id}'
        self.global_group = 'permissions_global'
        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.channel_layer.group_add(self.global_group, self.channel_name)
        await self.accept()
        await self.send_json({'type': 'connection.accepted', 'user_id': self.user_id})

    async def disconnect(self, code):  # pragma: no cover - simple cleanup
        if hasattr(self, 'group_name'):
            await self.channel_layer.group_discard(self.group_name, self.channel_name)
        if hasattr(self, 'global_group'):
            await self.channel_layer.group_discard(self.global_group, self.channel_name)

    async def receive_json(self, content, **kwargs):  # pragma: no cover - echo/heartbeat
        action = content.get('action')
        if action == 'ping':
            await self.send_json({'type': 'pong'})

    # Event handler for permission invalidation
    async def permissions_invalidate(self, event):
        # Just relay payload; frontend will decide to refetch
        await self.send_json({
            'type': 'permissions.invalidate',
            'reason': event.get('reason'),
            'source': event.get('source'),
            'group_id': event.get('group_id'),
            'timestamp': event.get('timestamp'),
        })


async def broadcast_permissions_invalidation(user_ids, source=None, group_id=None, reason='updated'):
    from channels.layers import get_channel_layer
    import datetime
    channel_layer = get_channel_layer()
    timestamp = datetime.datetime.utcnow().isoformat() + 'Z'
    for uid in set(int(u) for u in user_ids if u):
        await channel_layer.group_send(
            f'user_permissions_{uid}',
            {
                'type': 'permissions_invalidate',
                'reason': reason,
                'source': source,
                'group_id': group_id,
                'timestamp': timestamp,
            }
        )


async def broadcast_global_permissions_invalidation(source=None, reason='template-permissions-updated'):
    """Broadcast to all connected users that template/category level data changed."""
    from channels.layers import get_channel_layer
    import datetime
    channel_layer = get_channel_layer()
    timestamp = datetime.datetime.utcnow().isoformat() + 'Z'
    await channel_layer.group_send(
        'permissions_global',
        {
            'type': 'permissions_invalidate',
            'reason': reason,
            'source': source or 'global',
            'group_id': None,
            'timestamp': timestamp,
        }
    )
