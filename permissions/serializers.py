from rest_framework import serializers
from django.db import transaction

from .models import TemplateCategory, TemplatePermission
from .models import UserTemplatePermission, GroupTemplatePermission, OperationalTime
from django.contrib.auth.models import User, Group


class TemplateCategoryChoiceSerializer(serializers.ModelSerializer):
	"""Lightweight serializer (id + label) for dropdowns."""
	label = serializers.CharField(read_only=True)
	category = serializers.CharField(source='Category', read_only=True)
	icon_class = serializers.CharField(read_only=True)

	class Meta:
		model = TemplateCategory
		fields = ['id', 'category', 'label', 'icon_class']


class TemplatePermissionMiniSerializer(serializers.ModelSerializer):
	"""Minimal nested representation for permissions under a category."""

	class Meta:
		model = TemplatePermission
		fields = ['id', 'url_name', 'label', 'icon_class']
		read_only_fields = fields


class TemplateCategoryBaseSerializer(serializers.ModelSerializer):
	"""Base serializer mapping camel-case friendly field name.

	The model field is named 'Category'; we expose it as 'category' externally.
	"""
	category = serializers.CharField(source='Category')

	class Meta:
		model = TemplateCategory
		fields = ['id', 'category', 'description', 'label', 'icon_class', 'created_at', 'updated_at']
		read_only_fields = ['id', 'label', 'created_at', 'updated_at']

	# Validation helpers -------------------------------------------------
	def validate_category(self, value: str):  # type: ignore[override]
		if not value or not value.strip():
			raise serializers.ValidationError('Category cannot be empty.')
		cleaned = value.strip()
		qs = TemplateCategory.objects.filter(Category__iexact=cleaned)
		if self.instance:
			qs = qs.exclude(pk=self.instance.pk)
		if qs.exists():
			raise serializers.ValidationError('A category with this name already exists (case-insensitive).')
		return cleaned

	def validate_description(self, value: str):  # type: ignore[override]
		if not value or not value.strip():
			raise serializers.ValidationError('Description cannot be empty.')
		cleaned = value.strip()
		qs = TemplateCategory.objects.filter(description__iexact=cleaned)
		if self.instance:
			qs = qs.exclude(pk=self.instance.pk)
		if qs.exists():
			raise serializers.ValidationError('A category with this description already exists (case-insensitive).')
		return cleaned


class TemplateCategoryDetailSerializer(TemplateCategoryBaseSerializer):
	"""Detailed serializer including permissions in the category."""
	permissions = serializers.SerializerMethodField()
	permissions_count = serializers.SerializerMethodField()

	class Meta(TemplateCategoryBaseSerializer.Meta):
		fields = TemplateCategoryBaseSerializer.Meta.fields + ['permissions', 'permissions_count']
		read_only_fields = TemplateCategoryBaseSerializer.Meta.read_only_fields + ['permissions', 'permissions_count']

	def get_permissions(self, obj):  # pragma: no cover - simple iteration
		perms = obj.template_categories.all().order_by('label')
		return TemplatePermissionMiniSerializer(perms, many=True).data

	def get_permissions_count(self, obj):  # pragma: no cover - simple count
		return obj.template_categories.count()


class TemplateCategoryListSerializer(TemplateCategoryBaseSerializer):
	"""List serializer with permissions count only."""
	permissions_count = serializers.SerializerMethodField()

	class Meta(TemplateCategoryBaseSerializer.Meta):
		fields = TemplateCategoryBaseSerializer.Meta.fields + ['permissions_count']
		read_only_fields = TemplateCategoryBaseSerializer.Meta.read_only_fields + ['permissions_count']

	def get_permissions_count(self, obj):  # pragma: no cover - trivial
		return obj.template_categories.count()


class TemplateCategoryCreateSerializer(TemplateCategoryBaseSerializer):
	"""Serializer for creating categories."""

	class Meta(TemplateCategoryBaseSerializer.Meta):
		fields = ['category', 'description', 'icon_class']

	def create(self, validated_data):
		# 'Category' key inside validated_data because of source mapping
		return TemplateCategory.objects.create(**validated_data)

	def to_representation(self, instance):
		return TemplateCategoryDetailSerializer(instance, context=self.context).data


class TemplateCategoryUpdateSerializer(TemplateCategoryBaseSerializer):
	"""Serializer for updating categories. All fields optional."""
	category = serializers.CharField(source='Category', required=False)
	description = serializers.CharField(required=False)
	icon_class = serializers.CharField(required=False)

	class Meta(TemplateCategoryBaseSerializer.Meta):
		fields = ['category', 'description', 'icon_class']

	def update(self, instance, validated_data):
		for attr, val in validated_data.items():
			setattr(instance, attr, val)
		instance.save()
		return instance

	def to_representation(self, instance):
		return TemplateCategoryDetailSerializer(instance, context=self.context).data


class TemplateCategoryBulkCreateItemSerializer(serializers.ModelSerializer):
	"""Single item inside bulk create list."""
	category = serializers.CharField(source='Category')

	class Meta:
		model = TemplateCategory
		fields = ['category', 'description', 'icon_class']

	def validate_category(self, value):  # type: ignore[override]
		base = TemplateCategoryBaseSerializer()
		base.instance = None
		return TemplateCategoryBaseSerializer.validate_category(base, value)

	def validate_description(self, value):  # type: ignore[override]
		base = TemplateCategoryBaseSerializer()
		base.instance = None
		return TemplateCategoryBaseSerializer.validate_description(base, value)


class TemplateCategoryBulkCreateSerializer(serializers.ListSerializer):
	"""Bulk creation serializer.

	Payload example:
	[
	  {"category": "users", "description": "User management", "icon_class": "fas fa-users"},
	  {"category": "reports", "description": "Reporting area", "icon_class": "fas fa-chart-bar"}
	]
	"""
	child = TemplateCategoryBulkCreateItemSerializer()

	def create(self, validated_data):
		objs = [TemplateCategory(**item) for item in validated_data]
		# Pre-clean uniqueness (case-insensitive) to give nicer aggregated error
		existing_cat = {c.Category.lower(): c.id for c in TemplateCategory.objects.all()}
		existing_desc = {c.description.lower(): c.id for c in TemplateCategory.objects.all()}
		dup_cats = []
		dup_desc = []
		seen_cats = set()
		seen_desc = set()
		for obj in objs:
			lc = obj.Category.lower()
			ld = obj.description.lower()
			if lc in existing_cat or lc in seen_cats:
				dup_cats.append(obj.Category)
			if ld in existing_desc or ld in seen_desc:
				dup_desc.append(obj.description)
			seen_cats.add(lc)
			seen_desc.add(ld)
		errs = {}
		if dup_cats:
			errs['category'] = f"Duplicate category names (existing or within payload): {sorted(set(dup_cats))}"
		if dup_desc:
			errs['description'] = f"Duplicate descriptions (existing or within payload): {sorted(set(dup_desc))}"
		if errs:
			raise serializers.ValidationError(errs)
		with transaction.atomic():
			created = TemplateCategory.objects.bulk_create(objs)
		return created

	def to_representation(self, data):
		return TemplateCategoryListSerializer(data, many=True, context=self.context).data


# Convenience aggregated export (optional)
__all__ = [
	'TemplateCategoryChoiceSerializer',
	'TemplateCategoryListSerializer',
	'TemplateCategoryDetailSerializer',
	'TemplateCategoryCreateSerializer',
	'TemplateCategoryUpdateSerializer',
	'TemplateCategoryBulkCreateSerializer',
]

# ---------------------------------------------------------------------------
# TemplatePermission Serializers
# ---------------------------------------------------------------------------

class TemplatePermissionChoiceSerializer(serializers.ModelSerializer):
	"""Lightweight choice serializer for dropdowns."""
	label = serializers.CharField(read_only=True)
	category_id = serializers.IntegerField(source='category.id', read_only=True)
	category_label = serializers.CharField(source='category.label', read_only=True)

	class Meta:
		model = TemplatePermission
		fields = ['id', 'label', 'url_name', 'category_id', 'category_label']


class TemplatePermissionBaseSerializer(serializers.ModelSerializer):
	"""Base serializer exposing category as nested read-only and category_id for writes."""
	category = TemplateCategoryChoiceSerializer(read_only=True)
	category_id = serializers.IntegerField(write_only=True, required=True, help_text='ID of the template category')

	class Meta:
		model = TemplatePermission
		fields = [
			'id', 'url_name', 'label', 'category', 'category_id', 'icon_class',
			'created_at', 'updated_at'
		]
		read_only_fields = ['id', 'category', 'created_at', 'updated_at']

	# ---------------------------- Validation ----------------------------
	def validate_url_name(self, value: str):  # type: ignore[override]
		if not value or not value.strip():
			raise serializers.ValidationError('url_name cannot be empty.')
		cleaned = value.strip()
		qs = TemplatePermission.objects.filter(url_name__iexact=cleaned)
		if self.instance:
			qs = qs.exclude(pk=self.instance.pk)
		if qs.exists():
			raise serializers.ValidationError('A permission with this url_name already exists (case-insensitive).')
		return cleaned

	def validate_label(self, value: str):  # type: ignore[override]
		if not value or not value.strip():
			raise serializers.ValidationError('label cannot be empty.')
		cleaned = value.strip().capitalize()
		qs = TemplatePermission.objects.filter(label__iexact=cleaned)
		if self.instance:
			qs = qs.exclude(pk=self.instance.pk)
		if qs.exists():
			raise serializers.ValidationError('A permission with this label already exists (case-insensitive).')
		return cleaned

	def validate_category_id(self, value: int):  # type: ignore[override]
		if not TemplateCategory.objects.filter(id=value).exists():
			raise serializers.ValidationError('TemplateCategory with this id does not exist.')
		return value

	def _pop_and_assign_category(self, attrs):
		cid = attrs.pop('category_id')
		attrs['category'] = TemplateCategory.objects.get(id=cid)
		return attrs

	def create(self, validated_data):
		validated_data = self._pop_and_assign_category(validated_data)
		return super().create(validated_data)

	def update(self, instance, validated_data):
		if 'category_id' in validated_data:
			validated_data = self._pop_and_assign_category(validated_data)
		return super().update(instance, validated_data)


class TemplatePermissionListSerializer(TemplatePermissionBaseSerializer):
	"""List serializer without extra relations beyond category."""
	pass


class TemplatePermissionDetailSerializer(TemplatePermissionBaseSerializer):
	"""Detailed serializer (ready for extension e.g. operational times)."""
	operational_time = serializers.SerializerMethodField()

	class Meta(TemplatePermissionBaseSerializer.Meta):
		fields = TemplatePermissionBaseSerializer.Meta.fields + ['operational_time']
		read_only_fields = TemplatePermissionBaseSerializer.Meta.read_only_fields + ['operational_time']

	def get_operational_time(self, obj):  # pragma: no cover - simple conditional
		ot = getattr(obj, 'operational_time', None)
		if not ot:
			return None
		return OperationalTimeDetailSerializer(ot, context=self.context).data


class TemplatePermissionCreateSerializer(TemplatePermissionBaseSerializer):
	"""Serializer for creating template permissions."""
	class Meta(TemplatePermissionBaseSerializer.Meta):
		fields = ['url_name', 'label', 'category_id', 'icon_class']

	def to_representation(self, instance):
		return TemplatePermissionDetailSerializer(instance, context=self.context).data


class TemplatePermissionUpdateSerializer(TemplatePermissionBaseSerializer):
	"""Serializer for updating template permissions (partial)."""
	url_name = serializers.CharField(required=False)
	label = serializers.CharField(required=False)
	category_id = serializers.IntegerField(write_only=True, required=False)
	icon_class = serializers.CharField(required=False)

	class Meta(TemplatePermissionBaseSerializer.Meta):
		fields = ['url_name', 'label', 'category_id', 'icon_class']

	def to_representation(self, instance):
		return TemplatePermissionDetailSerializer(instance, context=self.context).data


class TemplatePermissionBulkCreateItemSerializer(serializers.ModelSerializer):
	category_id = serializers.IntegerField(write_only=True)

	class Meta:
		model = TemplatePermission
		fields = ['url_name', 'label', 'category_id', 'icon_class']

	def validate(self, attrs):
		# Use base serializer logic for each field
		base = TemplatePermissionBaseSerializer()
		base.instance = None
		attrs['url_name'] = base.validate_url_name(attrs['url_name'])
		attrs['label'] = base.validate_label(attrs['label'])
		base.validate_category_id(attrs['category_id'])
		return attrs


class TemplatePermissionBulkCreateSerializer(serializers.ListSerializer):
	"""Bulk creation list serializer.

	Payload example:
	[
	  {"url_name": "accounts:profile", "label": "Profile", "category_id": 1, "icon_class": "fas fa-id-badge"},
	  {"url_name": "accounts:roles", "label": "Roles", "category_id": 1, "icon_class": "fas fa-user-shield"}
	]
	"""
	child = TemplatePermissionBulkCreateItemSerializer()

	def create(self, validated_data):
		# Pre-fetch categories to reduce queries
		category_ids = {item['category_id'] for item in validated_data}
		cat_map = {c.id: c for c in TemplateCategory.objects.filter(id__in=category_ids)}

		missing = [cid for cid in category_ids if cid not in cat_map]
		if missing:
			raise serializers.ValidationError({'category_id': f'Invalid category ids: {missing}'})

		objs = []
		# Collect existing for duplication check (case-insensitive)
		existing_urls = set(
			TemplatePermission.objects.filter(url_name__in=[i['url_name'] for i in validated_data])
			.values_list('url_name', flat=True)
		)
		existing_labels = set(
			TemplatePermission.objects.filter(label__in=[i['label'].capitalize() for i in validated_data])
			.values_list('label', flat=True)
		)
		dup_urls = []
		dup_labels = []
		seen_urls = set()
		seen_labels = set()
		for item in validated_data:
			u = item['url_name']
			l = item['label'].capitalize()
			if u in existing_urls or u.lower() in seen_urls:
				dup_urls.append(u)
			if l in existing_labels or l.lower() in seen_labels:
				dup_labels.append(l)
			seen_urls.add(u.lower())
			seen_labels.add(l.lower())
			objs.append(TemplatePermission(
				url_name=u,
				label=l,
				category=cat_map[item['category_id']],
				icon_class=item.get('icon_class') or 'fas fa-users'
			))
		errs = {}
		if dup_urls:
			errs['url_name'] = f'Duplicate url_name(s) (existing or within payload): {sorted(set(dup_urls))}'
		if dup_labels:
			errs['label'] = f'Duplicate label(s) (existing or within payload): {sorted(set(dup_labels))}'
		if errs:
			raise serializers.ValidationError(errs)
		created = TemplatePermission.objects.bulk_create(objs)
		return created

	def to_representation(self, data):
		return TemplatePermissionListSerializer(data, many=True, context=self.context).data


# Extend __all__ with permission serializers
__all__ += [
	'TemplatePermissionChoiceSerializer',
	'TemplatePermissionListSerializer',
	'TemplatePermissionDetailSerializer',
	'TemplatePermissionCreateSerializer',
	'TemplatePermissionUpdateSerializer',
	'TemplatePermissionBulkCreateSerializer',
]

# ---------------------------------------------------------------------------
# UserTemplatePermission Serializers
# ---------------------------------------------------------------------------

class _SimpleUserSerializer(serializers.ModelSerializer):  # internal lightweight
	full_name = serializers.SerializerMethodField()

	class Meta:
		model = User
		fields = ['id', 'username', 'email', 'first_name', 'last_name', 'full_name']

	def get_full_name(self, obj):  # pragma: no cover - trivial
		return (f"{obj.first_name} {obj.last_name}".strip()) or obj.username


class UserTemplatePermissionBaseSerializer(serializers.ModelSerializer):
	user = _SimpleUserSerializer(read_only=True)
	template_permission = TemplatePermissionDetailSerializer(read_only=True)
	user_id = serializers.IntegerField(write_only=True, required=True)
	template_permission_id = serializers.IntegerField(write_only=True, required=True)

	class Meta:
		model = UserTemplatePermission
		fields = [
			'id', 'user', 'template_permission', 'user_id', 'template_permission_id',
			'created_at', 'updated_at'
		]
		read_only_fields = ['id', 'user', 'template_permission', 'created_at', 'updated_at']

	# ---------------- Validation helpers ----------------
	def validate_user_id(self, value):  # type: ignore[override]
		if not User.objects.filter(id=value).exists():
			raise serializers.ValidationError('User with this id does not exist.')
		return value

	def validate_template_permission_id(self, value):  # type: ignore[override]
		if not TemplatePermission.objects.filter(id=value).exists():
			raise serializers.ValidationError('TemplatePermission with this id does not exist.')
		return value

	def validate(self, attrs):
		user_id = attrs.get('user_id')
		perm_id = attrs.get('template_permission_id')
		if user_id and perm_id:
			exists = UserTemplatePermission.objects.filter(user_id=user_id, template_permission_id=perm_id)
			if self.instance:
				exists = exists.exclude(pk=self.instance.pk)
			if exists.exists():
				raise serializers.ValidationError('This user already has that template permission.')
		return attrs

	def _assign_fk(self, validated_data):
		validated_data['user'] = User.objects.get(id=validated_data.pop('user_id'))
		validated_data['template_permission'] = TemplatePermission.objects.get(id=validated_data.pop('template_permission_id'))
		return validated_data

	def create(self, validated_data):
		validated_data = self._assign_fk(validated_data)
		return super().create(validated_data)


class UserTemplatePermissionListSerializer(UserTemplatePermissionBaseSerializer):
	pass


class UserTemplatePermissionDetailSerializer(UserTemplatePermissionBaseSerializer):
	pass


class UserTemplatePermissionCreateSerializer(UserTemplatePermissionBaseSerializer):
	class Meta(UserTemplatePermissionBaseSerializer.Meta):
		fields = ['user_id', 'template_permission_id']

	def to_representation(self, instance):
		return UserTemplatePermissionDetailSerializer(instance, context=self.context).data


class UserTemplatePermissionBulkCreateItemSerializer(serializers.Serializer):
	user_id = serializers.IntegerField()
	template_permission_id = serializers.IntegerField()

	def validate(self, attrs):
		# Reuse base checks
		base = UserTemplatePermissionBaseSerializer()
		base.validate_user_id(attrs['user_id'])
		base.validate_template_permission_id(attrs['template_permission_id'])
		if UserTemplatePermission.objects.filter(user_id=attrs['user_id'], template_permission_id=attrs['template_permission_id']).exists():
			raise serializers.ValidationError('Mapping already exists.')
		return attrs


class UserTemplatePermissionBulkCreateSerializer(serializers.ListSerializer):
	"""Bulk assign template permissions to users.

	Payload example:
	[
	  {"user_id": 5, "template_permission_id": 12},
	  {"user_id": 5, "template_permission_id": 13}
	]
	"""
	child = UserTemplatePermissionBulkCreateItemSerializer()

	def create(self, validated_data):
		# Group fetch to reduce queries
		user_ids = {item['user_id'] for item in validated_data}
		perm_ids = {item['template_permission_id'] for item in validated_data}
		users = {u.id: u for u in User.objects.filter(id__in=user_ids)}
		perms = {p.id: p for p in TemplatePermission.objects.filter(id__in=perm_ids)}

		missing_users = [uid for uid in user_ids if uid not in users]
		missing_perms = [pid for pid in perm_ids if pid not in perms]
		if missing_users or missing_perms:
			errs = {}
			if missing_users:
				errs['user_id'] = f'Missing users: {missing_users}'
			if missing_perms:
				errs['template_permission_id'] = f'Missing template permissions: {missing_perms}'
			raise serializers.ValidationError(errs)

		# Detect duplicates inside payload (same user-perm repeated)
		seen = set()
		dup_pairs = []
		for item in validated_data:
			key = (item['user_id'], item['template_permission_id'])
			if key in seen:
				dup_pairs.append(key)
			seen.add(key)
		if dup_pairs:
			raise serializers.ValidationError({'duplicate_pairs': f'Duplicate entries in payload: {dup_pairs}'})

		# Filter out already existing mappings gracefully
		existing = set(UserTemplatePermission.objects.filter(
			user_id__in=user_ids, template_permission_id__in=perm_ids
		).values_list('user_id', 'template_permission_id'))

		objs = []
		skipped = []
		for item in validated_data:
			key = (item['user_id'], item['template_permission_id'])
			if key in existing:
				skipped.append(key)
				continue
			objs.append(UserTemplatePermission(
				user=users[item['user_id']],
				template_permission=perms[item['template_permission_id']]
			))
		created = UserTemplatePermission.objects.bulk_create(objs)
		# Represent created objects
		return {'created': created, 'created_count': len(created), 'skipped': skipped, 'requested': len(validated_data)}

	def to_representation(self, result):
		created = result['created']
		data = UserTemplatePermissionListSerializer(created, many=True, context=self.context).data
		return {
			'created': data,
			'created_count': result['created_count'],
			'skipped': result['skipped'],
			'requested': result['requested'],
		}

__all__ += [
	'UserTemplatePermissionListSerializer',
	'UserTemplatePermissionDetailSerializer',
	'UserTemplatePermissionCreateSerializer',
	'UserTemplatePermissionBulkCreateSerializer',
]

# ---------------------------------------------------------------------------
# GroupTemplatePermission Serializers
# ---------------------------------------------------------------------------

class _SimpleGroupSerializer(serializers.ModelSerializer):  # lightweight group rep
	class Meta:
		model = Group
		fields = ['id', 'name']


class GroupTemplatePermissionBaseSerializer(serializers.ModelSerializer):
	group = _SimpleGroupSerializer(read_only=True)
	template_permission = TemplatePermissionDetailSerializer(read_only=True)
	group_id = serializers.IntegerField(write_only=True, required=True)
	template_permission_id = serializers.IntegerField(write_only=True, required=True)

	class Meta:
		model = GroupTemplatePermission
		fields = [
			'id', 'group', 'template_permission', 'group_id', 'template_permission_id',
			'created_at', 'updated_at'
		]
		read_only_fields = ['id', 'group', 'template_permission', 'created_at', 'updated_at']

	# Validation helpers
	def validate_group_id(self, value):  # type: ignore[override]
		if not Group.objects.filter(id=value).exists():
			raise serializers.ValidationError('Group with this id does not exist.')
		return value

	def validate_template_permission_id(self, value):  # type: ignore[override]
		if not TemplatePermission.objects.filter(id=value).exists():
			raise serializers.ValidationError('TemplatePermission with this id does not exist.')
		return value

	def validate(self, attrs):
		group_id = attrs.get('group_id')
		perm_id = attrs.get('template_permission_id')
		if group_id and perm_id:
			qs = GroupTemplatePermission.objects.filter(group_id=group_id, template_permission_id=perm_id)
			if self.instance:
				qs = qs.exclude(pk=self.instance.pk)
			if qs.exists():
				raise serializers.ValidationError('This group already has that template permission.')
		return attrs

	def _assign_fk(self, validated_data):
		validated_data['group'] = Group.objects.get(id=validated_data.pop('group_id'))
		validated_data['template_permission'] = TemplatePermission.objects.get(id=validated_data.pop('template_permission_id'))
		return validated_data

	def create(self, validated_data):
		validated_data = self._assign_fk(validated_data)
		return super().create(validated_data)


class GroupTemplatePermissionListSerializer(GroupTemplatePermissionBaseSerializer):
	pass


class GroupTemplatePermissionDetailSerializer(GroupTemplatePermissionBaseSerializer):
	pass


class GroupTemplatePermissionCreateSerializer(GroupTemplatePermissionBaseSerializer):
	class Meta(GroupTemplatePermissionBaseSerializer.Meta):
		fields = ['group_id', 'template_permission_id']

	def to_representation(self, instance):
		return GroupTemplatePermissionDetailSerializer(instance, context=self.context).data


class GroupTemplatePermissionBulkCreateItemSerializer(serializers.Serializer):
	group_id = serializers.IntegerField()
	template_permission_id = serializers.IntegerField()

	def validate(self, attrs):
		base = GroupTemplatePermissionBaseSerializer()
		base.validate_group_id(attrs['group_id'])
		base.validate_template_permission_id(attrs['template_permission_id'])
		if GroupTemplatePermission.objects.filter(group_id=attrs['group_id'], template_permission_id=attrs['template_permission_id']).exists():
			raise serializers.ValidationError('Mapping already exists.')
		return attrs


class GroupTemplatePermissionBulkCreateSerializer(serializers.ListSerializer):
	"""Bulk assign template permissions to groups.

	Payload example:
	[
	  {"group_id": 2, "template_permission_id": 12},
	  {"group_id": 2, "template_permission_id": 13}
	]
	"""
	child = GroupTemplatePermissionBulkCreateItemSerializer()

	def create(self, validated_data):
		group_ids = {item['group_id'] for item in validated_data}
		perm_ids = {item['template_permission_id'] for item in validated_data}
		groups = {g.id: g for g in Group.objects.filter(id__in=group_ids)}
		perms = {p.id: p for p in TemplatePermission.objects.filter(id__in=perm_ids)}

		missing_groups = [gid for gid in group_ids if gid not in groups]
		missing_perms = [pid for pid in perm_ids if pid not in perms]
		if missing_groups or missing_perms:
			errs = {}
			if missing_groups:
				errs['group_id'] = f'Missing groups: {missing_groups}'
			if missing_perms:
				errs['template_permission_id'] = f'Missing template permissions: {missing_perms}'
			raise serializers.ValidationError(errs)

		# Detect duplicates inside payload
		seen = set()
		dup_pairs = []
		for item in validated_data:
			key = (item['group_id'], item['template_permission_id'])
			if key in seen:
				dup_pairs.append(key)
			seen.add(key)
		if dup_pairs:
			raise serializers.ValidationError({'duplicate_pairs': f'Duplicate entries in payload: {dup_pairs}'})

		existing = set(GroupTemplatePermission.objects.filter(
			group_id__in=group_ids, template_permission_id__in=perm_ids
		).values_list('group_id', 'template_permission_id'))

		objs = []
		skipped = []
		for item in validated_data:
			key = (item['group_id'], item['template_permission_id'])
			if key in existing:
				skipped.append(key)
				continue
			objs.append(GroupTemplatePermission(
				group=groups[item['group_id']],
				template_permission=perms[item['template_permission_id']]
			))
		created = GroupTemplatePermission.objects.bulk_create(objs)
		return {'created': created, 'created_count': len(created), 'skipped': skipped, 'requested': len(validated_data)}

	def to_representation(self, result):
		created = result['created']
		data = GroupTemplatePermissionListSerializer(created, many=True, context=self.context).data
		return {
			'created': data,
			'created_count': result['created_count'],
			'skipped': result['skipped'],
			'requested': result['requested'],
		}

__all__ += [
	'GroupTemplatePermissionListSerializer',
	'GroupTemplatePermissionDetailSerializer',
	'GroupTemplatePermissionCreateSerializer',
	'GroupTemplatePermissionBulkCreateSerializer',
]

# ---------------------------------------------------------------------------
# OperationalTime Serializers
# ---------------------------------------------------------------------------

class OperationalTimeBaseSerializer(serializers.ModelSerializer):
	template_permission = TemplatePermissionDetailSerializer(read_only=True)
	template_permission_id = serializers.IntegerField(write_only=True, required=True)

	class Meta:
		model = OperationalTime
		fields = [
			'id', 'template_permission', 'template_permission_id',
			'start_time', 'end_time', 'is_active',
			'created_by', 'updated_by', 'created_at', 'updated_at'
		]
		read_only_fields = [
			'id', 'template_permission', 'created_by', 'updated_by', 'created_at', 'updated_at'
		]

	def validate_template_permission_id(self, value):  # type: ignore[override]
		if not TemplatePermission.objects.filter(id=value).exists():
			raise serializers.ValidationError('TemplatePermission with this id does not exist.')
		# On create, ensure no existing operational time
		if self.instance is None and OperationalTime.objects.filter(template_permission_id=value).exists():
			raise serializers.ValidationError('Operational time already defined for this permission.')
		return value

	def validate(self, attrs):
		start = attrs.get('start_time') if 'start_time' in attrs else getattr(self.instance, 'start_time', None)
		end = attrs.get('end_time') if 'end_time' in attrs else getattr(self.instance, 'end_time', None)
		if start and end and start >= end:
			raise serializers.ValidationError('start_time must be earlier than end_time.')
		return attrs

	def _assign_fk(self, validated_data):
		perm_id = validated_data.pop('template_permission_id')
		validated_data['template_permission'] = TemplatePermission.objects.get(id=perm_id)
		return validated_data

	def create(self, validated_data):
		request = self.context.get('request')
		validated_data = self._assign_fk(validated_data)
		if request and hasattr(request, 'user') and request.user.is_authenticated:
			validated_data['created_by'] = request.user
		return super().create(validated_data)

	def update(self, instance, validated_data):
		request = self.context.get('request')
		if 'template_permission_id' in validated_data:
			validated_data = self._assign_fk(validated_data)
		if request and hasattr(request, 'user') and request.user.is_authenticated:
			validated_data['updated_by'] = request.user
		return super().update(instance, validated_data)


class OperationalTimeDetailSerializer(OperationalTimeBaseSerializer):
	pass


class OperationalTimeCreateSerializer(OperationalTimeBaseSerializer):
	class Meta(OperationalTimeBaseSerializer.Meta):
		fields = ['template_permission_id', 'start_time', 'end_time', 'is_active']

	def to_representation(self, instance):
		return OperationalTimeDetailSerializer(instance, context=self.context).data


class OperationalTimeUpdateSerializer(OperationalTimeBaseSerializer):
	start_time = serializers.TimeField(required=False)
	end_time = serializers.TimeField(required=False)
	is_active = serializers.BooleanField(required=False)
	template_permission_id = serializers.IntegerField(write_only=True, required=False)

	class Meta(OperationalTimeBaseSerializer.Meta):
		fields = ['template_permission_id', 'start_time', 'end_time', 'is_active']

	def to_representation(self, instance):
		return OperationalTimeDetailSerializer(instance, context=self.context).data


__all__ += [
	'OperationalTimeDetailSerializer',
	'OperationalTimeCreateSerializer',
	'OperationalTimeUpdateSerializer',
]

