from __future__ import annotations

from typing import List
from rest_framework import serializers
from .models import School, AcademicYear, Term, Holiday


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


# -----------------------------
# Academic Years
# -----------------------------


class AcademicYearBaseSerializer(serializers.ModelSerializer):
    class Meta:
        model = AcademicYear
        fields = [
            "id", "school", "name", "start_date", "end_date", "is_active",
            "created_at", "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate(self, attrs):
        start = attrs.get("start_date", getattr(self.instance, "start_date", None))
        end = attrs.get("end_date", getattr(self.instance, "end_date", None))
        if start and end and end <= start:
            raise serializers.ValidationError({"end_date": "End date must be after start date"})
        return attrs


class AcademicYearListSerializer(AcademicYearBaseSerializer):
    pass


class AcademicYearDetailSerializer(AcademicYearBaseSerializer):
    school_name = serializers.CharField(source="school.name", read_only=True)

    class Meta(AcademicYearBaseSerializer.Meta):
        fields = AcademicYearBaseSerializer.Meta.fields + ["school_name"]


class AcademicYearCreateSerializer(AcademicYearBaseSerializer):
    def create(self, validated_data):
        request = self.context.get("request") if hasattr(self, "context") else None
        creator = request.user if request and getattr(request, "user", None) and request.user.is_authenticated else None
        obj = AcademicYear.objects.create(created_by=creator, **validated_data)
        return obj

    def to_representation(self, instance):
        return AcademicYearDetailSerializer(instance, context=self.context).data


class AcademicYearUpdateSerializer(AcademicYearBaseSerializer):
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
        return AcademicYearDetailSerializer(instance, context=self.context).data


class AcademicYearChoiceSerializer(serializers.ModelSerializer):
    label = serializers.SerializerMethodField()

    def get_label(self, obj):  # pragma: no cover
        return f"{obj.name} ({obj.start_date} - {obj.end_date})"

    class Meta:
        model = AcademicYear
        fields = ["id", "label", "school", "is_active"]


# -----------------------------
# Terms
# -----------------------------


class TermBaseSerializer(serializers.ModelSerializer):
    class Meta:
        model = Term
        fields = [
            "id", "school", "academic_year", "name", "start_date", "end_date", "is_active",
            "created_at", "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate(self, attrs):
        start = attrs.get("start_date", getattr(self.instance, "start_date", None))
        end = attrs.get("end_date", getattr(self.instance, "end_date", None))
        if start and end and end <= start:
            raise serializers.ValidationError({"end_date": "End date must be after start date"})
        # Ensure academic_year belongs to school
        school = attrs.get("school", getattr(self.instance, "school", None))
        ay = attrs.get("academic_year", getattr(self.instance, "academic_year", None))
        if school and ay and ay.school_id != school.id:
            raise serializers.ValidationError({"academic_year": "Academic year must belong to the same school"})
        return attrs


class TermListSerializer(TermBaseSerializer):
    pass


class TermDetailSerializer(TermBaseSerializer):
    school_name = serializers.CharField(source="school.name", read_only=True)
    academic_year_name = serializers.CharField(source="academic_year.name", read_only=True)

    class Meta(TermBaseSerializer.Meta):
        fields = TermBaseSerializer.Meta.fields + ["school_name", "academic_year_name"]


class TermCreateSerializer(TermBaseSerializer):
    def create(self, validated_data):
        request = self.context.get("request") if hasattr(self, "context") else None
        creator = request.user if request and getattr(request, "user", None) and request.user.is_authenticated else None
        obj = Term.objects.create(created_by=creator, **validated_data)
        return obj

    def to_representation(self, instance):
        return TermDetailSerializer(instance, context=self.context).data


class TermUpdateSerializer(TermBaseSerializer):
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
        return TermDetailSerializer(instance, context=self.context).data


class TermChoiceSerializer(serializers.ModelSerializer):
    label = serializers.SerializerMethodField()

    def get_label(self, obj):  # pragma: no cover
        return f"{obj.name} ({obj.start_date} - {obj.end_date})"

    class Meta:
        model = Term
        fields = ["id", "label", "school", "academic_year", "is_active"]


# -----------------------------
# Holidays
# -----------------------------


class HolidayBaseSerializer(serializers.ModelSerializer):
    class Meta:
        model = Holiday
        fields = [
            "id", "school", "academic_year", "term", "name", "start_date", "end_date", "description",
            "created_at", "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate(self, attrs):
        start = attrs.get("start_date", getattr(self.instance, "start_date", None))
        end = attrs.get("end_date", getattr(self.instance, "end_date", None))
        if start and end and end < start:
            raise serializers.ValidationError({"end_date": "End date must be on/after start date"})
        # term consistency
        term = attrs.get("term", getattr(self.instance, "term", None))
        ay = attrs.get("academic_year", getattr(self.instance, "academic_year", None))
        school = attrs.get("school", getattr(self.instance, "school", None))
        if term:
            if ay and term.academic_year_id != ay.id:
                raise serializers.ValidationError({"term": "Term must belong to specified academic year"})
            if school and term.school_id != school.id:
                raise serializers.ValidationError({"term": "Term must belong to specified school"})
        return attrs


class HolidayListSerializer(HolidayBaseSerializer):
    pass


class HolidayDetailSerializer(HolidayBaseSerializer):
    school_name = serializers.CharField(source="school.name", read_only=True)
    academic_year_name = serializers.CharField(source="academic_year.name", read_only=True)
    term_name = serializers.CharField(source="term.name", read_only=True)

    class Meta(HolidayBaseSerializer.Meta):
        fields = HolidayBaseSerializer.Meta.fields + ["school_name", "academic_year_name", "term_name"]


class HolidayCreateSerializer(HolidayBaseSerializer):
    def create(self, validated_data):
        request = self.context.get("request") if hasattr(self, "context") else None
        creator = request.user if request and getattr(request, "user", None) and request.user.is_authenticated else None
        obj = Holiday.objects.create(created_by=creator, **validated_data)
        return obj

    def to_representation(self, instance):
        return HolidayDetailSerializer(instance, context=self.context).data


class HolidayUpdateSerializer(HolidayBaseSerializer):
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
        return HolidayDetailSerializer(instance, context=self.context).data


class HolidayChoiceSerializer(serializers.ModelSerializer):
    label = serializers.CharField(source="name", read_only=True)

    class Meta:
        model = Holiday
        fields = ["id", "label", "school", "academic_year", "term", "start_date", "end_date"]


__all__ += [
    "AcademicYearListSerializer", "AcademicYearDetailSerializer", "AcademicYearCreateSerializer", "AcademicYearUpdateSerializer", "AcademicYearChoiceSerializer",
    "TermListSerializer", "TermDetailSerializer", "TermCreateSerializer", "TermUpdateSerializer", "TermChoiceSerializer",
    "HolidayListSerializer", "HolidayDetailSerializer", "HolidayCreateSerializer", "HolidayUpdateSerializer", "HolidayChoiceSerializer",
]
