from __future__ import annotations

from typing import List

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import QuerySet
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from .models import Church, HouseHold, MAX_IMAGE_SIZE_BYTES

# Attempt to reuse existing user basic serializer (avoid tight coupling if not present)
try:  # pragma: no cover - defensive import
    from accounts.serializers import UserBasicSerializer  # type: ignore
except Exception:  # pragma: no cover - fallback minimal serializer
    class UserBasicSerializer(serializers.ModelSerializer):  # type: ignore
        class Meta:
            model = get_user_model()
            fields = ["id", "username", "first_name", "last_name", "email"]
            read_only_fields = fields


# ---------------------------------------------------------------
# Helper / mixins
# ---------------------------------------------------------------
class _AuditUserMixin(serializers.Serializer):
    """Mixin providing helper method for representing audit user fields."""

    def _user_repr(self, user):  # pragma: no cover - simple mapping
        if not user:
            return None
        return UserBasicSerializer(user, context=self.context).data


class ChurchBaseSerializer(_AuditUserMixin, serializers.ModelSerializer):
    """Base serializer with common read-only fields & helpers."""

    photo_url = serializers.SerializerMethodField(read_only=True)
    location_line = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = Church
        fields: List[str] = [
            "id", "name", "abbreviation", "establishment_date",
            "country", "district", "county", "sub_county", "parish", "village",
            "latitude", "longitude",
            "photo", "photo_url",
            "created_at", "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at", "photo_url", "location_line"]

    def get_photo_url(self, obj: Church):  # pragma: no cover - trivial
        request = self.context.get("request") if hasattr(self, "context") else None
        if obj.photo and hasattr(obj.photo, "url"):
            return request.build_absolute_uri(obj.photo.url) if request else obj.photo.url
        return None

    def get_location_line(self, obj: Church):  # pragma: no cover - trivial formatting
        parts = [
            obj.village, obj.parish, obj.sub_county, obj.county, obj.district,
            obj.country.name if getattr(obj.country, "name", None) else str(obj.country or ""),
        ]
        return ", ".join([p for p in parts if p]) or None

    # (google_maps_link field removed; validation no longer required)

    def validate_photo(self, value):
        if not value:
            return value
        if hasattr(value, "size") and value.size > MAX_IMAGE_SIZE_BYTES:
            raise serializers.ValidationError(_("Image file too large (max 3 MB)."))
        valid_exts = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
        name_lower = (getattr(value, "name", "") or "").lower()
        if not any(name_lower.endswith(ext) for ext in valid_exts):
            raise serializers.ValidationError(_("Unsupported image format. Use JPG, JPEG, PNG, GIF, or WEBP."))
        return value

    def validate(self, attrs):
        # Enforce global uniqueness of name (case-insensitive) early (DB constraint also enforces)
        name = attrs.get("name") or (self.instance.name if self.instance else None)
        if name:
            qs: QuerySet[Church] = Church.objects.filter(name__iexact=name.strip())
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError({
                    "name": [_("A church with this name already exists.")]
                })
        return attrs

    def validate_latitude(self, value):  # pragma: no cover - simple numeric range
        if value is None:
            return value
        try:
            v = float(value)
        except (TypeError, ValueError):
            raise serializers.ValidationError(_("Latitude must be a number."))
        if not (-90 <= v <= 90):
            raise serializers.ValidationError(_("Latitude must be between -90 and 90."))
        return v

    def validate_longitude(self, value):  # pragma: no cover - simple numeric range
        if value is None:
            return value
        try:
            v = float(value)
        except (TypeError, ValueError):
            raise serializers.ValidationError(_("Longitude must be a number."))
        if not (-180 <= v <= 180):
            raise serializers.ValidationError(_("Longitude must be between -180 and 180."))
        return v


# ---------------------------------------------------------------
# List / detail serializers
# ---------------------------------------------------------------
class ChurchListSerializer(ChurchBaseSerializer):
    class Meta(ChurchBaseSerializer.Meta):
        fields = ChurchBaseSerializer.Meta.fields + ["location_line"]
        read_only_fields = ChurchBaseSerializer.Meta.read_only_fields


class ChurchDetailSerializer(ChurchBaseSerializer):
    created_by = serializers.SerializerMethodField(read_only=True)
    updated_by = serializers.SerializerMethodField(read_only=True)

    class Meta(ChurchBaseSerializer.Meta):
        fields = ChurchBaseSerializer.Meta.fields + [
            "created_by", "updated_by", "location_line"
        ]
        read_only_fields = ChurchBaseSerializer.Meta.read_only_fields + [
            "created_by", "updated_by"
        ]

    def get_created_by(self, obj):  # pragma: no cover
        return self._user_repr(getattr(obj, "created_by", None))

    def get_updated_by(self, obj):  # pragma: no cover
        return self._user_repr(getattr(obj, "updated_by", None))


# ---------------------------------------------------------------
# Create / Update serializers
# ---------------------------------------------------------------
class ChurchCreateSerializer(ChurchBaseSerializer):
    class Meta(ChurchBaseSerializer.Meta):
        # Allow writing all base fields except audit & derived
        read_only_fields = ChurchBaseSerializer.Meta.read_only_fields

    def create(self, validated_data):
        request = self.context.get("request") if hasattr(self, "context") else None
        creator = None
        if request and getattr(request, "user", None) and request.user.is_authenticated:
            creator = request.user
        # Ensure abbreviation auto logic remains (model.save will set if missing)
        with transaction.atomic():
            church = Church.objects.create(created_by=creator, **validated_data)
        return church

    def to_representation(self, instance):  # unify response shape
        return ChurchDetailSerializer(instance, context=self.context).data


class ChurchUpdateSerializer(ChurchBaseSerializer):
    class Meta(ChurchBaseSerializer.Meta):
        read_only_fields = ChurchBaseSerializer.Meta.read_only_fields

    def update(self, instance, validated_data):
        request = self.context.get("request") if hasattr(self, "context") else None
        updater = request.user if request and getattr(request, "user", None) and request.user.is_authenticated else None
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        if updater:
            instance.updated_by = updater
        instance.save()
        return instance

    def to_representation(self, instance):
        return ChurchDetailSerializer(instance, context=self.context).data


# ---------------------------------------------------------------
# Bulk create
# ---------------------------------------------------------------
class ChurchBulkCreateItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = Church
        fields = [
            "name", "abbreviation", "establishment_date", "country",
            "district", "county", "sub_county", "parish", "village", "latitude", "longitude",
        ]

    # Inherit photo validation if images included individually (rare in bulk JSON)


class ChurchBulkCreateSerializer(serializers.ListSerializer):
    """Serializer for bulk creation of churches.

    Example payload:
    [
        {"name": "Kampala Central", "country": "UG", "village": "Kisenyi", "parish": "Central"},
        {"name": "Jinja West", "country": "UG", "village": "Mpumudde", "parish": "West"}
    ]
    """
    child = ChurchBulkCreateItemSerializer()

    def create(self, validated_data):
        request = self.context.get("request") if hasattr(self, "context") else None
        creator = request.user if request and getattr(request, "user", None) and request.user.is_authenticated else None

        # Pre-validate uniqueness inside payload (case-insensitive)
        seen = {}
        dup_payload = set()
        for idx, item in enumerate(validated_data):
            nm = (item.get("name") or "").strip().lower()
            if nm:
                if nm in seen:
                    dup_payload.add(item.get("name"))
                else:
                    seen[nm] = idx
        if dup_payload:
            raise serializers.ValidationError({
                "non_field_errors": [_("Duplicate names in request payload: ") + ", ".join(sorted(dup_payload))]
            })
        # Pre-validate against existing DB (case-insensitive)
        existing = set(Church.objects.filter(name__in=[n for n in [item.get("name") for item in validated_data] if n]).values_list("name", flat=True))
        if existing:
            raise serializers.ValidationError({
                "non_field_errors": [_("Names already exist: ") + ", ".join(sorted(existing))]
            })

        objects: List[Church] = []
        for item in validated_data:
            obj = Church(created_by=creator, **item)
            # Let model.save compute abbreviation if missing; run clean early for better error messages
            obj.full_clean(exclude=None)
            objects.append(obj)

        created = Church.objects.bulk_create(objects)
        # Refresh from DB for any defaults (abbreviation computed in save, but bulk_create bypasses save())
        # Therefore we manually set abbreviation here mimicking model.save() logic.
        for c in created:
            if not c.abbreviation and c.name:
                first_letter = c.name.strip()[0].upper()
                c.abbreviation = f"{first_letter}-ECCWCC"
        Church.objects.bulk_update(created, ["abbreviation"])  # Persist abbreviations
        return created

    def to_representation(self, data):  # data is a list[Church]
        return ChurchListSerializer(data, many=True, context=self.context).data


__all__ = [
    "ChurchListSerializer", "ChurchDetailSerializer", "ChurchCreateSerializer",
    "ChurchUpdateSerializer", "ChurchBulkCreateSerializer", "ChurchBulkCreateItemSerializer",
]


class ChurchChoiceSerializer(serializers.ModelSerializer):
    """Serializer for dropdown choices (id + label)."""
    label = serializers.CharField(source="name", read_only=True)

    class Meta:
        model = Church
        fields = ["id", "label", "abbreviation"]

__all__.append("ChurchChoiceSerializer")


# ===============================================================
# Household Serializers
# ===============================================================


class HouseHoldBaseSerializer(_AuditUserMixin, serializers.ModelSerializer):
    """Base serializer for HouseHold with common read-only helpers."""

    church_name = serializers.SerializerMethodField(read_only=True)
    hh_number = serializers.CharField(read_only=True)

    class Meta:
        model = HouseHold
        fields = [
            "id", "church", "church_name", "head_of_household", "village", "hh_number",
            "created_at", "updated_at",
        ]
        read_only_fields = ["id", "hh_number", "created_at", "updated_at", "church_name"]

    def get_church_name(self, obj):  # pragma: no cover - simple
        return getattr(obj.church, "name", None)

    def validate_head_of_household(self, value):  # pragma: no cover - formatting
        if value:
            cleaned = ' '.join(word.capitalize() for word in value.split())
            return cleaned
        return value

    def validate_village(self, value):  # pragma: no cover - formatting
        return value.capitalize() if value else value

    def validate(self, attrs):
        # Prevent duplicate head_of_household names within same church in a single request context (soft check)
        church = attrs.get("church") or (self.instance.church if self.instance else None)
        head = attrs.get("head_of_household") or (self.instance.head_of_household if self.instance else None)
        if church and head:
            qs = HouseHold.objects.filter(church=church, head_of_household__iexact=head)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError({
                    "head_of_household": [_("A household with this head already exists for this church.")]
                })
        return attrs


class HouseHoldListSerializer(HouseHoldBaseSerializer):
    class Meta(HouseHoldBaseSerializer.Meta):
        fields = HouseHoldBaseSerializer.Meta.fields
        read_only_fields = HouseHoldBaseSerializer.Meta.read_only_fields


class HouseHoldDetailSerializer(HouseHoldBaseSerializer):
    created_by = serializers.SerializerMethodField(read_only=True)
    updated_by = serializers.SerializerMethodField(read_only=True)

    class Meta(HouseHoldBaseSerializer.Meta):
        fields = HouseHoldBaseSerializer.Meta.fields + ["created_by", "updated_by"]
        read_only_fields = HouseHoldBaseSerializer.Meta.read_only_fields + ["created_by", "updated_by"]

    def get_created_by(self, obj):  # pragma: no cover
        return self._user_repr(getattr(obj, "created_by", None))

    def get_updated_by(self, obj):  # pragma: no cover
        return self._user_repr(getattr(obj, "updated_by", None))


class HouseHoldCreateSerializer(HouseHoldBaseSerializer):
    class Meta(HouseHoldBaseSerializer.Meta):
        read_only_fields = HouseHoldBaseSerializer.Meta.read_only_fields

    @transaction.atomic
    def create(self, validated_data):
        request = self.context.get("request") if hasattr(self, "context") else None
        creator = None
        if request and getattr(request, "user", None) and request.user.is_authenticated:
            creator = request.user
        hh = HouseHold.objects.create(created_by=creator, **validated_data)
        return hh

    def to_representation(self, instance):  # unify
        return HouseHoldDetailSerializer(instance, context=self.context).data


class HouseHoldUpdateSerializer(HouseHoldBaseSerializer):
    class Meta(HouseHoldBaseSerializer.Meta):
        read_only_fields = HouseHoldBaseSerializer.Meta.read_only_fields

    @transaction.atomic
    def update(self, instance, validated_data):
        request = self.context.get("request") if hasattr(self, "context") else None
        updater = request.user if request and getattr(request, "user", None) and request.user.is_authenticated else None
        for k, v in validated_data.items():
            setattr(instance, k, v)
        if updater:
            instance.updated_by = updater
        instance.save()
        return instance

    def to_representation(self, instance):
        return HouseHoldDetailSerializer(instance, context=self.context).data


class HouseHoldBulkCreateItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = HouseHold
        fields = ["church", "head_of_household", "village"]


class HouseHoldBulkCreateSerializer(serializers.ListSerializer):
    """Bulk creation for households.

    Example:
    [
        {"church": 1, "head_of_household": "John Doe", "village": "Kisenyi"},
        {"church": 1, "head_of_household": "Jane Smith", "village": "Kisenyi"}
    ]
    """
    child = HouseHoldBulkCreateItemSerializer()

    @transaction.atomic
    def create(self, validated_data):
        request = self.context.get("request") if hasattr(self, "context") else None
        creator = request.user if request and getattr(request, "user", None) and request.user.is_authenticated else None

        # Pre-validate duplicates in payload (same church + head)
        seen = set()
        dup = set()
        for item in validated_data:
            key = (item.get("church"), (item.get("head_of_household") or "").strip().lower())
            if key in seen:
                dup.add(item.get("head_of_household"))
            else:
                seen.add(key)
        if dup:
            raise serializers.ValidationError({
                "non_field_errors": [_("Duplicate head_of_household entries for the same church: ") + ", ".join(sorted(dup))]
            })

        # Group by church to calculate hh_number sequences (simulate model.save behavior bypassed by bulk_create)
        church_groups: dict[int, list[dict]] = {}
        for item in validated_data:
            c_id = item["church"].id if hasattr(item["church"], "id") else item["church"]
            church_groups.setdefault(c_id, []).append(item)

        # Fetch existing counts per church
        existing_counts = {}
        for c_id in church_groups.keys():
            existing_counts[c_id] = HouseHold.objects.filter(church_id=c_id).count()

        objects: list[HouseHold] = []
        for c_id, items in church_groups.items():
            # Need actual church instance
            church_obj = Church.objects.get(pk=c_id)
            counter = existing_counts[c_id]
            for item in items:
                counter += 1
                hh_number = f"{church_obj.name.upper()}/{counter:04d}"
                obj = HouseHold(
                    church=church_obj,
                    head_of_household=' '.join(w.capitalize() for w in (item.get("head_of_household") or "").split()),
                    village=(item.get("village") or None)
                )
                obj.village = obj.village.capitalize() if obj.village else obj.village
                obj.hh_number = hh_number
                obj.created_by = creator
                # full_clean for validation
                obj.full_clean(exclude=None)
                objects.append(obj)

        created = HouseHold.objects.bulk_create(objects)
        return created

    def to_representation(self, data):  # data is list[HouseHold]
        return HouseHoldListSerializer(data, many=True, context=self.context).data


class HouseHoldChoiceSerializer(serializers.ModelSerializer):
    label = serializers.CharField(source="head_of_household", read_only=True)

    class Meta:
        model = HouseHold
        fields = ["id", "label", "hh_number", "church"]


__all__ += [
    "HouseHoldListSerializer", "HouseHoldDetailSerializer", "HouseHoldCreateSerializer",
    "HouseHoldUpdateSerializer", "HouseHoldBulkCreateSerializer", "HouseHoldBulkCreateItemSerializer",
    "HouseHoldChoiceSerializer"
]

