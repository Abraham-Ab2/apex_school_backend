from django.contrib import admin
from .models import School


@admin.register(School)
class SchoolAdmin(admin.ModelAdmin):
	list_display = ("name", "district", "is_active", "created_at", "updated_at")
	list_filter = ("is_active", "district")
	search_fields = ("name", "district", "location", "email", "contact_phone")
	ordering = ("name",)

