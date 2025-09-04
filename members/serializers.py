from django.contrib.auth import get_user_model
from rest_framework import serializers

from .models import EducationLevel

User = get_user_model()


class UserMiniSerializer(serializers.ModelSerializer):
    """Minimal read-only representation of a user."""
    class Meta:
        model = User
        fields = ("id", User.USERNAME_FIELD)
        read_only_fields = fields


class EducationLevelBaseSerializer(serializers.ModelSerializer):
    """Base serializer – shared config & helpers."""
    created_by = UserMiniSerializer(read_only=True)
    updated_by = UserMiniSerializer(read_only=True)

    class Meta:
        model = EducationLevel
        fields = (
            "id",
            "name",
            "short_name",
            "created_by",
            "created_at",
            "updated_by",
            "updated_at",
        )
        # short_name now writable (optional) so user can supply custom abbreviation
        read_only_fields = ("id", "created_by", "created_at", "updated_by", "updated_at")

    def _current_user(self):  # graceful fallback
        request = self.context.get("request") if hasattr(self, "context") else None
        return getattr(request, "user", None)


class EducationLevelCreateSerializer(EducationLevelBaseSerializer):
    """Serializer for create operations (only accepts 'name')."""

    class Meta(EducationLevelBaseSerializer.Meta):
        fields = ("name", "short_name")  # allow custom short_name

    def create(self, validated_data):
        user = self._current_user()
        # Derive short_name if not provided
        if not validated_data.get("short_name") and validated_data.get("name"):
            validated_data["short_name"] = validated_data["name"].split()[0].capitalize()[:10]
        instance = EducationLevel(**validated_data)
        instance.save(user=user)
        return instance


class EducationLevelUpdateSerializer(EducationLevelBaseSerializer):
    """Serializer for update operations (only 'name')."""

    class Meta(EducationLevelBaseSerializer.Meta):
        fields = ("name", "short_name")

    def update(self, instance, validated_data):
        user = self._current_user()
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        # If short_name cleared (empty string), regenerate from name
        if getattr(instance, "short_name", "").strip() == "" and instance.name:
            instance.short_name = instance.name.split()[0].capitalize()[:10]
        instance.save(user=user)
        return instance


class EducationLevelListSerializer(EducationLevelBaseSerializer):
    """Compact serializer for list views."""

    class Meta(EducationLevelBaseSerializer.Meta):
        fields = ("id", "name", "short_name", "created_at", "updated_at")
        read_only_fields = fields


class EducationLevelDetailSerializer(EducationLevelBaseSerializer):
    """Full detail serializer (read-only except name via update serializer)."""
    pass


# Default generic serializer (full read-only) – handy for simple uses
class EducationLevelSerializer(EducationLevelBaseSerializer):
    class Meta(EducationLevelBaseSerializer.Meta):
        pass


__all__ = [
    "EducationLevelSerializer",
    "EducationLevelCreateSerializer",
    "EducationLevelUpdateSerializer",
    "EducationLevelListSerializer",
    "EducationLevelDetailSerializer",
]
