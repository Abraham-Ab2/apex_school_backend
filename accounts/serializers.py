from rest_framework import serializers


class AuditEntrySerializer(serializers.Serializer):
    """Serializer for client-ingested audit entries.

    Accepts both camelCase and snake_case for common fields.
    Only performs light validation; sensitive keys are filtered server-side.
    """
    id = serializers.CharField(required=False, allow_blank=True, max_length=128)
    timestamp = serializers.DateTimeField(required=False)
    actionType = serializers.CharField(required=False, allow_blank=True, max_length=128)
    action_type = serializers.CharField(required=False, allow_blank=True, max_length=128)
    username = serializers.CharField(required=False, allow_blank=True, max_length=150)
    userId = serializers.IntegerField(required=False)
    user_id = serializers.IntegerField(required=False)
    severity = serializers.ChoiceField(choices=['low', 'medium', 'high', 'LOW', 'MEDIUM', 'HIGH'], required=False)
    category = serializers.CharField(required=False, allow_blank=True, max_length=64)
    description = serializers.CharField(required=False, allow_blank=True, max_length=1000)
    changes = serializers.JSONField(required=False)
    actionPayload = serializers.JSONField(required=False)
    userAgent = serializers.CharField(required=False, allow_blank=True, max_length=1000)

from django.contrib.auth.models import User
from django.contrib.auth.tokens import default_token_generator
from django.utils.http import urlsafe_base64_encode
from django.utils.encoding import force_bytes
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.conf import settings
from .models import Roles, Profile
from .utils import assign_user_role_group, singularize_group_name, generate_role_abbr
from django.db import transaction


class RolesSerializer(serializers.ModelSerializer):
    """Serializer for the Roles model."""
    
    class Meta:
        model = Roles
        fields = ['id', 'role', 'role_abbr', 'created_at', 'updated_at']
        read_only_fields = ['id', 'created_at', 'updated_at']
    
    def validate_role(self, value):
        """Validate role field."""
        if not value or not value.strip():
            raise serializers.ValidationError("Role name cannot be empty.")
        return value.strip()
    
    def validate_role_abbr(self, value):
        """Validate role abbreviation field."""
        if not value or not value.strip():
            raise serializers.ValidationError("Role abbreviation cannot be empty.")
        return value.strip()


class RoleListSerializer(serializers.ModelSerializer):
    """Lightweight serializer for listing roles including audit basics."""
    created_by = serializers.SerializerMethodField()

    class Meta:
        model = Roles
        fields = ['id', 'role', 'role_abbr', 'created_at', 'created_by']
        read_only_fields = ['created_at', 'created_by']

    def get_created_by(self, obj):  # pragma: no cover - trivial mapping
        u = getattr(obj, 'created_by', None)
        if not u:
            return None
        return {
            'id': u.id,
            'username': u.username,
            'first_name': u.first_name,
            'last_name': u.last_name,
            'email': u.email,
        }


class RoleChoiceSerializer(serializers.ModelSerializer):
    """Serializer for dropdown / selection use (id + display label)."""
    label = serializers.CharField(source='role', read_only=True)

    class Meta:
        model = Roles
        fields = ['id', 'label', 'role_abbr']


class RoleDetailSerializer(serializers.ModelSerializer):
    """Detailed role serializer including statistics."""
    profiles_count = serializers.SerializerMethodField()
    created_by = serializers.SerializerMethodField()

    class Meta:
        model = Roles
        fields = ['id', 'role', 'role_abbr', 'profiles_count', 'created_at', 'updated_at', 'created_by']
        read_only_fields = ['id', 'profiles_count', 'created_at', 'updated_at', 'created_by']

    def get_profiles_count(self, obj):  # pragma: no cover - trivial
        return obj.profiles.count()

    def get_created_by(self, obj):  # pragma: no cover - trivial mapping
        u = getattr(obj, 'created_by', None)
        if not u:
            return None
        return {
            'id': u.id,
            'username': u.username,
            'first_name': u.first_name,
            'last_name': u.last_name,
            'email': u.email,
        }


class RoleCreateSerializer(serializers.ModelSerializer):
    """Serializer for creating a role (separate to allow different validation / write-only behaviors)."""

    class Meta:
        model = Roles
        fields = ['role', 'role_abbr']

    def create(self, validated_data):
        user = None
        request = self.context.get('request') if hasattr(self, 'context') else None
        if request and hasattr(request, 'user') and request.user and request.user.is_authenticated:
            user = request.user
        return Roles.objects.create(created_by=user, **validated_data)

    def to_representation(self, instance):
        return RoleDetailSerializer(instance).data


class RoleUpdateSerializer(serializers.ModelSerializer):
    """Serializer for updating a role (role & abbreviation)."""

    class Meta:
        model = Roles
        fields = ['role', 'role_abbr']

    def update(self, instance, validated_data):
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        instance.save()
        return instance

    def to_representation(self, instance):
        return RoleDetailSerializer(instance).data


class RoleBulkCreateItemSerializer(serializers.ModelSerializer):
    """Single role item used inside bulk create list."""
    class Meta:
        model = Roles
        fields = ['role', 'role_abbr']


class RoleBulkCreateSerializer(serializers.ListSerializer):
    """Serializer for bulk creation of roles.

    Example payload:
    [
        {"role": "Manager", "role_abbr": "M.G.R."},
        {"role": "Cashier", "role_abbr": "C.S.R."}
    ]
    """
    child = RoleBulkCreateItemSerializer()

    def create(self, validated_data):
        # Use bulk_create for efficiency; rely on model validation.
        objects = [Roles(**item) for item in validated_data]
        # Validate each (calls full_clean via save if we saved individually).
        # Instead call full_clean manually pre bulk.
        for obj in objects:
            obj.full_clean()
        created = Roles.objects.bulk_create(objects)
        return created

    def to_representation(self, data):
        # data is a list of Role instances
        return RoleListSerializer(data, many=True).data


class UserBasicSerializer(serializers.ModelSerializer):
    """Basic user serializer for nested representation."""
    full_name = serializers.SerializerMethodField()
    is_superuser = serializers.BooleanField(read_only=True)
    is_staff = serializers.BooleanField(read_only=True)
    
    class Meta:
        model = User
        fields = ['id', 'username', 'email', 'first_name', 'last_name', 'full_name', 'is_superuser', 'is_staff']
        read_only_fields = ['id', 'username', 'email', 'first_name', 'last_name', 'is_superuser', 'is_staff']
    
    def get_full_name(self, obj):
        """Get user's full name."""
        return f"{obj.first_name} {obj.last_name}".strip() or obj.username


class ProfileSerializer(serializers.ModelSerializer):
    """Serializer for the Profile model."""
    user = UserBasicSerializer(read_only=True)
    role = RolesSerializer(read_only=True)
    role_id = serializers.IntegerField(write_only=True, help_text="ID of the role to assign")
    created_by = UserBasicSerializer(read_only=True)
    updated_by = UserBasicSerializer(read_only=True)
    has_custom_picture = serializers.ReadOnlyField()
    age = serializers.SerializerMethodField()
    must_change_password = serializers.BooleanField(read_only=True)
    
    # User fields for updating
    username = serializers.CharField(write_only=True, required=False)
    email = serializers.EmailField(write_only=True, required=False)
    first_name = serializers.CharField(write_only=True, required=False, allow_blank=True)
    last_name = serializers.CharField(write_only=True, required=False, allow_blank=True)
    
    class Meta:
        model = Profile
        fields = [
            'id', 'user', 'role', 'role_id', 'bio', 'nin_number', 
            'phone1', 'phone2', 'address', 'date_of_birth', 'age',
            'profile_pic', 'status', 'has_custom_picture', 'must_change_password',
            'created_by', 'updated_by', 'created_at', 'updated_at',
            # User fields for updates
            'username', 'email', 'first_name', 'last_name'
        ]
        read_only_fields = [
            'id', 'user', 'role', 'has_custom_picture', 
            'created_by', 'updated_by', 'created_at', 'updated_at'
        ]
    
    def get_age(self, obj):
        """Calculate age from date of birth."""
        if obj.date_of_birth:
            from datetime import date
            today = date.today()
            return today.year - obj.date_of_birth.year - (
                (today.month, today.day) < (obj.date_of_birth.month, obj.date_of_birth.day)
            )
        return None
    
    def validate_role_id(self, value):
        """Validate that the role exists."""
        try:
            Roles.objects.get(id=value)
        except Roles.DoesNotExist:
            raise serializers.ValidationError("Role with this ID does not exist.")
        return value
    
    def validate_username(self, value):
        """Validate username uniqueness during updates."""
        if self.instance and self.instance.user.username != value:
            if User.objects.filter(username=value).exists():
                raise serializers.ValidationError("A user with this username already exists.")
        return value
    
    def validate_email(self, value):
        """Validate email uniqueness during updates."""
        if self.instance and self.instance.user.email != value:
            if User.objects.filter(email=value).exists():
                raise serializers.ValidationError("A user with this email already exists.")
        return value
    
    def validate_nin_number(self, value):
        """Validate NIN number format."""
        if value and len(value.strip()) not in [14, 15]:
            raise serializers.ValidationError("NIN number must be 14 or 15 characters long.")
        return value.strip() if value else value
    
    def validate_status(self, value):
        """Validate status field."""
        valid_statuses = ['active', 'suspended']
        if value not in valid_statuses:
            raise serializers.ValidationError(f"Status must be one of: {', '.join(valid_statuses)}")
        return value
    
    def create(self, validated_data):
        """Create a new profile instance."""
        role_id = validated_data.pop('role_id')
        role = Roles.objects.get(id=role_id)
        
        # Set the role and created_by fields
        validated_data['role'] = role
        validated_data['created_by'] = self.context['request'].user
        
        return super().create(validated_data)
    
    def update(self, instance, validated_data):
        """Update an existing profile instance."""
        # Extract user fields
        user_fields = {}
        for field in ['username', 'email', 'first_name', 'last_name']:
            if field in validated_data:
                user_fields[field] = validated_data.pop(field)
        
        # Update user fields if any were provided
        if user_fields:
            for field, value in user_fields.items():
                setattr(instance.user, field, value)
            instance.user.save()
        
        # Handle role update
        if 'role_id' in validated_data:
            role_id = validated_data.pop('role_id')
            role = Roles.objects.get(id=role_id)
            validated_data['role'] = role
        
        # Set updated_by field
        validated_data['updated_by'] = self.context['request'].user
        
        return super().update(instance, validated_data)


class ProfileCreateSerializer(serializers.ModelSerializer):
    """Serializer for creating a new profile with user."""
    username = serializers.CharField(write_only=True)
    email = serializers.EmailField(write_only=True)
    first_name = serializers.CharField(write_only=True, required=False, allow_blank=True)
    last_name = serializers.CharField(write_only=True, required=False, allow_blank=True)
    password = serializers.CharField(write_only=True, min_length=8)
    role_id = serializers.IntegerField(write_only=True)
    
    class Meta:
        model = Profile
        fields = [
            'username', 'email', 'first_name', 'last_name', 'password',
            'role_id', 'bio', 'nin_number', 'phone1', 'phone2', 
            'address', 'date_of_birth', 'profile_pic', 'status'
        ]
    
    def to_representation(self, instance):
        """Return profile data with nested user and role information."""
        # Use ProfileSerializer to get the full representation
        return ProfileSerializer(instance, context=self.context).data
    
    def validate_username(self, value):
        """Validate username uniqueness."""
        if User.objects.filter(username=value).exists():
            raise serializers.ValidationError("A user with this username already exists.")
        return value
    
    def validate_email(self, value):
        """Validate email uniqueness."""
        if User.objects.filter(email=value).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return value
    
    def validate_role_id(self, value):
        """Validate that the role exists."""
        try:
            Roles.objects.get(id=value)
        except Roles.DoesNotExist:
            raise serializers.ValidationError("Role with this ID does not exist.")
        return value
    
    def create(self, validated_data):
        """Create a new user and profile."""
        # Use a transaction so a partially created user doesn't remain if profile fails
        with transaction.atomic():
            # Extract user data
            username = validated_data.pop('username')
            email = validated_data.pop('email')
            first_name = validated_data.pop('first_name', '')
            last_name = validated_data.pop('last_name', '')
            password = validated_data.pop('password')
            role_id = validated_data.pop('role_id')

            # Manually construct user so we can set the skip flag BEFORE save (signals fire after save)
            user = User(
                username=username,
                email=email,
                first_name=first_name,
                last_name=last_name,
            )
            # Flag consumed by accounts.signals.create_user_profile to avoid auto profile creation
            user._skip_profile_creation = True  # type: ignore[attr-defined]
            user.set_password(password)
            user.save()

            # Create profile explicitly
            role = Roles.objects.get(id=role_id)
            validated_data['user'] = user
            validated_data['role'] = role
            validated_data['created_by'] = self.context['request'].user

            profile = Profile.objects.create(**validated_data)
            # Explicitly assign group (signal should also run, but this guarantees on initial creation)
            assign_user_role_group(profile)
            return profile


class ProfileListSerializer(serializers.ModelSerializer):
    """Lightweight serializer for listing profiles."""
    user = UserBasicSerializer(read_only=True)
    role = RolesSerializer(read_only=True)
    role_name = serializers.CharField(source='role.role', read_only=True)
    role_abbr = serializers.CharField(source='role.role_abbr', read_only=True)
    
    class Meta:
        model = Profile
        fields = [
            'id', 'user', 'role', 'role_name', 'role_abbr', 'phone1', 
            'profile_pic', 'status', 'created_at', 'updated_at'
        ]


class PasswordResetRequestSerializer(serializers.Serializer):
    """Serializer for password reset request."""
    email = serializers.EmailField()

    def validate_email(self, value):
        """Validate that a user with this email exists."""
        try:
            User.objects.get(email=value)
        except User.DoesNotExist:
            raise serializers.ValidationError("No user found with this email address.")
        return value

    def save(self):
        """Send password reset email."""
        email = self.validated_data['email']
        user = User.objects.get(email=email)
        
        # Generate token and uid
        token = default_token_generator.make_token(user)
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        
        # Create reset link
        reset_link = f"{settings.FRONTEND_URL}/reset-password/{uid}/{token}/"
        
        # Send email
        subject = 'Password Reset Request'
        full_name = f"{user.first_name} {user.last_name}".strip()
        display_name = full_name if full_name else user.username
        message = f"""
    Hello {display_name},

    You have requested to reset your password for your account of Apex School System System.

    Click the link below to reset your password:
    {reset_link}

    If you didn't request this password reset, please ignore this email.

    This link will expire in 24 hours for security reasons.

    Best regards,
    Optimus Technologies
        """
        
        send_mail(
            subject,
            message,
            settings.DEFAULT_FROM_EMAIL,
            [email],
            fail_silently=False,
        )


class PasswordResetConfirmSerializer(serializers.Serializer):
    """Serializer for password reset confirmation."""
    new_password = serializers.CharField(min_length=8, write_only=True)
    confirm_password = serializers.CharField(write_only=True)

    def validate(self, data):
        """Validate that passwords match."""
        if data['new_password'] != data['confirm_password']:
            raise serializers.ValidationError("Passwords do not match.")
        return data

    def save(self, user):
        """Set the new password for the user."""
        password = self.validated_data['new_password']
        user.set_password(password)
        user.save()
        return user


class ChangePasswordSerializer(serializers.Serializer):
    """Serializer for authenticated user password change."""
    old_password = serializers.CharField(write_only=True)
    new_password = serializers.CharField(min_length=8, write_only=True)
    confirm_password = serializers.CharField(write_only=True)

    def validate(self, data):
        user = self.context['request'].user
        if not user.check_password(data.get('old_password')):
            raise serializers.ValidationError({'old_password': 'Current password is incorrect'})
        if data['new_password'] != data['confirm_password']:
            raise serializers.ValidationError({'confirm_password': 'Passwords do not match'})
        if data['old_password'] == data['new_password']:
            raise serializers.ValidationError({'new_password': 'New password must be different from current password'})
        # Optional: add extra complexity checks here
        return data

    def save(self, **kwargs):
        user = self.context['request'].user
        user.set_password(self.validated_data['new_password'])
        user.save()
        return user


# ---------------------------------------------------------------
# Group CRUD Serializers (Django auth Group)
# ---------------------------------------------------------------
from django.contrib.auth.models import Group  # Placed here to avoid top clutter


class GroupListSerializer(serializers.ModelSerializer):
    """Lightweight serializer for listing groups with member count."""
    users_count = serializers.SerializerMethodField()

    class Meta:
        model = Group
        fields = ['id', 'name', 'users_count']
        read_only_fields = ['id', 'users_count']

    def get_users_count(self, obj):  # pragma: no cover - trivial aggregation
        return obj.user_set.count()


class GroupDetailSerializer(serializers.ModelSerializer):
    """Detailed group serializer including members and permission summary.

    Only exposes read-only summaries; write operations handled by
    dedicated create/update serializers to keep logic clear.
    """
    users = serializers.SerializerMethodField()
    users_count = serializers.SerializerMethodField()
    permissions = serializers.SerializerMethodField()
    permissions_count = serializers.SerializerMethodField()

    class Meta:
        model = Group
        fields = [
            'id', 'name',
            'users', 'users_count',
            'permissions', 'permissions_count'
        ]
        read_only_fields = fields

    def get_users(self, obj):
        qs = obj.user_set.all().select_related()
        return UserBasicSerializer(qs, many=True).data

    def get_users_count(self, obj):  # pragma: no cover - trivial
        return obj.user_set.count()

    def get_permissions(self, obj):
        # Standard Django auth model permissions, not custom component permissions
        perms = obj.permissions.select_related('content_type').all()
        return [
            {
                'id': p.id,
                'codename': p.codename,
                'name': p.name,
                'app_label': p.content_type.app_label,
                'model': p.content_type.model,
            } for p in perms
        ]

    def get_permissions_count(self, obj):  # pragma: no cover - trivial
        return obj.permissions.count()


class GroupCreateSerializer(serializers.ModelSerializer):
    """Serializer for creating groups with optional user membership & permissions.

    Optional write-only fields:
      user_ids: list[int] - users to add to group
      permission_ids: list[int] - auth Permission IDs to assign
    """
    user_ids = serializers.ListField(
        child=serializers.IntegerField(), write_only=True, required=False, allow_empty=True
    )
    permission_ids = serializers.ListField(
        child=serializers.IntegerField(), write_only=True, required=False, allow_empty=True
    )

    class Meta:
        model = Group
        fields = ['id', 'name', 'user_ids', 'permission_ids']
        read_only_fields = ['id']

    def validate_name(self, value):
        if not value or not value.strip():
            raise serializers.ValidationError('Group name cannot be empty.')
        name = value.strip()
        if Group.objects.filter(name__iexact=name).exists():
            raise serializers.ValidationError('Group with this name already exists.')
        return name

    def _validate_users(self, user_ids):
        from django.contrib.auth import get_user_model
        UserModel = get_user_model()
        existing = set(UserModel.objects.filter(id__in=user_ids).values_list('id', flat=True))
        missing = [uid for uid in user_ids if uid not in existing]
        if missing:
            raise serializers.ValidationError(f'User IDs not found: {missing}')
        return list(existing)

    def _validate_permissions(self, perm_ids):
        from django.contrib.auth.models import Permission
        existing = set(Permission.objects.filter(id__in=perm_ids).values_list('id', flat=True))
        missing = [pid for pid in perm_ids if pid not in existing]
        if missing:
            raise serializers.ValidationError(f'Permission IDs not found: {missing}')
        return list(existing)

    def validate(self, attrs):
        if 'user_ids' in attrs:
            attrs['user_ids'] = self._validate_users(attrs['user_ids'])
        if 'permission_ids' in attrs:
            attrs['permission_ids'] = self._validate_permissions(attrs['permission_ids'])
        return attrs

    def create(self, validated_data):
        user_ids = validated_data.pop('user_ids', [])
        permission_ids = validated_data.pop('permission_ids', [])
        # Create group (flag to suppress signal duplicate logic while we create Role here)
        group = Group(**validated_data)
        setattr(group, '_skip_auto_role_signal', True)
        group.save()

        # Attempt to auto-create corresponding singular Role with creator attribution
        try:
            request = self.context.get('request') if hasattr(self, 'context') else None
            creator = request.user if request and getattr(request, 'user', None) and request.user.is_authenticated else None
            candidate = singularize_group_name(group.name)
            if candidate and not Roles.objects.filter(role__iexact=candidate).exists():
                raw_abbr = generate_role_abbr(group.name)
                # Format abbreviation same way model.clean will (so uniqueness check aligns)
                letters = ''.join(ch for ch in (raw_abbr or '') if ch.isalpha())
                formatted = '.'.join(letters.upper()) + '.' if letters else ''
                base_raw = raw_abbr
                counter = 2
                while formatted and Roles.objects.filter(role_abbr__iexact=formatted).exists():
                    variant = f"{base_raw}{counter}"
                    letters = ''.join(ch for ch in variant if ch.isalpha())
                    formatted = '.'.join(letters.upper()) + '.' if letters else ''
                    counter += 1
                    if counter > 50:
                        break
                Roles.objects.create(role=candidate, role_abbr=formatted or candidate[:1].upper()+'.', created_by=creator)
        except Exception:
            # Non-fatal; continue without blocking group creation
            pass

        if user_ids:
            from django.contrib.auth import get_user_model
            UserModel = get_user_model()
            group.user_set.add(*UserModel.objects.filter(id__in=user_ids))
        if permission_ids:
            from django.contrib.auth.models import Permission
            group.permissions.add(*Permission.objects.filter(id__in=permission_ids))
        return group

    def to_representation(self, instance):
        return GroupDetailSerializer(instance, context=self.context).data


class GroupUpdateSerializer(serializers.ModelSerializer):
    """Serializer for updating group name, members, and permissions.

    Omitting user_ids / permission_ids leaves memberships unchanged.
    Providing an empty list [] clears them.
    """
    name = serializers.CharField(required=False)
    user_ids = serializers.ListField(
        child=serializers.IntegerField(), write_only=True, required=False, allow_empty=True
    )
    permission_ids = serializers.ListField(
        child=serializers.IntegerField(), write_only=True, required=False, allow_empty=True
    )

    class Meta:
        model = Group
        fields = ['id', 'name', 'user_ids', 'permission_ids']
        read_only_fields = ['id']

    def validate_name(self, value):
        if value is None:
            return value
        name = value.strip()
        if not name:
            raise serializers.ValidationError('Group name cannot be empty.')
        qs = Group.objects.filter(name__iexact=name)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError('Another group with this name already exists.')
        return name

    def validate(self, attrs):
        create_serializer = GroupCreateSerializer(context=self.context)
        if 'user_ids' in attrs:
            attrs['user_ids'] = create_serializer._validate_users(attrs['user_ids'])
        if 'permission_ids' in attrs:
            attrs['permission_ids'] = create_serializer._validate_permissions(attrs['permission_ids'])
        return attrs

    def update(self, instance, validated_data):
        user_ids = validated_data.pop('user_ids', None)
        permission_ids = validated_data.pop('permission_ids', None)
        name = validated_data.get('name')
        if name is not None:
            instance.name = name
            instance.save(update_fields=['name'])

        from django.contrib.auth import get_user_model
        UserModel = get_user_model()
        changed = False
        if user_ids is not None:
            # replace membership
            instance.user_set.set(UserModel.objects.filter(id__in=user_ids))
            changed = True
        if permission_ids is not None:
            from django.contrib.auth.models import Permission
            instance.permissions.set(Permission.objects.filter(id__in=permission_ids))
            changed = True
        if changed:
            instance.save()
        return instance

    def to_representation(self, instance):
        return GroupDetailSerializer(instance, context=self.context).data


class GroupBulkCreateItemSerializer(serializers.ModelSerializer):
    """Single group item for bulk creation. Only name field; membership handled separately later."""
    class Meta:
        model = Group
        fields = ['name']

    def validate_name(self, value):  # reuse logic
        return GroupCreateSerializer().validate_name(value)


class GroupBulkCreateSerializer(serializers.ListSerializer):
    """Bulk create groups. Payload example:
    [ {"name": "Managers"}, {"name": "Cashiers"} ]
    """
    child = GroupBulkCreateItemSerializer()

    def create(self, validated_data):
        objs = [Group(name=item['name']) for item in validated_data]
        # Validate uniqueness manually (case-insensitive)
        existing_lower = set(Group.objects.values_list('name__iexact', flat=False))  # Not reliable; fallback simple loop
        for obj in objs:
            if Group.objects.filter(name__iexact=obj.name).exists():
                raise serializers.ValidationError(f"Group '{obj.name}' already exists.")
        created = Group.objects.bulk_create(objs)
        return created

    def to_representation(self, data):
        return GroupListSerializer(data, many=True, context=self.context).data
