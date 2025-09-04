from django.http import HttpResponse, StreamingHttpResponse, JsonResponse
from django.contrib.auth.decorators import login_required
from django.utils import timezone
from django.views.decorators.http import condition
from django.core.cache import cache
import json
import time


def service_worker(request):
    """Serve a root-scoped service worker that loads the built PWA SW.

    This ensures the app at '/' is controlled by a service worker even though
    the built assets live under '/static/frontend/'.
    """
    js = (
        "self.addEventListener('install',()=>self.skipWaiting());\n"
        "self.addEventListener('activate',()=>self.clients.claim());\n"
        "importScripts('/static/frontend/sw.js');\n"
    )
    resp = HttpResponse(js, content_type='application/javascript')
    # Allow the SW to control the root scope
    resp['Service-Worker-Allowed'] = '/'
    # Avoid caching to ensure updates propagate
    resp['Cache-Control'] = 'no-cache, no-store, must-revalidate'
    resp['Pragma'] = 'no-cache'
    resp['Expires'] = '0'
    return resp


# ====== Simple SSE (Server-Sent Events) implementation ======

SSE_HEARTBEAT_SECONDS = 25
SSE_POLL_INTERVAL = 2


def _sse_format(event: str | None, data: dict | str):  # helper
    if isinstance(data, (dict, list)):
        payload = json.dumps(data, separators=(",", ":"))
    else:
        payload = str(data)
    parts = []
    if event:
        parts.append(f"event: {event}")
    for line in payload.splitlines() or [""]:
        parts.append(f"data: {line}")
    return "\n".join(parts) + "\n\n"


def _permission_version_key(user_id: int):
    return f"perm_stream_version:{user_id}"


def bump_permission_stream_version(user_ids):
    """Utility to increment version counters for given users (call on permission-impacting changes)."""
    for uid in set(int(u) for u in user_ids if u):
        key = _permission_version_key(uid)
        try:
            # add returns True if created; else increment
            created = cache.add(key, 1, timeout=24 * 3600)
            if not created:
                try:
                    cache.incr(key)
                except Exception:
                    cache.set(key, int(cache.get(key, 0)) + 1, timeout=24 * 3600)
        except Exception:
            pass


@login_required
def permissions_event_stream(request, user_id: int):
    # Authorize user matches path
    if int(user_id) != request.user.id:
        return JsonResponse({"detail": "Forbidden"}, status=403)

    # Initial version snapshot
    base_version = cache.get(_permission_version_key(user_id), 0)

    def stream():
        last_sent_version = base_version
        last_heartbeat = time.time()
        # Initial hello
        yield _sse_format("hello", {
            "user_id": user_id,
            "version": last_sent_version,
            "server_time": timezone.now().isoformat(),
        })
        while True:
            try:
                current_version = cache.get(_permission_version_key(user_id), 0)
                if current_version != last_sent_version:
                    last_sent_version = current_version
                    yield _sse_format("permissions.invalidate", {
                        "version": current_version,
                        "ts": timezone.now().isoformat(),
                    })
                now = time.time()
                if now - last_heartbeat >= SSE_HEARTBEAT_SECONDS:
                    last_heartbeat = now
                    yield ":heartbeat\n\n"  # Comment line keeps connection alive
                time.sleep(SSE_POLL_INTERVAL)
            except GeneratorExit:
                break
            except Exception as e:  # Resilient loop; send error then continue
                yield _sse_format("error", {"message": str(e)})
                time.sleep(SSE_POLL_INTERVAL)

    resp = StreamingHttpResponse(stream(), content_type='text/event-stream')
    resp['Cache-Control'] = 'no-cache'
    resp['X-Accel-Buffering'] = 'no'  # Nginx proxy hint
    return resp

