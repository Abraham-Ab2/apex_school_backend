from rest_framework import generics, status, filters
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated, AllowAny
from .permissions import MustChangePasswordPermission
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.authtoken.views import ObtainAuthToken
from rest_framework.authtoken.models import Token
from django.contrib.auth.models import User
from django.contrib.auth.views import LoginView
from django.contrib.auth.tokens import default_token_generator
from django.utils.http import urlsafe_base64_decode
from django.utils.encoding import force_str
from django.shortcuts import get_object_or_404
from django.db import models
from django.db import transaction
from django.core.cache import cache
from django.views.decorators.csrf import csrf_exempt
from django.utils.decorators import method_decorator
from django_filters.rest_framework import DjangoFilterBackend
from .models import Roles, Profile
from .serializers import (
    RolesSerializer,
    RoleListSerializer,
    RoleDetailSerializer,
    RoleCreateSerializer,
    RoleUpdateSerializer,
    RoleChoiceSerializer,
    RoleBulkCreateSerializer,
    ProfileSerializer,
    ProfileCreateSerializer,
    ProfileListSerializer,
    UserBasicSerializer,
    PasswordResetRequestSerializer,
    PasswordResetConfirmSerializer,
    ChangePasswordSerializer,
    AuditEntrySerializer,
    # Group serializers
    GroupListSerializer,
    GroupDetailSerializer,
    GroupCreateSerializer,
    GroupUpdateSerializer,
    GroupBulkCreateSerializer,
)
from rest_framework.pagination import PageNumberPagination
from rest_framework.views import APIView
import logging
from .utils import get_request_meta
from django.core.mail import send_mail
from django.conf import settings
import secrets
import string
from django.contrib.auth.models import Group
from .utils import pluralize_role_name, singularize_group_name

audit_logger = logging.getLogger('security.audit')

@api_view(['POST'])
@permission_classes([IsAuthenticated])
def ingest_audit_log(request):
    """Ingest a client-side audit entry and record to security audit log.

    Body shape (example):
      {
        "id": "audit_...",
        "timestamp": "2025-08-15T13:45:00.000Z",
        "actionType": "sales/createSale/fulfilled",
        "username": "agent1",
        "userId": 12,
        "severity": "low|medium|high",
        "category": "sales|authentication|...",
        "description": "...",
        "changes": {...},
        "actionPayload": {...},
        "userAgent": "..."
      }
    """
    try:
        ser = AuditEntrySerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        data = ser.validated_data

        # Basic fields
        user_id = getattr(request.user, 'id', None)
        username = getattr(request.user, 'username', None) or data.get('username')
        severity = (data.get('severity') or 'low').upper()
        category = data.get('category') or 'system'
        action_type = data.get('actionType') or data.get('action_type') or 'UNKNOWN'
        description = data.get('description') or ''
        ua = data.get('userAgent') or request.META.get('HTTP_USER_AGENT', '')
        ip, _ua = get_request_meta(request)

        # Sanitize payload to avoid logging secrets (defensive)
        def sanitize(obj):
            if isinstance(obj, dict):
                out = {}
                for k, v in obj.items():
                    kl = (k or '').lower()
                    if any(s in kl for s in ['password', 'token', 'secret', 'authorization']):
                        continue
                    out[k] = sanitize(v)
                return out
            if isinstance(obj, list):
                return [sanitize(x) for x in obj]
            return obj

        payload = sanitize(data.get('actionPayload'))
        changes = sanitize(data.get('changes'))

        # Compose a single-line log with key=value pairs for consistency with parser
        # Format: CLIENT_AUDIT user=<id> username=<username> category=<category> severity=<severity> action=<type> desc="..." ip=... ua="..."
        audit_logger.info(
            'CLIENT_AUDIT user=%s username=%s category=%s severity=%s action=%s desc="%s" ip=%s ua="%s"',
            user_id, username, category, severity, action_type, description, ip, ua
        )

        # Optionally persist payload summary at debug level to avoid bloating the main INFO log
        if payload or changes:
            audit_logger.debug('CLIENT_AUDIT_DETAILS user=%s action=%s payload=%s changes=%s', user_id, action_type, payload, changes)

        # Include server timestamp for traceability (also added as header by middleware)
        from django.utils import timezone
        return Response({'status': 'ok', 'server_timestamp': timezone.now().isoformat()})
    except Exception as e:
        return Response({'error': str(e)}, status=status.HTTP_400_BAD_REQUEST)
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def must_change_password_status(request):
    """Return whether the current user must change password."""
    try:
        profile = request.user.profile
        return Response({'must_change_password': bool(getattr(profile, 'must_change_password', False))})
    except Profile.DoesNotExist:
        return Response({'must_change_password': False})


class StandardResultsSetPagination(PageNumberPagination):
    """Custom pagination allowing client-defined page size within limits."""
    page_size = 20
    page_size_query_param = 'page_size'
    max_page_size = 200


# Authentication Views
class CustomLoginView(LoginView):
    """Custom login view for template-based authentication."""
    template_name = 'accounts/login.html'
    redirect_authenticated_user = True


class CustomAuthToken(ObtainAuthToken):
    """Custom token authentication view with additional user info.

    Also emits a LOGIN_SUCCESS audit event (with username) or LOGIN_FAILURE on error.
    Overrides global default permissions so that unauthenticated users can obtain tokens.
    Adds a broad safety try/except to avoid uncaught exceptions returning HTML 500 pages.
    """

    # Allow anyone to access the login endpoint; authentication not required here
    permission_classes = [AllowAny]

    def post(self, request, *args, **kwargs):  # noqa: C901 (complexity acceptable for auth flow)
        serializer = self.serializer_class(data=request.data, context={'request': request})
        from .utils import get_request_meta
        username = request.data.get('username')
        hip, ua = get_request_meta(request)

        try:
            # Validate credentials (may raise)
            serializer.is_valid(raise_exception=True)
        except Exception as e:
            # Log failure first
            audit_logger.info(
                'LOGIN_FAILURE username=%s ip=%s ua="%s" error=%s',
                username,
                hip,
                ua,
                getattr(e, 'detail', str(e))
            )
            # Handle rate-limited suspension logic (non-fatal)
            MAX_FAILED = 5
            try:
                if username:
                    user_obj = User.objects.filter(username=username).first()
                    if user_obj:
                        try:
                            profile = user_obj.profile
                        except Profile.DoesNotExist:
                            profile = None
                        if profile and profile.status != 'suspended':
                            cache_key = f"login_failures:{user_obj.id}"
                            try:
                                added = cache.add(cache_key, 1, timeout=24 * 60 * 60)
                                failures = 1 if added else cache.incr(cache_key)
                            except Exception:
                                current = cache.get(cache_key, 0) + 1
                                failures = current
                                cache.set(cache_key, current, timeout=24 * 60 * 60)
                            if failures >= MAX_FAILED:
                                profile.status = 'suspended'
                                profile.updated_by = None
                                profile.save(update_fields=['status', 'updated_by', 'updated_at'])
                                try:
                                    cache.delete(cache_key)
                                except Exception:
                                    pass
                                try:
                                    audit_logger.info(
                                        'AUTO_SUSPEND user=%s username=%s full_name="%s" reason=login_failures attempts=%s ip=%s ua="%s"',
                                        user_obj.id,
                                        user_obj.username,
                                        f"{user_obj.first_name} {user_obj.last_name}".strip() or user_obj.username,
                                        failures,
                                        hip,
                                        ua
                                    )
                                except Exception:
                                    pass
            except Exception:
                pass  # Never let auxiliary logic break auth
            # Return structured error (401 unauthorized)
            return Response({'error': 'Invalid credentials', 'detail': getattr(e, 'detail', str(e))}, status=status.HTTP_401_UNAUTHORIZED)

        # Past validation: user authenticated
        try:
            user = serializer.validated_data['user']

            # Suspend check
            try:
                profile = user.profile
                if profile.status == 'suspended':
                    return Response({
                        'error': 'Account suspended',
                        'message': 'Your account has been suspended. Please contact the administrator for assistance.',
                        'status': 'suspended'
                    }, status=status.HTTP_403_FORBIDDEN)
            except Profile.DoesNotExist:
                profile = None  # No profile is acceptable

            # Reset failure counter
            try:
                cache.delete(f"login_failures:{user.id}")
            except Exception:
                pass

            token, _created = Token.objects.get_or_create(user=user)

            # Serialize profile (if exists)
            profile_data = None
            if profile:
                try:
                    profile_serializer = ProfileSerializer(profile, context={'request': request})
                    profile_data = profile_serializer.data
                except Exception:
                    profile_data = None

            full_name = f"{user.first_name} {user.last_name}".strip() or user.username
            audit_logger.info(
                'LOGIN_SUCCESS user=%s username=%s full_name="%s" ip=%s ua="%s"',
                user.pk,
                user.username,
                full_name,
                hip,
                ua
            )
            return Response({
                'token': token.key,
                'user_id': user.pk,
                'username': user.username,
                'email': user.email,
                'first_name': user.first_name,
                'last_name': user.last_name,
                'is_superuser': user.is_superuser,
                'is_staff': user.is_staff,
                'profile': profile_data
            })
        except Exception as e:  # Final safety net to avoid raw 500 HTML
            audit_logger.info(
                'LOGIN_FAILURE username=%s ip=%s ua="%s" error=unexpected_%s',
                username,
                hip,
                ua,
                str(e)
            )
            return Response({'error': 'Login failed', 'detail': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


@api_view(['POST'])
@permission_classes([IsAuthenticated, MustChangePasswordPermission])
def logout_view(request):
    """Logout user by deleting their token and emitting LOGOUT audit event."""
    from .utils import get_request_meta
    hip, ua = get_request_meta(request)
    try:
        # Capture token existence before deletion for clarity (single token per user pattern)
        token_present = hasattr(request.user, 'auth_token')
        if token_present:
            request.user.auth_token.delete()
        audit_logger.info('LOGOUT user=%s username=%s full_name="%s" ip=%s ua="%s" token_deleted=%s', request.user.id, request.user.username, f"{request.user.first_name} {request.user.last_name}".strip() or request.user.username, hip, ua, token_present)
        return Response({'message': 'Successfully logged out'}, status=status.HTTP_200_OK)
    except Token.DoesNotExist:
        audit_logger.info('LOGOUT user=%s username=%s full_name="%s" ip=%s ua="%s" token_deleted=%s', request.user.id, request.user.username, f"{request.user.first_name} {request.user.last_name}".strip() or request.user.username, hip, ua, False)
        return Response({'message': 'User was not logged in'}, status=status.HTTP_200_OK)


@api_view(['GET'])
@permission_classes([IsAuthenticated, MustChangePasswordPermission])
def user_info(request):
    """Get current user information."""
    user_serializer = UserBasicSerializer(request.user)
    
    # Get profile if exists
    profile_data = None
    try:
        profile = request.user.profile
        profile_serializer = ProfileSerializer(profile, context={'request': request})
        profile_data = profile_serializer.data
    except Profile.DoesNotExist:
        profile_data = None
    
    return Response({
        'user': user_serializer.data,
        'profile': profile_data
    })


# Roles Views
from common.pagination import BaseStandardPagination

class RoleListCreateView(generics.ListCreateAPIView):
    """List all roles (lightweight) or create a new role."""
    queryset = Roles.objects.select_related('created_by').all().order_by('role')
    permission_classes = [IsAuthenticated, MustChangePasswordPermission]
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ['role', 'role_abbr']
    ordering_fields = ['role', 'created_at', 'updated_at']
    ordering = ['role']
    pagination_class = BaseStandardPagination

    def get_serializer_class(self):  # pragma: no cover - simple branch
        if self.request.method == 'POST':
            return RoleCreateSerializer
        return RoleListSerializer

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        try:
            hip, ua = get_request_meta(request)
            audit_logger.info(
                'ROLE_VIEW action=list user=%s username=%s count=%s ip=%s ua="%s"',
                request.user.id,
                request.user.username,
                len(response.data) if isinstance(response.data, list) else response.data.get('count', 'unknown'),
                hip,
                ua
            )
        except Exception:
            pass
        return response

    def create(self, request, *args, **kwargs):
        response = super().create(request, *args, **kwargs)
        try:
            hip, ua = get_request_meta(request)
            audit_logger.info(
                'ROLE_CREATE user=%s username=%s role_id=%s role="%s" ip=%s ua="%s"',
                request.user.id,
                request.user.username,
                response.data.get('id'),
                response.data.get('role'),
                hip,
                ua
            )
        except Exception:
            pass
        return response


class RoleDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update or delete a role."""
    queryset = Roles.objects.all()
    permission_classes = [IsAuthenticated, MustChangePasswordPermission]

    def get_serializer_class(self):  # pragma: no cover
        if self.request.method in ['PUT', 'PATCH']:
            return RoleUpdateSerializer
        return RoleDetailSerializer

    def retrieve(self, request, *args, **kwargs):
        response = super().retrieve(request, *args, **kwargs)
        try:
            hip, ua = get_request_meta(request)
            audit_logger.info(
                'ROLE_VIEW action=detail user=%s username=%s role_id=%s ip=%s ua="%s"',
                request.user.id,
                request.user.username,
                response.data.get('id'),
                hip,
                ua
            )
        except Exception:
            pass
        return response

    def update(self, request, *args, **kwargs):
        response = super().update(request, *args, **kwargs)
        try:
            hip, ua = get_request_meta(request)
            audit_logger.info(
                'ROLE_UPDATE user=%s username=%s role_id=%s ip=%s ua="%s"',
                request.user.id,
                request.user.username,
                response.data.get('id'),
                hip,
                ua
            )
            # Notify permission stream consumers for all users holding this role
            try:
                from main.views import bump_permission_stream_version
                role_id = response.data.get('id')
                if role_id:
                    affected_profiles = Profile.objects.filter(role_id=role_id).values_list('user_id', flat=True)
                    bump_permission_stream_version(affected_profiles)
            except Exception:
                pass
        except Exception:
            pass
        return response

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        role_id = instance.id
        role_name = instance.role
        profiles_attached = instance.profiles.count()
        # Safety: prevent accidental deletion if profiles exist unless force param
        force = request.query_params.get('force') == 'true'
        if profiles_attached and not force:
            return Response({'error': 'Role has associated profiles', 'profiles_count': profiles_attached}, status=status.HTTP_409_CONFLICT)
        self.perform_destroy(instance)
        try:
            hip, ua = get_request_meta(request)
            audit_logger.info(
                'ROLE_DELETE user=%s username=%s role_id=%s role="%s" profiles_attached=%s force=%s ip=%s ua="%s"',
                request.user.id,
                request.user.username,
                role_id,
                role_name,
                profiles_attached,
                force,
                hip,
                ua
            )
            try:
                from main.views import bump_permission_stream_version
                # Users formerly on this role need updated permissions context (role gone)
                affected_profiles = Profile.objects.filter(role_id=role_id).values_list('user_id', flat=True)
                bump_permission_stream_version(affected_profiles)
            except Exception:
                pass
        except Exception:
            pass
        return Response(status=status.HTTP_204_NO_CONTENT)


class RoleBulkCreateView(APIView):
    """Bulk create roles.

    Payload: [ {"role": "Manager", "role_abbr": "M.G.R."}, ... ]
    """
    permission_classes = [IsAuthenticated, MustChangePasswordPermission]

    def post(self, request):
        serializer = RoleBulkCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        created = serializer.save()
        data = RoleListSerializer(created, many=True).data
        try:
            hip, ua = get_request_meta(request)
            audit_logger.info(
                'ROLE_BULK_CREATE user=%s username=%s count=%s ip=%s ua="%s"',
                request.user.id,
                request.user.username,
                len(created),
                hip,
                ua
            )
        except Exception:
            pass
        return Response(data, status=status.HTTP_201_CREATED)


# -----------------------------
# Group Views
# -----------------------------
class GroupListCreateView(generics.ListCreateAPIView):
    """List groups or create a new group with optional members & permissions."""
    queryset = Group.objects.all().order_by('name')
    permission_classes = [IsAuthenticated, MustChangePasswordPermission]
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ['name']
    ordering_fields = ['name']
    ordering = ['name']
    pagination_class = BaseStandardPagination

    def get_serializer_class(self):  # pragma: no cover - simple branch
        if self.request.method == 'POST':
            return GroupCreateSerializer
        return GroupListSerializer

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        try:
            hip, ua = get_request_meta(request)
            audit_logger.info(
                'GROUP_VIEW action=list user=%s username=%s count=%s ip=%s ua="%s"',
                request.user.id,
                request.user.username,
                len(response.data) if isinstance(response.data, list) else response.data.get('count', 'unknown'),
                hip,
                ua
            )
        except Exception:
            pass
        return response

    def create(self, request, *args, **kwargs):
        response = super().create(request, *args, **kwargs)
        try:
            hip, ua = get_request_meta(request)
            audit_logger.info(
                'GROUP_CREATE user=%s username=%s group_id=%s name="%s" ip=%s ua="%s"',
                request.user.id,
                request.user.username,
                response.data.get('id'),
                response.data.get('name'),
                hip,
                ua
            )
            # Group changes can affect permission resolution logic (if any mapping). Broadcast global.
            try:
                from main.views import bump_permission_stream_version
                from django.contrib.auth.models import User as _User
                bump_permission_stream_version(_User.objects.values_list('id', flat=True))
            except Exception:
                pass
        except Exception:
            pass
        return response


class GroupDetailView(generics.RetrieveUpdateDestroyAPIView):
    """Retrieve, update, or delete a group."""
    queryset = Group.objects.all()
    permission_classes = [IsAuthenticated, MustChangePasswordPermission]

    def get_serializer_class(self):  # pragma: no cover - simple branch
        if self.request.method in ['PUT', 'PATCH']:
            return GroupUpdateSerializer
        return GroupDetailSerializer

    def retrieve(self, request, *args, **kwargs):
        response = super().retrieve(request, *args, **kwargs)
        try:
            hip, ua = get_request_meta(request)
            audit_logger.info(
                'GROUP_VIEW action=detail user=%s username=%s group_id=%s ip=%s ua="%s"',
                request.user.id,
                request.user.username,
                response.data.get('id'),
                hip,
                ua
            )
        except Exception:
            pass
        return response

    def update(self, request, *args, **kwargs):
        response = super().update(request, *args, **kwargs)
        try:
            hip, ua = get_request_meta(request)
            audit_logger.info(
                'GROUP_UPDATE user=%s username=%s group_id=%s ip=%s ua="%s"',
                request.user.id,
                request.user.username,
                response.data.get('id'),
                hip,
                ua
            )
            try:
                from main.views import bump_permission_stream_version
                from django.contrib.auth.models import User as _User
                bump_permission_stream_version(_User.objects.values_list('id', flat=True))
            except Exception:
                pass
        except Exception:
            pass
        return response

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        gid = instance.id
        name = instance.name
        members = instance.user_set.count()
        # Safety: require force=true to delete non-empty groups
        force = request.query_params.get('force') == 'true'
        if members and not force:
            return Response({'error': 'Group has members', 'members_count': members}, status=status.HTTP_409_CONFLICT)
        self.perform_destroy(instance)
        try:
            hip, ua = get_request_meta(request)
            audit_logger.info(
                'GROUP_DELETE user=%s username=%s group_id=%s name="%s" members=%s force=%s ip=%s ua="%s"',
                request.user.id,
                request.user.username,
                gid,
                name,
                members,
                force,
                hip,
                ua
            )
            try:
                from main.views import bump_permission_stream_version
                affected_users = instance.user_set.values_list('id', flat=True)
                bump_permission_stream_version(affected_users)
            except Exception:
                pass
        except Exception:
            pass
        return Response(status=status.HTTP_204_NO_CONTENT)


class GroupBulkCreateView(APIView):
    """Bulk create groups. Payload: [ {"name": "Managers"}, ... ]"""
    permission_classes = [IsAuthenticated, MustChangePasswordPermission]

    def post(self, request):
        serializer = GroupBulkCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        created = serializer.save()
        data = GroupListSerializer(created, many=True).data
        try:
            hip, ua = get_request_meta(request)
            audit_logger.info(
                'GROUP_BULK_CREATE user=%s username=%s count=%s ip=%s ua="%s"',
                request.user.id,
                request.user.username,
                len(created),
                hip,
                ua
            )
        except Exception:
            pass
        return Response(data, status=status.HTTP_201_CREATED)


@api_view(['POST'])
@permission_classes([IsAuthenticated, MustChangePasswordPermission])
def bulk_delete_groups(request):
    """Bulk delete groups.

    Payload: {"ids": [1,2], "force": false}
    If a group has members and force is false, it is skipped.
    """
    ids = request.data.get('ids')
    force = bool(request.data.get('force', False))
    if not isinstance(ids, list) or not ids:
        return Response({'error': 'Provide a non-empty list of ids'}, status=status.HTTP_400_BAD_REQUEST)
    results = []
    for gid in ids:
        try:
            group = Group.objects.get(pk=gid)
            members = group.user_set.count()
            if members and not force:
                results.append({'id': gid, 'status': 'skipped', 'members_count': members})
                continue
            name = group.name
            members_before = members
            group.delete()
            results.append({'id': gid, 'status': 'deleted', 'name': name, 'members_count': members_before})
        except Group.DoesNotExist:
            results.append({'id': gid, 'status': 'error', 'error': 'not_found'})
        except Exception as e:
            results.append({'id': gid, 'status': 'error', 'error': str(e)[:200]})
    success = sum(1 for r in results if r['status'] == 'deleted')
    skipped = sum(1 for r in results if r['status'] == 'skipped')
    failed = len(results) - success - skipped
    try:
        hip, ua = get_request_meta(request)
        audit_logger.info(
            'GROUP_BULK_DELETE user=%s username=%s success=%s skipped=%s failed=%s force=%s ip=%s ua="%s"',
            request.user.id,
            request.user.username,
            success,
            skipped,
            failed,
            force,
            hip,
            ua
        )
        try:
            from main.views import bump_permission_stream_version
            # Collect deleted group user ids (already removed; just trigger global refresh)
            from django.contrib.auth.models import User as _User
            bump_permission_stream_version(_User.objects.values_list('id', flat=True))
        except Exception:
            pass
    except Exception:
        pass
    return Response({'summary': {'deleted': success, 'skipped': skipped, 'failed': failed}, 'results': results})


@api_view(['GET'])
@permission_classes([IsAuthenticated, MustChangePasswordPermission])
def role_choices(request):
    """Return roles formatted for dropdown choices."""
    roles = Roles.objects.all().order_by('role')
    serializer = RoleChoiceSerializer(roles, many=True)
    return Response(serializer.data)


@api_view(['POST'])
@permission_classes([IsAuthenticated, MustChangePasswordPermission])
def bulk_delete_roles(request):
    """Bulk delete roles.

    Payload: {"ids": [1,2], "force": false}
    If a role has profiles and force is false, it is skipped.
    """
    ids = request.data.get('ids')
    force = bool(request.data.get('force', False))
    if not isinstance(ids, list) or not ids:
        return Response({'error': 'Provide a non-empty list of ids'}, status=status.HTTP_400_BAD_REQUEST)
    results = []
    for rid in ids:
        try:
            role = Roles.objects.get(pk=rid)
            attached = role.profiles.count()
            if attached and not force:
                results.append({'id': rid, 'status': 'skipped', 'profiles_count': attached})
                continue
            name = role.role
            attached_before = attached
            role.delete()
            results.append({'id': rid, 'status': 'deleted', 'role': name, 'profiles_count': attached_before})
        except Roles.DoesNotExist:
            results.append({'id': rid, 'status': 'error', 'error': 'not_found'})
        except Exception as e:
            results.append({'id': rid, 'status': 'error', 'error': str(e)[:200]})
    success = sum(1 for r in results if r['status'] == 'deleted')
    skipped = sum(1 for r in results if r['status'] == 'skipped')
    failed = len(results) - success - skipped
    try:
        hip, ua = get_request_meta(request)
        audit_logger.info(
            'ROLE_BULK_DELETE user=%s username=%s success=%s skipped=%s failed=%s force=%s ip=%s ua="%s"',
            request.user.id,
            request.user.username,
            success,
            skipped,
            failed,
            force,
            hip,
            ua
        )
        try:
            from main.views import bump_permission_stream_version
            from django.contrib.auth.models import User as _User
            bump_permission_stream_version(_User.objects.values_list('id', flat=True))
        except Exception:
            pass
    except Exception:
        pass
    return Response({'summary': {'deleted': success, 'skipped': skipped, 'failed': failed}, 'results': results})


# ---------------------------------------------
# Precomputed delete impact endpoints (roles/groups)
# ---------------------------------------------
@api_view(['GET'])
@permission_classes([IsAuthenticated, MustChangePasswordPermission])
def role_delete_impact(request, pk: int):
    """Return impact information if a Role were to be deleted.

    Output shape:
    {
      "role": {"id": .., "role": "Manager", "profiles_count": 3},
      "corresponding_group": {"id": 10, "name": "Managers", "members_count": 0, "will_delete": true}|null,
      "notes": [...]
    }

    Note: Backend currently does NOT automatically delete the corresponding Group when deleting a Role;
    frontend may choose to cascade delete if members_count == 0. This endpoint simply reports candidacy.
    """
    try:
        role = Roles.objects.get(pk=pk)
    except Roles.DoesNotExist:
        return Response({'error': 'Role not found'}, status=status.HTTP_404_NOT_FOUND)
    profiles_count = role.profiles.count()
    group_name = pluralize_role_name(role.role)
    group = Group.objects.filter(name__iexact=group_name).first()
    corresponding_group = None
    notes = []
    if group:
        members = group.user_set.count()
        corresponding_group = {
            'id': group.id,
            'name': group.name,
            'members_count': members,
            'will_delete': members == 0  # Candidate for safe deletion (no members)
        }
        if members == 0:
            notes.append('Group has no members and could be safely deleted alongside role.')
        else:
            notes.append('Group has members and would normally be retained.')
    else:
        notes.append('No corresponding plural group found.')
    return Response({
        'role': {'id': role.id, 'role': role.role, 'profiles_count': profiles_count},
        'corresponding_group': corresponding_group,
        'notes': notes
    })


@api_view(['POST'])
@permission_classes([IsAuthenticated, MustChangePasswordPermission])
def bulk_role_delete_impact(request):
    """Bulk variant of role_delete_impact.

    Payload: {"ids": [1,2,...]}
    Returns list per role plus aggregate summary counts.
    """
    ids = request.data.get('ids')
    if not isinstance(ids, list) or not ids:
        return Response({'error': 'Provide a non-empty list of ids'}, status=status.HTTP_400_BAD_REQUEST)
    results = []
    candidate_group_deletions = 0
    retained_groups = 0
    for rid in ids:
        try:
            role = Roles.objects.get(pk=rid)
        except Roles.DoesNotExist:
            results.append({'id': rid, 'status': 'not_found'})
            continue
        group_name = pluralize_role_name(role.role)
        group = Group.objects.filter(name__iexact=group_name).first()
        entry = {
            'id': role.id,
            'role': role.role,
            'profiles_count': role.profiles.count(),
            'group': None
        }
        if group:
            members = group.user_set.count()
            will_delete = members == 0
            if will_delete:
                candidate_group_deletions += 1
            else:
                retained_groups += 1
            entry['group'] = {
                'id': group.id,
                'name': group.name,
                'members_count': members,
                'will_delete': will_delete
            }
        results.append(entry)
    summary = {
        'total': len(ids),
        'roles_found': sum(1 for r in results if r.get('status') != 'not_found'),
        'candidate_group_deletions': candidate_group_deletions,
        'retained_groups': retained_groups
    }
    return Response({'summary': summary, 'results': results})


@api_view(['GET'])
@permission_classes([IsAuthenticated, MustChangePasswordPermission])
def group_delete_impact(request, pk: int):
    """Return impact information if a Group were to be deleted.

    Backend WILL attempt to delete the corresponding Role in a pre_delete signal
    ONLY if that role has zero associated profiles. This endpoint reports that.
    Output shape:
    {
      "group": {"id": .., "name": "Managers", "members_count": 0},
      "corresponding_role": {"id": 5, "role": "Manager", "profiles_count": 2, "will_delete": false}|null,
      "notes": [...]
    }
    """
    try:
        group = Group.objects.get(pk=pk)
    except Group.DoesNotExist:
        return Response({'error': 'Group not found'}, status=status.HTTP_404_NOT_FOUND)
    members = group.user_set.count()
    candidate = singularize_group_name(group.name)
    role = Roles.objects.filter(role__iexact=candidate).first()
    corresponding_role = None
    notes = []
    if role:
        profiles_count = role.profiles.count()
        will_delete = profiles_count == 0  # Signal will delete only if zero profiles
        corresponding_role = {
            'id': role.id,
            'role': role.role,
            'profiles_count': profiles_count,
            'will_delete': will_delete
        }
        if will_delete:
            notes.append('Role has no profiles and will be deleted by backend signal.')
        else:
            notes.append('Role has profiles and will be retained.')
    else:
        notes.append('No corresponding singular role found.')
    return Response({
        'group': {'id': group.id, 'name': group.name, 'members_count': members},
        'corresponding_role': corresponding_role,
        'notes': notes
    })


@api_view(['POST'])
@permission_classes([IsAuthenticated, MustChangePasswordPermission])
def bulk_group_delete_impact(request):
    """Bulk variant of group_delete_impact.

    Payload: {"ids": [1,2,...]}
    Returns list per group plus aggregate summary counts.
    """
    ids = request.data.get('ids')
    if not isinstance(ids, list) or not ids:
        return Response({'error': 'Provide a non-empty list of ids'}, status=status.HTTP_400_BAD_REQUEST)
    results = []
    candidate_role_deletions = 0
    retained_roles = 0
    for gid in ids:
        try:
            group = Group.objects.get(pk=gid)
        except Group.DoesNotExist:
            results.append({'id': gid, 'status': 'not_found'})
            continue
        members = group.user_set.count()
        candidate = singularize_group_name(group.name)
        role = Roles.objects.filter(role__iexact=candidate).first()
        entry = {
            'id': group.id,
            'name': group.name,
            'members_count': members,
            'role': None
        }
        if role:
            profiles_count = role.profiles.count()
            will_delete = profiles_count == 0
            if will_delete:
                candidate_role_deletions += 1
            else:
                retained_roles += 1
            entry['role'] = {
                'id': role.id,
                'role': role.role,
                'profiles_count': profiles_count,
                'will_delete': will_delete
            }
        results.append(entry)
    summary = {
        'total': len(ids),
        'groups_found': sum(1 for r in results if r.get('status') != 'not_found'),
        'candidate_role_deletions': candidate_role_deletions,
        'retained_roles': retained_roles
    }
    return Response({'summary': summary, 'results': results})


# Profile Views
class ProfileListView(generics.ListAPIView):
    """List all profiles with filtering and search capabilities."""
    queryset = Profile.objects.select_related('user', 'role', 'created_by', 'updated_by').all()
    serializer_class = ProfileListSerializer
    permission_classes = [IsAuthenticated, MustChangePasswordPermission]
    filter_backends = [DjangoFilterBackend, filters.SearchFilter, filters.OrderingFilter]
    filterset_fields = ['status', 'role', 'role__role']
    search_fields = ['user__username', 'user__first_name', 'user__last_name', 'user__email', 'phone1']
    ordering_fields = ['created_at', 'updated_at', 'user__username']
    ordering = ['-created_at']
    pagination_class = StandardResultsSetPagination

    def get_queryset(self):
        qs = super().get_queryset()
        # Exclude superusers for non-superuser requesters
        if not self.request.user.is_superuser:
            qs = qs.exclude(user__is_superuser=True)
        return qs

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        try:
            hip, ua = get_request_meta(request)
            audit_logger.info(
                'USER_VIEW action=list user=%s username=%s full_name="%s" count=%s ip=%s ua="%s"',
                request.user.id,
                request.user.username,
                f"{request.user.first_name} {request.user.last_name}".strip() or request.user.username,
                response.data.get('count') if isinstance(response.data, dict) else 'unknown',
                hip,
                ua
            )
        except Exception:
            pass
        return response


@method_decorator(csrf_exempt, name='dispatch')
class ProfileCreateView(generics.CreateAPIView):
    """Create a new profile with user."""
    queryset = Profile.objects.all()
    serializer_class = ProfileCreateSerializer
    permission_classes = [IsAuthenticated, MustChangePasswordPermission]
    parser_classes = [MultiPartParser, FormParser]
    
    def post(self, request, *args, **kwargs):
        print("=== BACKEND DEBUG ===")
        print(f"Request method: {request.method}")
        print(f"Content-Type: {request.content_type}")
        print(f"Headers: {dict(request.headers)}")
        print(f"Data: {request.data}")
        print(f"Files: {request.FILES}")
        print(f"User: {request.user}")
        print(f"Is authenticated: {request.user.is_authenticated}")
        return super().post(request, *args, **kwargs)

    def perform_create(self, serializer):
        instance = serializer.save(created_by=self.request.user, updated_by=self.request.user)
        # Audit log user creation (profile + underlying user)
        try:
            hip, ua = get_request_meta(self.request)
            user = instance.user
            audit_logger.info(
                'USER_CREATE user=%s username=%s full_name="%s" target_user=%s target_username=%s target_full_name="%s" role=%s ip=%s ua="%s"',
                self.request.user.id,
                self.request.user.username,
                f"{self.request.user.first_name} {self.request.user.last_name}".strip() or self.request.user.username,
                user.id,
                user.username,
                f"{user.first_name} {user.last_name}".strip() or user.username,
                getattr(instance.role, 'role', ''),
                hip,
                ua
            )
        except Exception:
            pass


class ProfileDetailView(generics.RetrieveUpdateAPIView):
    """Retrieve or update a profile."""
    queryset = Profile.objects.select_related('user', 'role', 'created_by', 'updated_by').all()
    serializer_class = ProfileSerializer
    permission_classes = [IsAuthenticated, MustChangePasswordPermission]
    parser_classes = [MultiPartParser, FormParser]

    def retrieve(self, request, *args, **kwargs):
        response = super().retrieve(request, *args, **kwargs)
        try:
            hip, ua = get_request_meta(request)
            # response.data should include user; we attempt extraction
            profile_user_id = None
            profile_username = None
            profile_full_name = None
            try:
                profile_user = self.get_object().user
                profile_user_id = profile_user.id
                profile_username = profile_user.username
                profile_full_name = f"{profile_user.first_name} {profile_user.last_name}".strip() or profile_user.username
            except Exception:
                pass
            audit_logger.info(
                'USER_VIEW action=detail user=%s username=%s full_name="%s" target_user=%s target_username=%s target_full_name="%s" ip=%s ua="%s"',
                request.user.id,
                request.user.username,
                f"{request.user.first_name} {request.user.last_name}".strip() or request.user.username,
                profile_user_id,
                profile_username,
                profile_full_name,
                hip,
                ua
            )
        except Exception:
            pass
        return response

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop('partial', False)
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        self.perform_update(serializer)
        try:
            hip, ua = get_request_meta(request)
            user = instance.user
            audit_logger.info(
                'USER_UPDATE user=%s username=%s full_name="%s" target_user=%s target_username=%s target_full_name="%s" ip=%s ua="%s"',
                request.user.id,
                request.user.username,
                f"{request.user.first_name} {request.user.last_name}".strip() or request.user.username,
                user.id,
                user.username,
                f"{user.first_name} {user.last_name}".strip() or user.username,
                hip,
                ua
            )
        except Exception:
            pass
        return Response(serializer.data)


class ProfileDeleteView(generics.DestroyAPIView):
    """Delete a profile and optionally its associated user."""
    queryset = Profile.objects.all()
    permission_classes = [IsAuthenticated]
    
    def destroy(self, request, *args, **kwargs):
        profile = self.get_object()
        user = profile.user
        
        # Delete profile picture if it exists
        profile.delete_profile_picture()
        
        # Delete the profile
        profile.delete()
        
        # Optionally delete the user if specified
        delete_user = request.data.get('delete_user', False)
        if delete_user:
            user_id = user.id
            username = user.username
            user.delete()
            message = "Profile and associated user deleted successfully."
            try:
                hip, ua = get_request_meta(request)
                audit_logger.info(
                    'USER_DELETE user=%s username=%s full_name="%s" target_user=%s target_username=%s include_account=True ip=%s ua="%s"',
                    request.user.id,
                    request.user.username,
                    f"{request.user.first_name} {request.user.last_name}".strip() or request.user.username,
                    user_id,
                    username,
                    hip,
                    ua
                )
            except Exception:
                pass
        else:
            message = "Profile deleted successfully. User account remains active."
            try:
                hip, ua = get_request_meta(request)
                audit_logger.info(
                    'USER_DELETE user=%s username=%s full_name="%s" target_user=%s target_username=%s include_account=False ip=%s ua="%s"',
                    request.user.id,
                    request.user.username,
                    f"{request.user.first_name} {request.user.last_name}".strip() or request.user.username,
                    user.id if user else None,
                    user.username if user else None,
                    hip,
                    ua
                )
            except Exception:
                pass
        
        return Response(
            {"message": message}, 
            status=status.HTTP_200_OK
        )


@api_view(['POST'])
@permission_classes([IsAuthenticated, MustChangePasswordPermission])
def send_profile_credentials(request, pk: int):
    """
    Send login credentials to the profile's user via email.
    - If 'password' is provided in the request body, sets that as the user's password.
    - Otherwise, generates a strong temporary password and sets it.
    The email contains username, password and a login link with forceChange=true to prompt password change on first login.
    """
    profile = get_object_or_404(Profile, pk=pk)
    user = profile.user

    # Optional: Restrict to staff/superuser
    # if not (request.user.is_staff or request.user.is_superuser):
    #     return Response({"detail": "Insufficient permissions."}, status=status.HTTP_403_FORBIDDEN)

    # Prepare or generate password
    provided_password = request.data.get('password')

    def gen_password():
        upper = 'ABCDEFGHJKLMNPQRSTUVWXYZ'
        lower = 'abcdefghijkmnopqrstuvwxyz'
        digits = '23456789'
        symbols = '!@#$%^&*()-_=+[]{}'
        all_chars = upper + lower + digits + symbols
        pwd = [
            secrets.choice(upper),
            secrets.choice(lower),
            secrets.choice(digits),
            secrets.choice(symbols),
        ]
        pwd += [secrets.choice(all_chars) for _ in range(8)]
        secrets.SystemRandom().shuffle(pwd)
        return ''.join(pwd)

    password = provided_password if (isinstance(provided_password, str) and len(provided_password) >= 8) else gen_password()

    # Set user's password
    user.set_password(password)
    user.save()
    # Enforce must_change_password on first login
    try:
        if not profile.must_change_password:
            profile.must_change_password = True
            profile.updated_by = request.user
            profile.save(update_fields=['must_change_password', 'updated_by', 'updated_at'])
    except Exception:
        pass

    # Build login link with force change hint
    frontend_url = getattr(settings, 'FRONTEND_URL', '').rstrip('/') or 'http://localhost:5173'
    login_link = f"{frontend_url}/?forceChange=true"

    # Compose and send email
    subject = "Your Account Credentials of Apex School System System"
    greeting_name = (f"{user.first_name} {user.last_name}".strip() if user.first_name or user.last_name else user.username)
    message = f"""
Hello {greeting_name},

Your account of Apex School System System has been created.

Username: {user.username}
Password: {password}

Login here: {login_link}

For security, you'll be prompted to change this password after your first login.

If you didn't expect this email, please contact your administrator.

Best regards,
Optimus Technologies
"""
    try:
        send_mail(subject, message, getattr(settings, 'DEFAULT_FROM_EMAIL', None), [user.email], fail_silently=False)
    except Exception as e:
        # Still return success for password set, but include email error detail
        try:
            hip, ua = get_request_meta(request)
            audit_logger.info(
                'USER_CREDENTIALS_SEND_FAIL user=%s username=%s target_user=%s target_username=%s target_email=%s ip=%s ua="%s" error=%s',
                request.user.id,
                request.user.username,
                user.id,
                user.username,
                user.email,
                hip,
                ua,
                str(e)
            )
        except Exception:
            pass
        return Response({
            'message': 'Password set successfully, but email delivery failed.',
            'email_error': str(e)
        }, status=status.HTTP_200_OK)

    try:
        hip, ua = get_request_meta(request)
        audit_logger.info(
            'USER_CREDENTIALS_SENT user=%s username=%s target_user=%s target_username=%s target_email=%s ip=%s ua="%s"',
            request.user.id,
            request.user.username,
            user.id,
            user.username,
            user.email,
            hip,
            ua
        )
    except Exception:
        pass

    return Response({'message': 'Credentials sent successfully.'}, status=status.HTTP_200_OK)


# Current User Profile Views
class CurrentUserProfileView(generics.RetrieveUpdateAPIView):
    """Get or update the current user's profile."""
    serializer_class = ProfileSerializer
    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]
    
    def get_object(self):
        profile, created = Profile.objects.get_or_create(user=self.request.user)
        return profile


# Utility Views
@api_view(['GET'])
@permission_classes([IsAuthenticated, MustChangePasswordPermission])
def profile_stats(request):
    """Get profile statistics."""
    total_profiles = Profile.objects.count()
    active_profiles = Profile.objects.filter(status='active').count()
    suspended_profiles = Profile.objects.filter(status='suspended').count()
    
    roles_count = Roles.objects.count()
    profiles_by_role = {}
    
    for role in Roles.objects.all():
        profiles_by_role[role.role] = role.profiles.count()
    
    return Response({
        'total_profiles': total_profiles,
        'active_profiles': active_profiles,
        'suspended_profiles': suspended_profiles,
        'total_roles': roles_count,
        'profiles_by_role': profiles_by_role
    })


@api_view(['POST'])
@permission_classes([IsAuthenticated, MustChangePasswordPermission])
def update_profile_status(request, pk):
    """Update profile status (activate/suspend)."""
    profile = get_object_or_404(Profile, pk=pk)
    new_status = request.data.get('status')

    # Prevent non-superusers from modifying superuser profiles
    if profile.user.is_superuser and not request.user.is_superuser:
        return Response({'error': 'Not authorized to modify a superuser profile.'}, status=status.HTTP_403_FORBIDDEN)
    
    if new_status not in ['active', 'suspended']:
        return Response(
            {'error': 'Status must be either "active" or "suspended"'}, 
            status=status.HTTP_400_BAD_REQUEST
        )
    
    profile.status = new_status
    profile.updated_by = request.user
    profile.save()
    # Audit event for single status change
    try:
        hip, ua = get_request_meta(request)
        target_user = profile.user
        event = 'USER_SUSPEND' if new_status == 'suspended' else 'USER_ACTIVATE'
        audit_logger.info(
            '%s user=%s username=%s full_name="%s" target_user=%s target_username=%s target_full_name="%s" new_status=%s ip=%s ua="%s"',
            event,
            request.user.id,
            request.user.username,
            f"{request.user.first_name} {request.user.last_name}".strip() or request.user.username,
            target_user.id if target_user else None,
            target_user.username if target_user else None,
            (f"{target_user.first_name} {target_user.last_name}".strip() or target_user.username) if target_user else None,
            new_status,
            hip,
            ua
        )
    except Exception:
        pass
    
    return Response(
        {'message': f'Profile status updated to {new_status}', 'status': new_status},
        status=status.HTTP_200_OK
    )


@api_view(['POST'])
@permission_classes([IsAuthenticated, MustChangePasswordPermission])
def bulk_update_profile_status(request):
    """Bulk update profile statuses.

    Expected payload: {"ids": [1,2,3], "status": "active"|"suspended"}
    Returns per-id results indicating success or error.
    """
    ids = request.data.get('ids', [])
    new_status = request.data.get('status')
    if not isinstance(ids, list) or not ids:
        return Response({'error': 'Provide a non-empty list of ids'}, status=status.HTTP_400_BAD_REQUEST)
    if new_status not in ['active', 'suspended']:
        return Response({'error': 'Status must be either "active" or "suspended"'}, status=status.HTTP_400_BAD_REQUEST)
    results = []
    try:
        hip, ua = get_request_meta(request)
    except Exception:
        hip, ua = 'unknown', 'unknown'
    for pid in ids:
        try:
            profile = Profile.objects.select_related('user').get(pk=pid)
            if profile.user.is_superuser and not request.user.is_superuser:
                results.append({'id': pid, 'username': profile.user.username, 'status': 'error', 'error': 'forbidden_superuser'})
                continue
            profile.status = new_status
            profile.updated_by = request.user
            profile.save()
            # Audit each successful change
            try:
                target_user = profile.user
                event = 'USER_SUSPEND' if new_status == 'suspended' else 'USER_ACTIVATE'
                audit_logger.info(
                    '%s user=%s username=%s full_name="%s" target_user=%s target_username=%s target_full_name="%s" new_status=%s ip=%s ua="%s" bulk=true',
                    event,
                    request.user.id,
                    request.user.username,
                    f"{request.user.first_name} {request.user.last_name}".strip() or request.user.username,
                    target_user.id if target_user else None,
                    target_user.username if target_user else None,
                    (f"{target_user.first_name} {target_user.last_name}".strip() or target_user.username) if target_user else None,
                    new_status,
                    hip,
                    ua
                )
            except Exception:
                pass
            results.append({'id': pid, 'username': profile.user.username, 'status': 'ok'})
        except Profile.DoesNotExist:
            results.append({'id': pid, 'status': 'error', 'error': 'not_found'})
        except Exception as e:
            results.append({'id': pid, 'status': 'error', 'error': str(e)[:200]})
    success = sum(1 for r in results if r['status'] == 'ok')
    failed = len(results) - success
    return Response({'summary': {'success': success, 'failed': failed}, 'results': results}, status=status.HTTP_200_OK)


@api_view(['POST'])
@permission_classes([IsAuthenticated, MustChangePasswordPermission])
def bulk_delete_profiles(request):
    """Bulk delete profiles (and optionally their users).

    Expected payload: {"ids": [1,2], "delete_user": true|false}
    """
    ids = request.data.get('ids', [])
    delete_user = bool(request.data.get('delete_user', False))
    if not isinstance(ids, list) or not ids:
        return Response({'error': 'Provide a non-empty list of ids'}, status=status.HTTP_400_BAD_REQUEST)
    results = []
    for pid in ids:
        try:
            with transaction.atomic():
                profile = Profile.objects.select_related('user').get(pk=pid)
                username = profile.user.username if profile.user else None
                user = profile.user
                if user and user.is_superuser and not request.user.is_superuser:
                    results.append({'id': pid, 'username': username, 'status': 'error', 'error': 'forbidden_superuser'})
                    continue
                profile.delete_profile_picture()
                profile.delete()
                if delete_user and user:
                    user.delete()
            results.append({'id': pid, 'username': username, 'status': 'ok'})
        except Profile.DoesNotExist:
            results.append({'id': pid, 'status': 'error', 'error': 'not_found'})
        except Exception as e:
            results.append({'id': pid, 'status': 'error', 'error': str(e)[:200]})
    success = sum(1 for r in results if r['status'] == 'ok')
    failed = len(results) - success
    return Response({'summary': {'success': success, 'failed': failed}, 'results': results}, status=status.HTTP_200_OK)


@api_view(['GET'])
@permission_classes([IsAuthenticated, MustChangePasswordPermission])
def profile_ids(request):
    """Return all profile IDs matching current filters/search for bulk selection.

    Query params supported: status, role, search
    WARNING: Returns full list; consider server limits if dataset is huge.
    """
    # Simple per-user rate limiting
    RATE_LIMIT = 5  # calls per minute
    cache_key = f"profile_ids_calls_{request.user.id}"
    calls = cache.get(cache_key, 0)
    if calls >= RATE_LIMIT:
        return Response({'error': 'Rate limit exceeded. Try again later.'}, status=status.HTTP_429_TOO_MANY_REQUESTS)
    cache.incr(cache_key) if cache.get(cache_key) is not None else cache.set(cache_key, 1, timeout=60)

    MAX_RETURN = 5000
    qs = Profile.objects.all().select_related('user')
    if not request.user.is_superuser:
        qs = qs.exclude(user__is_superuser=True)
    status_param = request.GET.get('status')
    role_param = request.GET.get('role')
    search = request.GET.get('search')
    if status_param in ['active', 'suspended']:
        qs = qs.filter(status=status_param)
    if role_param:
        qs = qs.filter(role_id=role_param)
    if search:
        qs = qs.filter(
            models.Q(user__username__icontains=search) |
            models.Q(user__first_name__icontains=search) |
            models.Q(user__last_name__icontains=search) |
            models.Q(user__email__icontains=search) |
            models.Q(phone1__icontains=search)
        )
    ids = list(qs.values_list('id', flat=True))
    truncated = False
    if len(ids) > MAX_RETURN:
        ids = ids[:MAX_RETURN]
        truncated = True
    return Response({'count': len(ids), 'ids': ids, 'truncated': truncated, 'max_return': MAX_RETURN}, status=status.HTTP_200_OK)


@api_view(['POST'])
@permission_classes([IsAuthenticated, MustChangePasswordPermission])
def upload_profile_picture(request, pk):
    """Upload or update profile picture."""
    profile = get_object_or_404(Profile, pk=pk)
    
    if 'profile_pic' not in request.FILES:
        return Response(
            {'error': 'No profile picture provided'}, 
            status=status.HTTP_400_BAD_REQUEST
        )
    
    # Delete old profile picture if it exists and is not default
    profile.delete_profile_picture()
    
    # Update with new picture
    profile.profile_pic = request.FILES['profile_pic']
    profile.updated_by = request.user
    profile.save()
    
    serializer = ProfileSerializer(profile, context={'request': request})
    return Response(serializer.data, status=status.HTTP_200_OK)


@api_view(['DELETE'])
@permission_classes([IsAuthenticated, MustChangePasswordPermission])
def delete_profile_picture(request, pk):
    """Delete profile picture and set to default."""
    profile = get_object_or_404(Profile, pk=pk)
    if profile.user.is_superuser and not request.user.is_superuser:
        return Response({'error': 'Not authorized to modify a superuser profile.'}, status=status.HTTP_403_FORBIDDEN)
    
    if profile.delete_profile_picture():
        profile.profile_pic = 'profile_photos/default.avif'
        profile.updated_by = request.user
        profile.save()
        message = "Profile picture deleted successfully."
    else:
        message = "No custom profile picture to delete."
    
    return Response({'message': message}, status=status.HTTP_200_OK)


@api_view(['GET'])
@permission_classes([IsAuthenticated, MustChangePasswordPermission])
def check_django_permissions(request):
    """Check if the current user has specific Django permissions."""
    # Get permissions to check from query params
    permissions_to_check = request.GET.getlist('permissions')
    
    if not permissions_to_check:
        return Response(
            {'error': 'No permissions specified. Use ?permissions=app.permission_name'}, 
            status=status.HTTP_400_BAD_REQUEST
        )
    
    user = request.user
    permission_results = {}
    
    # Check each permission
    for permission in permissions_to_check:
        permission_results[permission] = user.has_perm(permission)
    
    return Response({
        'user_id': user.id,
        'username': user.username,
        'permissions': permission_results
    })


@api_view(['GET'])
@permission_classes([IsAuthenticated, MustChangePasswordPermission])
def user_django_permissions(request):
    """Get all Django permissions for the current user."""
    user = request.user
    
    # Get all permissions the user has (direct and through groups)
    user_permissions = user.get_all_permissions()
    
    # Organize permissions by app
    permissions_by_app = {}
    for perm in user_permissions:
        if '.' in perm:
            app, permission = perm.split('.', 1)
            if app not in permissions_by_app:
                permissions_by_app[app] = []
            permissions_by_app[app].append(permission)
    
    return Response({
        'user_id': user.id,
        'username': user.username,
        'all_permissions': list(user_permissions),
        'permissions_by_app': permissions_by_app
    })


@api_view(['GET'])
@permission_classes([IsAuthenticated, MustChangePasswordPermission])
def search_users(request):
    """Search for users to assign to profiles."""
    query = request.GET.get('q', '')
    
    if len(query) < 2:
        return Response(
            {'error': 'Query must be at least 2 characters long'}, 
            status=status.HTTP_400_BAD_REQUEST
        )
    
    # Find users without profiles
    users_without_profiles = User.objects.filter(
        profile__isnull=True
    ).filter(
        models.Q(username__icontains=query) |
        models.Q(first_name__icontains=query) |
        models.Q(last_name__icontains=query) |
        models.Q(email__icontains=query)
    )[:10]
    
    serializer = UserBasicSerializer(users_without_profiles, many=True)
    return Response(serializer.data)


@api_view(['POST'])
@permission_classes([IsAuthenticated, MustChangePasswordPermission])
def bulk_assign_role(request, pk):
    """Assign a role (pk) to multiple profile IDs.

    Body: { "profile_ids": [1,2,3] }
    Returns counts and list of updated profile ids.
    Also ensures group membership via assign_user_role_group.
    """
    role = get_object_or_404(Roles, pk=pk)
    ids = request.data.get('profile_ids') or []
    if not isinstance(ids, list):
        return Response({'error': 'profile_ids must be a list'}, status=status.HTTP_400_BAD_REQUEST)
    updated = []
    skipped = []
    from .utils import assign_user_role_group
    with transaction.atomic():
        for pid in ids:
            try:
                profile = Profile.objects.select_for_update().get(pk=pid)
                profile.role = role
                profile.updated_by = request.user
                profile.save(update_fields=['role', 'updated_by', 'updated_at'])
                assign_user_role_group(profile)
                updated.append(profile.id)
            except Profile.DoesNotExist:
                skipped.append(pid)
    # Audit log (include role name for richer frontend display)
    try:
        hip, ua = get_request_meta(request)
        audit_logger.info(
            'ROLE_BULK_ASSIGN user=%s username=%s role_id=%s role_name="%s" count=%s skipped=%s ip=%s ua="%s"',
            request.user.id,
            request.user.username,
            role.id,
            getattr(role, 'role', '') or '',
            len(updated),
            len(skipped),
            hip,
            ua
        )
        try:
            from main.views import bump_permission_stream_version
            bump_permission_stream_version([request.user.id] + updated)
        except Exception:
            pass
    except Exception:
        pass
    return Response({'role_id': role.id, 'assigned': updated, 'skipped': skipped, 'count': len(updated)})


@api_view(['POST'])
@permission_classes([IsAuthenticated, MustChangePasswordPermission])
def bulk_unassign_role(request, pk):
    """Unassign a role (pk) from multiple profile IDs (set their role to another provided role or reject).

    For now, we require a target_role_id or allow clearing not permitted (since Profile.role is non-nullable).
    Body: { "profile_ids": [...], "target_role_id": <int> }
    """
    role = get_object_or_404(Roles, pk=pk)
    ids = request.data.get('profile_ids') or []
    target_role_id = request.data.get('target_role_id')
    if not isinstance(ids, list):
        return Response({'error': 'profile_ids must be a list'}, status=status.HTTP_400_BAD_REQUEST)
    if target_role_id is None:
        return Response({'error': 'target_role_id is required to reassign users (role cannot be null).'}, status=status.HTTP_400_BAD_REQUEST)
    try:
        target_role = Roles.objects.get(pk=target_role_id)
    except Roles.DoesNotExist:
        return Response({'error': 'target_role_id does not exist'}, status=status.HTTP_400_BAD_REQUEST)
    updated = []
    skipped = []
    from .utils import assign_user_role_group
    with transaction.atomic():
        for pid in ids:
            try:
                profile = Profile.objects.select_for_update().get(pk=pid, role=role)
                profile.role = target_role
                profile.updated_by = request.user
                profile.save(update_fields=['role', 'updated_by', 'updated_at'])
                assign_user_role_group(profile)
                updated.append(profile.id)
            except Profile.DoesNotExist:
                skipped.append(pid)
    # Audit log (include both old and new role names for clarity)
    try:
        hip, ua = get_request_meta(request)
        audit_logger.info(
            'ROLE_BULK_UNASSIGN user=%s username=%s role_id=%s role_name="%s" new_role_id=%s new_role_name="%s" count=%s skipped=%s ip=%s ua="%s"',
            request.user.id,
            request.user.username,
            role.id,
            getattr(role, 'role', '') or '',
            target_role.id,
            getattr(target_role, 'role', '') or '',
            len(updated),
            len(skipped),
            hip,
            ua
        )
        try:
            from main.views import bump_permission_stream_version
            bump_permission_stream_version([request.user.id] + updated)
        except Exception:
            pass
    except Exception:
        pass
    return Response({'role_id': role.id, 'new_role_id': target_role.id, 'reassigned': updated, 'skipped': skipped, 'count': len(updated)})


# Password Reset Views
@api_view(['POST'])
@permission_classes([AllowAny])
def password_reset_request(request):
    """Request password reset by email."""
    serializer = PasswordResetRequestSerializer(data=request.data)
    if serializer.is_valid():
        try:
            serializer.save()
            return Response({
                'message': 'Password reset email sent successfully. Please check your email.'
            }, status=status.HTTP_200_OK)
        except Exception as e:
            return Response({
                'error': 'Failed to send password reset email. Please try again later.'
            }, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@api_view(['POST'])
@permission_classes([AllowAny])
def password_reset_confirm(request, uidb64, token):
    """Confirm password reset with token."""
    try:
        # Decode the user ID
        uid = force_str(urlsafe_base64_decode(uidb64))
        user = User.objects.get(pk=uid)
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        return Response({
            'error': 'Invalid reset link.'
        }, status=status.HTTP_400_BAD_REQUEST)
    
    # Check if token is valid
    if not default_token_generator.check_token(user, token):
        return Response({
            'error': 'Invalid or expired reset link.'
        }, status=status.HTTP_400_BAD_REQUEST)
    
    # Validate and save new password
    serializer = PasswordResetConfirmSerializer(data=request.data)
    if serializer.is_valid():
        serializer.save(user)
        return Response({
            'message': 'Password reset successfully. You can now login with your new password.'
        }, status=status.HTTP_200_OK)
    
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@api_view(['GET'])
@permission_classes([AllowAny])
def password_reset_validate_token(request, uidb64, token):
    """Validate password reset token."""
    try:
        # Decode the user ID
        uid = force_str(urlsafe_base64_decode(uidb64))
        user = User.objects.get(pk=uid)
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        return Response({
            'valid': False,
            'error': 'Invalid reset link.'
        }, status=status.HTTP_400_BAD_REQUEST)
    
    # Check if token is valid
    if default_token_generator.check_token(user, token):
        return Response({
            'valid': True,
            'email': user.email,
            'username': user.username
        }, status=status.HTTP_200_OK)
    else:
        return Response({
            'valid': False,
            'error': 'Invalid or expired reset link.'
        }, status=status.HTTP_400_BAD_REQUEST)


# Password Change (Authenticated)
@api_view(['POST'])
@permission_classes([IsAuthenticated])
def change_password(request):
    """Allow authenticated user to change their own password."""
    # Rate limiting strategy: prefer atomic Redis INCR if Redis cache backend, fallback to locmem counter
    RATE_LIMIT = 5
    WINDOW_SECONDS = 60 * 60  # 1 hour
    cache_key = f"change_password_attempts:{request.user.id}"
    try:
        # Attempt atomic increment (Redis supports incr on missing keys after setting)
        if cache.get(cache_key) is None:
            cache.set(cache_key, 1, timeout=WINDOW_SECONDS)
            attempts = 1
        else:
            try:
                cache.incr(cache_key)
            except Exception:
                # Fallback non-atomic increment
                current = cache.get(cache_key, 0) + 1
                cache.set(cache_key, current, timeout=WINDOW_SECONDS)
            attempts = cache.get(cache_key, 0)
    except Exception:
        attempts = 0  # If cache unavailable, disable rate limiting silently
    hashed_ip, ua = get_request_meta(request)
    if attempts and attempts > RATE_LIMIT:
        audit_logger.info(
            'PASSWORD_CHANGE_RATE_LIMIT user=%s ip=%s ua="%s" attempts=%s limit=%s',
            request.user.id,
            hashed_ip,
            ua,
            attempts,
            RATE_LIMIT
        )
        return Response({'error': 'Rate limit exceeded. Try again later.'}, status=status.HTTP_429_TOO_MANY_REQUESTS)
    serializer = ChangePasswordSerializer(data=request.data, context={'request': request})
    if serializer.is_valid():
        serializer.save()
        # Clear must_change_password flag on the user's profile if present
        try:
            profile = request.user.profile
            if profile.must_change_password:
                profile.must_change_password = False
                profile.updated_by = request.user
                profile.save(update_fields=['must_change_password', 'updated_by', 'updated_at'])
        except Profile.DoesNotExist:
            pass
        # Invalidate existing token to force re-authentication if desired
        try:
            request.user.auth_token.delete()
        except Exception:
            pass
        # Issue new token
        token, _ = Token.objects.get_or_create(user=request.user)
        audit_logger.info(
            'PASSWORD_CHANGE_SUCCESS user=%s username=%s full_name="%s" ip=%s ua="%s" attempts=%s',
            request.user.id,
            request.user.username,
            f"{request.user.first_name} {request.user.last_name}".strip() or request.user.username,
            hashed_ip,
            ua,
            attempts
        )
        return Response({'message': 'Password changed successfully', 'token': token.key}, status=status.HTTP_200_OK)
    audit_logger.info(
        'PASSWORD_CHANGE_FAILURE user=%s username=%s full_name="%s" ip=%s ua="%s" errors=%s',
        request.user.id,
        request.user.username,
        f"{request.user.first_name} {request.user.last_name}".strip() or request.user.username,
        hashed_ip,
        ua,
        serializer.errors
    )
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


# Audit Logs Retrieval (Admin/Superuser)
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def audit_logs(request):
    """Return parsed security audit log entries with filtering & pagination.

    Query params:
      event: repeatable (?event=LOGIN_SUCCESS&event=PASSWORD_CHANGE_FAILURE)
      user: user id to filter
      search: substring search across line
      since / until: ISO8601 datetimes
      page: page number (1-based)
      page_size: items per page (max 100)
    """
    # Security: restrict to superuser or staff with specific perms
    if not (request.user.is_superuser or request.user.is_staff):
        return Response({'detail': 'Not authorized'}, status=status.HTTP_403_FORBIDDEN)

    from datetime import datetime
    from pathlib import Path
    from django.conf import settings

    log_path = Path(settings.BASE_DIR) / 'logs' / 'security_audit.log'
    if not log_path.exists():
        return Response({'results': [], 'count': 0, 'page': 1, 'page_size': 0})

    # Parse params
    events_filter = set([e.upper() for e in request.query_params.getlist('event') if e])
    user_filter = request.query_params.get('user')
    search = request.query_params.get('search', '').strip()
    since = request.query_params.get('since')
    until = request.query_params.get('until')
    page = max(int(request.query_params.get('page', 1)), 1)
    page_size = int(request.query_params.get('page_size', 25))
    if page_size > 100:
        page_size = 100

    def parse_time(val, default=None):
        if not val:
            return default
        try:
            return datetime.fromisoformat(val)
        except Exception:
            return default

    since_dt = parse_time(since)
    until_dt = parse_time(until)

    entries = []
    with open(log_path, 'r', encoding='utf-8') as f:
        lines = f.readlines()

    for line in lines:
        raw = line.strip()
        if not raw:
            continue
        parts = raw.split(' ', 3)
        if len(parts) < 4:
            continue
        level, date_part, time_part, remainder = parts
        ts_str = f'{date_part} {time_part.split(",")[0]}'
        try:
            ts = datetime.strptime(ts_str, '%Y-%m-%d %H:%M:%S')
        except Exception:
            continue
        if since_dt and ts < since_dt:
            continue
        if until_dt and ts > until_dt:
            continue
        rem_parts = remainder.split()
        if not rem_parts:
            continue
        # Expected pattern: <module> <EVENT_TYPE> k=v ...
        if len(rem_parts) >= 2:
            module_token = rem_parts[0]
            event_type = rem_parts[1]
            data_tokens = rem_parts[2:]
        else:  # Fallback: treat first token as event type (previous behavior)
            module_token = None
            event_type = rem_parts[0]
            data_tokens = rem_parts[1:]
        if events_filter and event_type not in events_filter:
            continue
        data = {}
        i = 0
        while i < len(data_tokens):
            token = data_tokens[i]
            if '=' in token:
                k, v = token.split('=', 1)
                key = k.lower()
                
                # Handle quoted values that may span multiple tokens
                if v.startswith('"') and not v.endswith('"'):
                    # Multi-token quoted value - collect until closing quote
                    quoted_parts = [v]
                    i += 1
                    while i < len(data_tokens):
                        next_token = data_tokens[i]
                        quoted_parts.append(next_token)
                        if next_token.endswith('"'):
                            break
                        i += 1
                    value = ' '.join(quoted_parts).strip('"')
                else:
                    # Single token value
                    value = v.strip('"')
                
                data[key] = value
            i += 1
        if user_filter and str(data.get('user')) != str(user_filter):
            continue
        if search and search.lower() not in raw.lower():
            continue
        entries.append({
            'timestamp': ts.isoformat(),
            'level': level,
            'event': event_type,
            **data
        })

    # Most recent last; sort descending for UI (recent first)
    entries.sort(key=lambda e: e['timestamp'], reverse=True)
    
    # Parse User Agent strings for better display
    from .utils import parse_user_agent
    for e in entries:
        ua_string = e.get('ua', '')
        if ua_string and ua_string not in ['unknown', '']:
            ua_info = parse_user_agent(ua_string)
            e['parsed_ua'] = ua_info
        else:
            # Provide empty parsed_ua structure for entries without User Agent data
            e['parsed_ua'] = {
                'browser': '',
                'version': '',
                'os': '',
                'device': ''
            }
    
    # Enrich ALL entries with usernames and full names
    user_ids_to_enrich = {e['user'] for e in entries if e.get('user')}
    if user_ids_to_enrich:
        try:
            from django.contrib.auth import get_user_model
            UserModel = get_user_model()
            users = UserModel.objects.filter(id__in=list(user_ids_to_enrich)).only('id', 'username', 'first_name', 'last_name')
            id_map = {str(u.id): {
                'username': u.username,
                'full_name': f"{u.first_name} {u.last_name}".strip() or u.username
            } for u in users}
            
            # Enrich all entries with user information
            for e in entries:
                user_id = e.get('user')
                if user_id:
                    user_info = id_map.get(str(user_id))
                    if user_info:
                        # Always set username and full_name, regardless of what was there before
                        e['username'] = user_info['username']
                        e['full_name'] = user_info['full_name']
        except Exception:
            pass
    total = len(entries)
    start = (page - 1) * page_size
    end = start + page_size
    page_entries = entries[start:end]

    return Response({
        'results': page_entries,
        'count': total,
        'page': page,
        'page_size': page_size,
        'total_pages': (total + page_size - 1) // page_size,
    })


# Session summary (computed from audit log + active Django sessions)
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def sessions_summary(request):
    """Return summary of current active logins and recent logouts.

    Active sessions are detected from both:
    1. Audit log analysis (LOGIN_SUCCESS after last LOGOUT)
    2. Django's actual session store (for sessions even after log clearing)
    
    Recent logouts limited to 50 entries from audit log.
    """
    if not (request.user.is_superuser or request.user.is_staff):
        return Response({'detail': 'Not authorized'}, status=status.HTTP_403_FORBIDDEN)
    
    from datetime import datetime, timezone
    from pathlib import Path
    from django.conf import settings
    from django.contrib.sessions.models import Session
    from django.contrib.auth import get_user_model
    from rest_framework.authtoken.models import Token
    
    UserModel = get_user_model()
    
    # First, get active sessions from Django's session store
    active_django_sessions = {}
    try:
        # Get all active sessions
        active_sessions = Session.objects.filter(expire_date__gt=datetime.now(timezone.utc))
        for session in active_sessions:
            try:
                session_data = session.get_decoded()
                user_id = session_data.get('_auth_user_id')
                if user_id:
                    # For session-based auth, we don't have exact login time, use session creation heuristic
                    active_django_sessions[user_id] = {
                        'user': user_id,
                        'timestamp': session.expire_date.isoformat(),  # Approximate
                        'session_key': session.session_key[:8] + '...',
                        'source': 'django_session'
                    }
            except Exception:
                continue
    except Exception:
        pass
    
    # Also check for token-based sessions (DRF tokens)
    try:
        # Get all tokens (these don't expire by default)
        tokens = Token.objects.select_related('user').all()
        for token in tokens:
            user_id = str(token.user.id)
            if user_id not in active_django_sessions:
                # If we don't have session info, show token-based access
                active_django_sessions[user_id] = {
                    'user': user_id,
                    'timestamp': token.created.isoformat(),
                    'token_key': token.key[:8] + '...',
                    'source': 'api_token'
                }
    except Exception:
        pass
    
    # Now parse audit log for historical data
    log_path = Path(settings.BASE_DIR) / 'logs' / 'security_audit.log'
    last_login = {}  # user_id -> (timestamp_iso, meta dict)
    last_logout = {}  # user_id -> (timestamp_iso, meta)
    
    if log_path.exists():
        try:
            lines = log_path.read_text(encoding='utf-8').splitlines()
            # Parse lines (reuse lightweight parsing similar to audit_logs)
            for raw in lines:
                raw = raw.strip()
                if not raw:
                    continue
                parts = raw.split(' ', 3)
                if len(parts) < 4:
                    continue
                level, date_part, time_part, remainder = parts
                ts_str = f'{date_part} {time_part.split(",")[0]}'
                try:
                    ts = datetime.strptime(ts_str, '%Y-%m-%d %H:%M:%S')
                except Exception:
                    continue
                rem_parts = remainder.split()
                if not rem_parts:
                    continue
                if len(rem_parts) >= 2:
                    module_token = rem_parts[0]
                    event_type = rem_parts[1]
                    data_tokens = rem_parts[2:]
                else:
                    event_type = rem_parts[0]
                    data_tokens = rem_parts[1:]
                if event_type not in ('LOGIN_SUCCESS', 'LOGOUT'):
                    continue
                data = {}
                for token in data_tokens:
                    if '=' in token:
                        k, v = token.split('=', 1)
                        data[k.lower()] = v.strip('"')
                user_id = data.get('user')
                if not user_id:
                    continue
                entry = {
                    'user': user_id,
                    'timestamp': ts.isoformat(),
                    'username': data.get('username'),
                    'ip': data.get('ip'),
                    'ua': data.get('ua'),
                    'source': 'audit_log'
                }
                if event_type == 'LOGIN_SUCCESS':
                    last_login[user_id] = entry
                elif event_type == 'LOGOUT':
                    last_logout[user_id] = entry
        except Exception:
            pass
    
    # Determine active sessions from audit log
    active_from_log = []
    for user_id, login_entry in last_login.items():
        logout_entry = last_logout.get(user_id)
        if not logout_entry or logout_entry['timestamp'] < login_entry['timestamp']:
            active_from_log.append(login_entry)
    
    # Merge active sessions: prioritize audit log data if available, otherwise use Django sessions
    active = {}
    
    # Start with Django sessions (fallback for when logs are cleared)
    for user_id, session_entry in active_django_sessions.items():
        active[user_id] = session_entry
    
    # Override with audit log data if available (more detailed)
    for login_entry in active_from_log:
        user_id = login_entry['user']
        active[user_id] = login_entry
    
    active = list(active.values())
    # Build recent logouts list (most recent first) limited to 50
    recent_logouts = sorted(last_logout.values(), key=lambda e: e['timestamp'], reverse=True)[:50]
    # Augment with duration if we have corresponding login
    for re in recent_logouts:
        login_entry = last_login.get(re['user'])
        if login_entry and login_entry['timestamp'] <= re['timestamp']:
            try:
                t_login = datetime.fromisoformat(login_entry['timestamp'])
                t_logout = datetime.fromisoformat(re['timestamp'])
                seconds = int((t_logout - t_login).total_seconds())
                re['session_seconds'] = seconds
            except Exception:
                pass
    
    # Sort active by most recent timestamp
    active.sort(key=lambda e: e['timestamp'], reverse=True)
    
    # Enrich ALL sessions with usernames and full names
    try:
        # Get all user IDs that need enrichment (both missing username and missing full_name)
        all_user_ids = {e['user'] for e in active + recent_logouts if e.get('user')}
        
        if all_user_ids:
            users = UserModel.objects.filter(id__in=list(all_user_ids)).only('id', 'username', 'first_name', 'last_name')
            id_map = {str(u.id): {'username': u.username, 'full_name': (f"{u.first_name} {u.last_name}".strip() or u.username)} for u in users}
            
            # Enrich all sessions (active and recent_logouts) with user information
            for coll in (active, recent_logouts):
                for e in coll:
                    user_id = e.get('user')
                    if user_id:
                        info = id_map.get(str(user_id))
                        if info:
                            # Always set username and full_name, regardless of what was there before
                            e['username'] = info['username']
                            e['full_name'] = info['full_name']
    except Exception:
        pass
    
    return Response({'active': active, 'recent_logouts': recent_logouts})


# Clear Audit Logs (Superuser only)
@api_view(['DELETE'])
@permission_classes([IsAuthenticated])
def clear_audit_logs(request):
    """Clear all security audit log entries. Superuser only."""
    if not request.user.is_superuser:
        return Response({'detail': 'Only superusers can clear audit logs'}, status=status.HTTP_403_FORBIDDEN)
    
    from pathlib import Path
    from django.conf import settings
    
    log_path = Path(settings.BASE_DIR) / 'logs' / 'security_audit.log'
    try:
        if log_path.exists():
            # Clear the file content but keep the file
            log_path.write_text('', encoding='utf-8')
            audit_logger.info('AUDIT_LOGS_CLEARED user=%s username=%s full_name="%s"', 
                            request.user.id, 
                            request.user.username, 
                            f"{request.user.first_name} {request.user.last_name}".strip() or request.user.username)
            return Response({'message': 'Audit logs cleared successfully'}, status=status.HTTP_200_OK)
        else:
            return Response({'message': 'No audit log file found'}, status=status.HTTP_404_NOT_FOUND)
    except Exception as e:
        return Response({'error': f'Failed to clear audit logs: {str(e)}'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)