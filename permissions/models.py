from django.db import models
from django.contrib.auth.models import User
from django.contrib.auth.models import Group

# Create your models here.
class TemplateCategory(models.Model):
    Category = models.CharField(max_length=100, unique=True)
    description = models.CharField(max_length=100, unique=True)
    label = models.CharField(max_length=100, blank=True)
    icon_class = models.CharField(max_length=100, help_text="FontAwesome class, e.g. 'fas fa-users'", blank=False, default='fas fa-users')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.Category
    
    def save(self, *args, **kwargs):
        self.label = self.Category.title()
        super().save(*args, **kwargs)


class TemplatePermission(models.Model):
    url_name = models.CharField(max_length=100, unique=True)
    label = models.CharField(max_length=100, unique=True)
    category = models.ForeignKey(TemplateCategory, on_delete=models.CASCADE, related_name='template_categories', blank=False, null=False)
    icon_class = models.CharField(max_length=100, help_text="FontAwesome class, e.g. 'fas fa-users'", blank=False, default='fas fa-users')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.label
    
    def save(self, *args, **kwargs):
        self.label = self.label.capitalize()
        super().save(*args, **kwargs)


class UserTemplatePermission(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='template_permissions')
    template_permission = models.ForeignKey(TemplatePermission, on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['user', 'template_permission'], name='unique_user_template_permission')
        ]
        
class GroupTemplatePermission(models.Model):
    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name='template_permissions')
    template_permission = models.ForeignKey(TemplatePermission, on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    def __str__(self):
        return f"{self.group.name} → {self.template_permission.label}"

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['group', 'template_permission'], name='unique_group_template_permission')
        ]


class OperationalTime(models.Model):
    template_permission = models.OneToOneField(
        TemplatePermission,
        on_delete=models.CASCADE,
        related_name='operational_time'
    )
    start_time = models.TimeField()
    end_time = models.TimeField()
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(User, on_delete=models.CASCADE, related_name='created_operational_times')
    updated_by = models.ForeignKey(User, on_delete=models.CASCADE, related_name='updated_operational_times', null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.template_permission.label} ({self.start_time} - {self.end_time})"


# Alias the Template models to Component models for backward compatibility during transition
ComponentCategory = TemplateCategory
ComponentPermission = TemplatePermission
UserComponentPermission = UserTemplatePermission
GroupComponentPermission = GroupTemplatePermission