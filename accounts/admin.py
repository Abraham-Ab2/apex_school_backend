from django.contrib import admin
from django.contrib.auth.models import Group
from django.contrib.auth.admin import GroupAdmin as BaseGroupAdmin
from . import models


# Unregister the default Group admin
admin.site.unregister(Group)


@admin.register(Group)
class GroupAdmin(BaseGroupAdmin):
    """Enhanced Group admin with member count and permissions info"""
    list_display = ('name', 'member_count', 'permission_count', 'id')
    search_fields = ('name',)
    ordering = ['name']
    
    def member_count(self, obj):
        """Display the number of members in the group"""
        count = obj.user_set.count()
        return f"{count} member{'s' if count != 1 else ''}"
    member_count.short_description = 'Members'
    
    def permission_count(self, obj):
        """Display the number of template permissions assigned to the group"""
        count = obj.template_permissions.count()
        return f"{count} permission{'s' if count != 1 else ''}"
    permission_count.short_description = 'Template Permissions'


@admin.register(models.Roles)
class RolesAdmin(admin.ModelAdmin):
    list_display = ('role', 'role_abbr', 'user_count', 'created_at', 'updated_at')
    search_fields = ('role', 'role_abbr')
    ordering = ['role',]
    
    def user_count(self, obj):
        """Display the number of users with this role"""
        count = obj.profiles.count()
        return f"{count} user{'s' if count != 1 else ''}"
    user_count.short_description = 'Users'


@admin.register(models.Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'role', 'phone1', 'status', 'group_memberships', 'created_at')
    search_fields = ('user__username', 'user__first_name', 'user__last_name', 'role__role', 'phone1', 'nin_number')
    list_filter = ('role', 'status', 'user__groups')
    ordering = ['user',]
    
    def group_memberships(self, obj):
        """Display the groups the user belongs to"""
        groups = obj.user.groups.all()
        if groups:
            return ', '.join([group.name for group in groups])
        return 'No groups'
    group_memberships.short_description = 'Groups'