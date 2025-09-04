from django.contrib import admin
from .models import (
    TemplatePermission,
    UserTemplatePermission,
    GroupTemplatePermission,
    TemplateCategory,
    OperationalTime,
)


# Register your models here.
@admin.register(TemplateCategory)
class TemplateCategoryAdmin(admin.ModelAdmin):
    list_display = ('Category', 'description', 'label', 'icon_class', 'created_at', 'updated_at')
    search_fields = ('Category', 'description', 'label')
    list_filter = ('created_at', 'updated_at')
    ordering = ['Category']
    sortable_by = ['Category', 'created_at', 'updated_at']

@admin.register(TemplatePermission)
class TemplatePermissionAdmin(admin.ModelAdmin):
    list_display = ('label', 'url_name', 'category', 'created_at', 'updated_at')
    list_filter = ('created_at', 'updated_at')
    search_fields = ('label', 'url_name')
    ordering = ['label']
    sortable_by = ['label', 'url_name', 'created_at', 'updated_at']
    
@admin.register(UserTemplatePermission)
class UserTemplatePermissionAdmin(admin.ModelAdmin):
    list_display = ('user', 'template_permission', 'created_at', 'updated_at')
    list_filter = ('created_at', 'updated_at')
    search_fields = ('user__username', 'template_permission__label')
    ordering = ['user', 'template_permission']
    sortable_by = ['user', 'template_permission', 'created_at', 'updated_at']
    
@admin.register(GroupTemplatePermission)
class GroupTemplatePermissionAdmin(admin.ModelAdmin):
    list_display = ('group', 'template_permission', 'created_at', 'updated_at')
    list_filter = ('created_at', 'updated_at')
    search_fields = ('group__name', 'template_permission__label')
    ordering = ['group', 'template_permission']
    sortable_by = ['group', 'template_permission', 'created_at', 'updated_at']

@admin.register(OperationalTime)
class OperationalTimeAdmin(admin.ModelAdmin):
    list_display = ('template_permission', 'start_time', 'end_time', 'is_active', 'created_by', 'created_at')
    list_filter = ('is_active', 'created_at', 'updated_at')
    search_fields = ('template_permission__label', 'template_permission__url_name')
    ordering = ['template_permission']
    readonly_fields = ('created_at', 'updated_at')
    
    def save_model(self, request, obj, form, change):
        if not change:  # Creating new object
            obj.created_by = request.user
        obj.updated_by = request.user
        super().save_model(request, obj, form, change)
