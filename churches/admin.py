from django.contrib import admin
from .models import Church


@admin.register(Church)
class ChurchAdmin(admin.ModelAdmin):
	list_display = (
		'name', 'abbreviation', 'country', 'district', 'county', 'sub_county',
		'parish', 'village', 'establishment_date', 'created_at', 'created_by'
	)
	list_filter = (
		'country', 'district', 'county', 'sub_county', 'parish', 'village', 'establishment_date'
	)
	search_fields = (
		'name', 'abbreviation', 'district', 'county', 'sub_county', 'parish', 'village'
	)
	readonly_fields = ('created_at', 'updated_at')
	autocomplete_fields = ('created_by', 'updated_by')
	ordering = ('name',)
	fieldsets = (
		(None, {
			'fields': ('name', 'abbreviation', 'establishment_date')
		}),
		('Location', {
			'fields': ('country', 'district', 'county', 'sub_county', 'parish', 'village')
		}),
		('Media', {
			'fields': ('photo',)
		}),
		('Audit', {
			'fields': ('created_at', 'created_by', 'updated_at', 'updated_by')
		}),
	)
