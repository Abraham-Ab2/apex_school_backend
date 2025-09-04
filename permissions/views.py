from rest_framework import generics, status
from common.pagination import BaseStandardPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.decorators import api_view, permission_classes
from django.shortcuts import get_object_or_404
from django.db import transaction
from django.contrib.auth import get_user_model

from .models import TemplateCategory, TemplatePermission, UserTemplatePermission, GroupTemplatePermission, OperationalTime
from .serializers import (
	TemplateCategoryListSerializer,
	TemplateCategoryDetailSerializer,
	TemplateCategoryCreateSerializer,
	TemplateCategoryUpdateSerializer,
	TemplateCategoryBulkCreateSerializer,
	TemplateCategoryChoiceSerializer,
	# Permission serializers
	TemplatePermissionListSerializer,
	TemplatePermissionDetailSerializer,
	TemplatePermissionCreateSerializer,
	TemplatePermissionUpdateSerializer,
	TemplatePermissionBulkCreateSerializer,
	TemplatePermissionChoiceSerializer,
	# UserTemplatePermission serializers
	UserTemplatePermissionListSerializer,
	UserTemplatePermissionDetailSerializer,
	UserTemplatePermissionCreateSerializer,
	UserTemplatePermissionBulkCreateSerializer,
	# GroupTemplatePermission serializers
	GroupTemplatePermissionListSerializer,
	GroupTemplatePermissionDetailSerializer,
	GroupTemplatePermissionCreateSerializer,
	GroupTemplatePermissionBulkCreateSerializer,
	# OperationalTime serializers
	OperationalTimeDetailSerializer,
	OperationalTimeCreateSerializer,
	OperationalTimeUpdateSerializer,
)
from . import utils as _utils


# ---------------------------------------------------------------------------
# Compatibility wrapper so middleware importing get_combined_permissions works
# ---------------------------------------------------------------------------
def get_combined_permissions(user):  # pragma: no cover - thin wrapper
	return _utils.get_combined_permissions(user)


# ---------------------------------------------------------------------------
# TemplateCategory CRUD Views
# ---------------------------------------------------------------------------
class TemplateCategoryListCreateView(generics.ListCreateAPIView):
	queryset = TemplateCategory.objects.all().order_by('Category')
	permission_classes = [IsAuthenticated]
	pagination_class = BaseStandardPagination

	def get_serializer_class(self):  # pragma: no cover - simple branch
		if self.request.method == 'POST':
			return TemplateCategoryCreateSerializer
		return TemplateCategoryListSerializer

	def perform_create(self, serializer):
		instance = serializer.save()
		# Broadcast global invalidation
		try:  # pragma: no cover
			from asgiref.sync import async_to_sync
			from permissions.consumers import broadcast_global_permissions_invalidation
			async_to_sync(broadcast_global_permissions_invalidation)(source='template-category-create', reason='category-created')
		except Exception:  # noqa: E722
			pass


class TemplateCategoryDetailView(generics.RetrieveUpdateDestroyAPIView):
	queryset = TemplateCategory.objects.all()
	permission_classes = [IsAuthenticated]

	def get_serializer_class(self):  # pragma: no cover - simple branch
		if self.request.method in ('PUT', 'PATCH'):
			return TemplateCategoryUpdateSerializer
		return TemplateCategoryDetailSerializer

	def destroy(self, request, *args, **kwargs):
		instance = self.get_object()
		instance_id = instance.id
		self.perform_destroy(instance)
		try:  # pragma: no cover
			from asgiref.sync import async_to_sync
			from permissions.consumers import broadcast_global_permissions_invalidation
			async_to_sync(broadcast_global_permissions_invalidation)(source='template-category-delete', reason='category-deleted')
		except Exception:  # noqa: E722
			pass
		return Response({'deleted': True, 'id': instance_id})


class TemplateCategoryBulkCreateView(generics.CreateAPIView):
	queryset = TemplateCategory.objects.all()
	permission_classes = [IsAuthenticated]
	serializer_class = TemplateCategoryBulkCreateSerializer

	def create(self, request, *args, **kwargs):
		serializer = self.get_serializer(data=request.data, many=True)
		serializer.is_valid(raise_exception=True)
		with transaction.atomic():
			self.perform_create(serializer)
		headers = self.get_success_headers(serializer.data)
		try:  # pragma: no cover
			from asgiref.sync import async_to_sync
			from permissions.consumers import broadcast_global_permissions_invalidation
			async_to_sync(broadcast_global_permissions_invalidation)(source='template-category-bulk-create', reason='category-bulk-created')
		except Exception:  # noqa: E722
			pass
		return Response(serializer.data, status=status.HTTP_201_CREATED, headers=headers)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def template_category_choices(request):
	qs = TemplateCategory.objects.all().order_by('Category')
	data = TemplateCategoryChoiceSerializer(qs, many=True).data
	return Response(data)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def bulk_delete_template_categories(request):
	"""Bulk delete endpoint.

	Body: {"ids": [1,2,3]}
	Returns: {deleted_count: N, deleted_ids: [...]} (missing/invalid silently ignored)
	"""
	ids = request.data.get('ids')
	if not isinstance(ids, list) or not ids:
		return Response({'detail': 'Provide a non-empty list of ids.'}, status=status.HTTP_400_BAD_REQUEST)
	# Filter existing only
	qs = TemplateCategory.objects.filter(id__in=ids)
	existing_ids = list(qs.values_list('id', flat=True))
	deleted_count = qs.count()
	qs.delete()
	try:  # pragma: no cover
		from asgiref.sync import async_to_sync
		from permissions.consumers import broadcast_global_permissions_invalidation
		async_to_sync(broadcast_global_permissions_invalidation)(source='template-category-bulk-delete', reason='category-bulk-deleted')
	except Exception:  # noqa: E722
		pass
	return Response({'deleted_count': deleted_count, 'deleted_ids': existing_ids})


__all__ = [
	'TemplateCategoryListCreateView',
	'TemplateCategoryDetailView',
	'TemplateCategoryBulkCreateView',
	'template_category_choices',
	'bulk_delete_template_categories',
	'get_combined_permissions',
]

# ---------------------------------------------------------------------------
# Compatibility / legacy endpoints expected by existing frontend code
# ---------------------------------------------------------------------------

UserModel = get_user_model()

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def user_permissions_view(request, user_id: int):
	"""Return combined (direct + group) template permissions for a user, grouped by category.

	Response shape expected by current frontend:
	{
	  "user_id": <int>,
	  "permissions_by_category": {
		  "Category Label": [
			  {"id": ..., "url_name": ..., "label": ..., "icon_class": ..., "category_id": ..., "category_label": ..., "source": "user|group|user_group"}
		  ],
		  ...
	  },
	  "total_permissions": <int>
	}
	"""
	user = get_object_or_404(UserModel, pk=user_id)

	# Direct user permissions
	direct_qs = TemplatePermission.objects.filter(
		usertemplatepermission__user=user
	).select_related('category').distinct()

	# Group-derived permissions
	group_qs = TemplatePermission.objects.filter(
		grouptemplatepermission__group__in=user.groups.all()
	).select_related('category').distinct()

	perms_map = {}
	source_tracker = {}
	for p in direct_qs:
		perms_map[p.id] = p
		source_tracker[p.id] = {'user'}
	for p in group_qs:
		if p.id not in perms_map:
			perms_map[p.id] = p
			source_tracker[p.id] = {'group'}
		else:
			source_tracker[p.id].add('group')

	# Group by category label (with category icon metadata)
	grouped = {}
	for pid, perm in perms_map.items():
		cat_label = perm.category.label if perm.category else 'Uncategorized'
		cat_icon = perm.category.icon_class if perm.category else 'fas fa-circle'
		# New structure: each category maps to {icon_class: str, permissions: [..]}
		if cat_label not in grouped:
			grouped[cat_label] = {
				'icon_class': cat_icon,
				'permissions': []
			}
		src_set = source_tracker[pid]
		if src_set == {'user'}:
			source_val = 'user'
		elif src_set == {'group'}:
			source_val = 'group'
		else:
			source_val = 'user_group'
		grouped[cat_label]['permissions'].append({
			'id': perm.id,
			'url_name': perm.url_name,
			'label': perm.label,
			'icon_class': perm.icon_class,
			'category_id': perm.category.id if perm.category else None,
			'category_label': cat_label,
			'source': source_val,
			'component_name': perm.url_name,
		})

	# Backward compatibility: provide legacy flat list form if consumers expect array
	legacy_grouped = {k: [p for p in v['permissions']] for k, v in grouped.items()}

	# Sort permissions inside each category for stable ordering
	for cat in grouped.values():
		cat['permissions'].sort(key=lambda x: x['label'])

	return Response({
		'user_id': user.id,
		'permissions_by_category': grouped,  # new rich structure
		'legacy_permissions_by_category': legacy_grouped,  # deprecated
		'total_permissions': sum(len(v['permissions']) for v in grouped.values())
	})


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def categories_list_view(request):
	"""Return all template categories (compat endpoint)."""
	qs = TemplateCategory.objects.all().order_by('Category')
	data = [
		{
			'id': c.id,
			'category': c.Category,
			'label': c.label,
			'description': c.description,
			'icon_class': c.icon_class,
		}
		for c in qs
	]
	return Response({'results': data, 'count': len(data)})


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def permissions_list_view(request):
	"""Return all template permissions (compat endpoint)."""
	qs = TemplatePermission.objects.select_related('category').all().order_by('label')
	data = [
		{
			'id': p.id,
			'url_name': p.url_name,
			'label': p.label,
			'icon_class': p.icon_class,
			'category_id': p.category.id if p.category else None,
			'category_label': p.category.label if p.category else None,
			'component_name': p.url_name,
		}
		for p in qs
	]
	return Response({'results': data, 'count': len(data)})

__all__ += [
	'user_permissions_view',
	'categories_list_view',
	'permissions_list_view',
]

# ---------------------------------------------------------------------------
# TemplatePermission CRUD Views
# ---------------------------------------------------------------------------
class TemplatePermissionListCreateView(generics.ListCreateAPIView):
	"""List/create template permissions with optional ordering.

	Ordering: supply ?ordering=field or ?ordering=-field. Allowed fields:
	- label
	- url_name
	- category (maps to category__label)

	Multiple comma‑separated fields are accepted; unrecognised fields are ignored.
	Default ordering: label ASC.
	"""
	permission_classes = [IsAuthenticated]
	pagination_class = BaseStandardPagination

	ALLOWED_ORDER_FIELDS = {
		'label': 'label',
		'url_name': 'url_name',
		'category': 'category__label',
	}

	def get_queryset(self):  # pragma: no cover - simple deterministic logic
		qs = TemplatePermission.objects.select_related('category').all()
		ordering_param = self.request.query_params.get('ordering')
		if ordering_param:
			order_by_clauses = []
			for raw in ordering_param.split(','):
				raw = raw.strip()
				if not raw:
					continue
				prefix = ''
				field = raw
				if raw.startswith('-'):
					prefix = '-'
					field = raw[1:]
				mapped = self.ALLOWED_ORDER_FIELDS.get(field)
				if mapped:
					order_by_clauses.append(prefix + mapped)
			if order_by_clauses:
				qs = qs.order_by(*order_by_clauses)
		else:
			qs = qs.order_by('label')
		return qs

	def get_serializer_class(self):  # pragma: no cover
		if self.request.method == 'POST':
			return TemplatePermissionCreateSerializer
		return TemplatePermissionListSerializer

	def perform_create(self, serializer):
		instance = serializer.save()
		try:  # pragma: no cover
			from asgiref.sync import async_to_sync
			from permissions.consumers import broadcast_global_permissions_invalidation
			async_to_sync(broadcast_global_permissions_invalidation)(source='template-permission-create', reason='permission-created')
		except Exception:  # noqa: E722
			pass


class TemplatePermissionDetailView(generics.RetrieveUpdateDestroyAPIView):
	queryset = TemplatePermission.objects.select_related('category').all()
	permission_classes = [IsAuthenticated]

	def get_serializer_class(self):  # pragma: no cover
		if self.request.method in ('PUT', 'PATCH'):
			return TemplatePermissionUpdateSerializer
		return TemplatePermissionDetailSerializer

	def destroy(self, request, *args, **kwargs):
		instance = self.get_object()
		pk = instance.pk
		self.perform_destroy(instance)
		try:  # pragma: no cover
			from asgiref.sync import async_to_sync
			from permissions.consumers import broadcast_global_permissions_invalidation
			async_to_sync(broadcast_global_permissions_invalidation)(source='template-permission-delete', reason='permission-deleted')
		except Exception:  # noqa: E722
			pass
		return Response({'deleted': True, 'id': pk})


class TemplatePermissionBulkCreateView(generics.CreateAPIView):
	queryset = TemplatePermission.objects.all()
	permission_classes = [IsAuthenticated]
	serializer_class = TemplatePermissionBulkCreateSerializer

	def create(self, request, *args, **kwargs):
		serializer = self.get_serializer(data=request.data, many=True)
		serializer.is_valid(raise_exception=True)
		with transaction.atomic():
			self.perform_create(serializer)
		headers = self.get_success_headers(serializer.data)
		try:  # pragma: no cover
			from asgiref.sync import async_to_sync
			from permissions.consumers import broadcast_global_permissions_invalidation
			async_to_sync(broadcast_global_permissions_invalidation)(source='template-permission-bulk-create', reason='permission-bulk-created')
		except Exception:  # noqa: E722
			pass
		return Response(serializer.data, status=status.HTTP_201_CREATED, headers=headers)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def template_permission_choices(request):
	qs = TemplatePermission.objects.select_related('category').all().order_by('label')
	data = TemplatePermissionChoiceSerializer(qs, many=True).data
	return Response(data)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def bulk_delete_template_permissions(request):
	"""Bulk delete template permissions.

	Body: {"ids": [1,2,3]}
	Returns: {deleted_count: N, deleted_ids: [...]}"""
	ids = request.data.get('ids')
	if not isinstance(ids, list) or not ids:
		return Response({'detail': 'Provide a non-empty list of ids.'}, status=status.HTTP_400_BAD_REQUEST)
	qs = TemplatePermission.objects.filter(id__in=ids)
	existing_ids = list(qs.values_list('id', flat=True))
	deleted_count = qs.count()
	qs.delete()
	try:  # pragma: no cover
		from asgiref.sync import async_to_sync
		from permissions.consumers import broadcast_global_permissions_invalidation
		async_to_sync(broadcast_global_permissions_invalidation)(source='template-permission-bulk-delete', reason='permission-bulk-deleted')
	except Exception:  # noqa: E722
		pass
	return Response({'deleted_count': deleted_count, 'deleted_ids': existing_ids})


# Extend exports
__all__ += [
	'TemplatePermissionListCreateView',
	'TemplatePermissionDetailView',
	'TemplatePermissionBulkCreateView',
	'template_permission_choices',
	'bulk_delete_template_permissions',
]

# ---------------------------------------------------------------------------
# UserTemplatePermission Views
# ---------------------------------------------------------------------------
class UserTemplatePermissionListCreateView(generics.ListCreateAPIView):
	permission_classes = [IsAuthenticated]
	pagination_class = BaseStandardPagination

	def get_queryset(self):
		qs = UserTemplatePermission.objects.select_related('user', 'template_permission', 'template_permission__category').all().order_by('-created_at')
		user_id = self.request.query_params.get('user_id')
		tperm_id = self.request.query_params.get('template_permission_id')
		if user_id:
			qs = qs.filter(user_id=user_id)
		if tperm_id:
			qs = qs.filter(template_permission_id=tperm_id)
		return qs

	def get_serializer_class(self):  # pragma: no cover
		if self.request.method == 'POST':
			return UserTemplatePermissionCreateSerializer
		return UserTemplatePermissionListSerializer

	def create(self, request, *args, **kwargs):
		# Expect a single object payload {user_id, template_permission_id}
		serializer = self.get_serializer(data=request.data)
		serializer.is_valid(raise_exception=True)
		with transaction.atomic():
			instance = serializer.save()
		# Broadcast to that user so all their sessions refresh
		try:  # pragma: no cover - best effort notification
			from asgiref.sync import async_to_sync
			from permissions.consumers import broadcast_permissions_invalidation
			async_to_sync(broadcast_permissions_invalidation)([instance.user_id], source='user-template-create')
		except Exception:  # noqa: E722
			pass
		headers = self.get_success_headers(serializer.data)
		return Response(serializer.data, status=status.HTTP_201_CREATED, headers=headers)


class UserTemplatePermissionDetailView(generics.RetrieveDestroyAPIView):
	permission_classes = [IsAuthenticated]
	queryset = UserTemplatePermission.objects.select_related('user', 'template_permission', 'template_permission__category').all()
	serializer_class = UserTemplatePermissionDetailSerializer

	def destroy(self, request, *args, **kwargs):
		instance = self.get_object()
		pk = instance.pk
		user_id = instance.user_id
		self.perform_destroy(instance)
		# Broadcast after delete
		try:  # pragma: no cover
			from asgiref.sync import async_to_sync
			from permissions.consumers import broadcast_permissions_invalidation
			async_to_sync(broadcast_permissions_invalidation)([user_id], source='user-template-delete')
		except Exception:  # noqa: E722
			pass
		return Response({'deleted': True, 'id': pk})


class UserTemplatePermissionBulkCreateView(generics.CreateAPIView):
	permission_classes = [IsAuthenticated]
	queryset = UserTemplatePermission.objects.all()
	serializer_class = UserTemplatePermissionBulkCreateSerializer

	def create(self, request, *args, **kwargs):
		# ListSerializer subclass already expects a list; don't wrap with many=True again.
		serializer = self.get_serializer(data=request.data)
		serializer.is_valid(raise_exception=True)
		with transaction.atomic():
			result = serializer.save()  # returns dict with created/skipped
		# Broadcast affected user ids
		try:  # pragma: no cover
			created_objs = result.get('created') if isinstance(result, dict) else result
			if created_objs:
				user_ids = {getattr(inst, 'user_id', None) for inst in created_objs if getattr(inst, 'user_id', None) is not None}
				user_ids = {uid for uid in user_ids if uid is not None}
				if user_ids:
					from asgiref.sync import async_to_sync
					from permissions.consumers import broadcast_permissions_invalidation
					async_to_sync(broadcast_permissions_invalidation)(list(user_ids), source='user-template-bulk-create')
		except Exception:  # noqa: E722
			pass
		return Response(serializer.data, status=status.HTTP_201_CREATED)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def bulk_delete_user_template_permissions(request):
	"""Bulk delete user-template-permission mappings.

	Body: {"ids": [1,2,3]}
	Returns: {deleted_count: N, deleted_ids: [...], skipped: [...]}.

	Frontend already blocks revoking group‑inherited permissions (those without direct mapping IDs). This backend
	enforcement ensures only actual UserTemplatePermission IDs are processed. Any ids that don't exist or that
	do not correspond to a direct mapping are reported in 'skipped'.
	"""
	ids = request.data.get('ids')
	if not isinstance(ids, list) or not ids:
		return Response({'detail': 'Provide a non-empty list of ids.'}, status=status.HTTP_400_BAD_REQUEST)
	# Only actual direct mappings have a row; inherited (group) permissions never produce an id here.
	qs = UserTemplatePermission.objects.filter(id__in=ids)
	existing_ids = list(qs.values_list('id', flat=True))
	skipped = [i for i in ids if i not in existing_ids]
	user_ids = list(qs.values_list('user_id', flat=True))
	deleted_count = qs.count()
	if deleted_count:
		qs.delete()
	try:  # pragma: no cover
		if user_ids:
			from asgiref.sync import async_to_sync
			from permissions.consumers import broadcast_permissions_invalidation
			async_to_sync(broadcast_permissions_invalidation)(list(set(user_ids)), source='user-template-bulk-delete')
	except Exception:  # noqa: E722
		pass
	resp = {'deleted_count': deleted_count, 'deleted_ids': existing_ids, 'skipped': skipped}
	if skipped:
		resp['detail'] = 'Some provided ids were not direct user permissions (likely already removed or inherited via group).'
	return Response(resp)


__all__ += [
	'UserTemplatePermissionListCreateView',
	'UserTemplatePermissionDetailView',
	'UserTemplatePermissionBulkCreateView',
	'bulk_delete_user_template_permissions',
]

# ---------------------------------------------------------------------------
# GroupTemplatePermission Views
# ---------------------------------------------------------------------------
class GroupTemplatePermissionListCreateView(generics.ListCreateAPIView):
	permission_classes = [IsAuthenticated]
	pagination_class = BaseStandardPagination

	def get_queryset(self):
		qs = GroupTemplatePermission.objects.select_related('group', 'template_permission', 'template_permission__category').all().order_by('-created_at')
		group_id = self.request.query_params.get('group_id')
		perm_id = self.request.query_params.get('template_permission_id')
		if group_id:
			# Sanitize values like ':id:1' or ':1' to just digits; ignore if still non-numeric
			gid = str(group_id).lstrip(':')
			if gid.startswith('id:'):
				gid = gid.split('id:',1)[-1]
			if gid.isdigit():
				qs = qs.filter(group_id=int(gid))
		if perm_id:
			qs = qs.filter(template_permission_id=perm_id)
		return qs

	def get_serializer_class(self):  # pragma: no cover
		if self.request.method == 'POST':
			return GroupTemplatePermissionCreateSerializer
		return GroupTemplatePermissionListSerializer

	def create(self, request, *args, **kwargs):
		return super().create(request, *args, **kwargs)


class GroupTemplatePermissionDetailView(generics.RetrieveDestroyAPIView):
	permission_classes = [IsAuthenticated]
	queryset = GroupTemplatePermission.objects.select_related('group', 'template_permission', 'template_permission__category').all()
	serializer_class = GroupTemplatePermissionDetailSerializer

	def destroy(self, request, *args, **kwargs):
		instance = self.get_object()
		pk = instance.pk
		self.perform_destroy(instance)
		return Response({'deleted': True, 'id': pk})


class GroupTemplatePermissionBulkCreateView(generics.CreateAPIView):
	permission_classes = [IsAuthenticated]
	queryset = GroupTemplatePermission.objects.all()
	serializer_class = GroupTemplatePermissionBulkCreateSerializer

	def create(self, request, *args, **kwargs):
		# serializer_class is already a ListSerializer subclass that expects a list payload.
		# Passing many=True again causes improper nesting / validation errors like
		# "Expected a list of items but got type 'dict'." when DRF attempts to wrap it twice.
		serializer = self.get_serializer(data=request.data)
		serializer.is_valid(raise_exception=True)
		with transaction.atomic():
			instances = serializer.save()
		# Collect affected user ids (all users in the group) for websocket broadcast
		try:  # pragma: no cover - best effort
			from django.contrib.auth.models import User
			from permissions.consumers import broadcast_permissions_invalidation
			group_id = None
			if instances:
				first = instances[0]
				group_id = first.group_id
				user_ids = list(first.group.user_set.values_list('id', flat=True))
				# Async fire-and-forget: schedule via async_to_sync
				from asgiref.sync import async_to_sync
				async_to_sync(broadcast_permissions_invalidation)(user_ids, source='group-template-bulk-create', group_id=group_id)
		except Exception:  # noqa: E722
			pass
		return Response(serializer.data, status=status.HTTP_201_CREATED)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def bulk_delete_group_template_permissions(request):
	"""Bulk delete group-template-permission mappings.

	Body: {"ids": [1,2,3]}
	Returns: {deleted_count: N, deleted_ids: [...]}"""
	ids = request.data.get('ids')
	if not isinstance(ids, list) or not ids:
		return Response({'detail': 'Provide a non-empty list of ids.'}, status=status.HTTP_400_BAD_REQUEST)
	qs = GroupTemplatePermission.objects.select_related('group').filter(id__in=ids)
	# Determine affected users before delete
	group_ids = list(qs.values_list('group_id', flat=True))
	group_ids_unique = list(set(group_ids))
	# Get user ids across all affected groups
	user_ids = list(get_user_model().objects.filter(groups__id__in=group_ids_unique).values_list('id', flat=True).distinct()) if group_ids_unique else []
	existing_ids = list(qs.values_list('id', flat=True))
	deleted_count = qs.count()
	qs.delete()
	# Broadcast websocket invalidation
	try:  # pragma: no cover
		from asgiref.sync import async_to_sync
		from permissions.consumers import broadcast_permissions_invalidation
		async_to_sync(broadcast_permissions_invalidation)(user_ids, source='group-template-bulk-delete', group_id=group_ids_unique[0] if len(group_ids_unique)==1 else None)
	except Exception:  # noqa: E722
		pass
	return Response({'deleted_count': deleted_count, 'deleted_ids': existing_ids})


__all__ += [
	'GroupTemplatePermissionListCreateView',
	'GroupTemplatePermissionDetailView',
	'GroupTemplatePermissionBulkCreateView',
	'bulk_delete_group_template_permissions',
]

# ---------------------------------------------------------------------------
# OperationalTime Views
# ---------------------------------------------------------------------------

class OperationalTimeCreateView(generics.CreateAPIView):
	permission_classes = [IsAuthenticated]
	queryset = OperationalTime.objects.select_related('template_permission')
	serializer_class = OperationalTimeCreateSerializer

	def create(self, request, *args, **kwargs):
		serializer = self.get_serializer(data=request.data)
		serializer.is_valid(raise_exception=True)
		with transaction.atomic():
			instance = serializer.save()
		return Response(serializer.data, status=status.HTTP_201_CREATED)


class OperationalTimeDetailUpdateView(generics.RetrieveUpdateDestroyAPIView):
	permission_classes = [IsAuthenticated]
	queryset = OperationalTime.objects.select_related('template_permission')
	serializer_class = OperationalTimeDetailSerializer

	def get_serializer_class(self):  # pragma: no cover
		if self.request.method in ('PUT', 'PATCH'):
			return OperationalTimeUpdateSerializer
		return OperationalTimeDetailSerializer

	def destroy(self, request, *args, **kwargs):
		instance = self.get_object()
		pk = instance.pk
		self.perform_destroy(instance)
		return Response({'deleted': True, 'id': pk})


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def operational_time_by_permission(request, permission_id: int):
	"""Get operational time for a given template permission id (if exists)."""
	perm = get_object_or_404(TemplatePermission, pk=permission_id)
	ot = getattr(perm, 'operational_time', None)
	if not ot:
		return Response({'operational_time': None})
	data = OperationalTimeDetailSerializer(ot, context={'request': request}).data
	return Response(data)


__all__ += [
	'OperationalTimeCreateView',
	'OperationalTimeDetailUpdateView',
	'operational_time_by_permission',
]

