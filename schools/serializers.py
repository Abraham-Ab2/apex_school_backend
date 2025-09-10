from __future__ import annotations

from typing import List
from rest_framework import serializers
from .models import School


class SchoolBaseSerializer(serializers.ModelSerializer):
    class Meta:
        model = School
        fields: List[str] = [
            "id", "name", "location", "district", "contact_phone", "email", "is_active",
            "created_at", "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_name(self, value):
        v = (value or "").strip()
        if not v:
            raise serializers.ValidationError("Name is required")
        # Case-insensitive uniqueness early check
        qs = School.objects.filter(name__iexact=v)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("A school with this name already exists.")
        return v


class SchoolListSerializer(SchoolBaseSerializer):
    pass


class SchoolDetailSerializer(SchoolBaseSerializer):
    pass


class SchoolCreateSerializer(SchoolBaseSerializer):
    def create(self, validated_data):
        request = self.context.get("request") if hasattr(self, "context") else None
        creator = request.user if request and getattr(request, "user", None) and request.user.is_authenticated else None
        obj = School.objects.create(created_by=creator, **validated_data)
        return obj

    def to_representation(self, instance):
        return SchoolDetailSerializer(instance, context=self.context).data


class SchoolUpdateSerializer(SchoolBaseSerializer):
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
        return SchoolDetailSerializer(instance, context=self.context).data


class SchoolChoiceSerializer(serializers.ModelSerializer):
    label = serializers.CharField(source="name", read_only=True)

    class Meta:
        model = School
        fields = ["id", "label"]

__all__ = [
    "SchoolListSerializer", "SchoolDetailSerializer", "SchoolCreateSerializer", "SchoolUpdateSerializer", "SchoolChoiceSerializer"
]
