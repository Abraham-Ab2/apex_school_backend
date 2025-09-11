from django.contrib import admin
from .models import School
from .models import AcademicYear, Term, Holiday


@admin.register(School)
class SchoolAdmin(admin.ModelAdmin):
	list_display = ("name", "district", "is_active", "created_at", "updated_at")
	list_filter = ("is_active", "district")
	search_fields = ("name", "district", "location", "email", "contact_phone")
	ordering = ("name",)


@admin.register(AcademicYear)
class AcademicYearAdmin(admin.ModelAdmin):
	list_display = ("name", "school", "start_date", "end_date", "is_active")
	list_filter = ("school", "is_active")
	search_fields = ("name", "school__name")
	ordering = ("-start_date",)


@admin.register(Term)
class TermAdmin(admin.ModelAdmin):
	list_display = ("name", "academic_year", "school", "start_date", "end_date", "is_active")
	list_filter = ("school", "academic_year", "is_active")
	search_fields = ("name", "academic_year__name", "school__name")
	ordering = ("-start_date",)


@admin.register(Holiday)
class HolidayAdmin(admin.ModelAdmin):
	list_display = ("name", "school", "academic_year", "term", "start_date", "end_date")
	list_filter = ("school", "academic_year", "term")
	search_fields = ("name", "school__name", "academic_year__name", "term__name")
	ordering = ("-start_date",)

