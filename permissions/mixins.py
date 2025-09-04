from django.contrib.auth.mixins import UserPassesTestMixin
from django.contrib import messages
from django.shortcuts import redirect
from django.urls import resolve
from .utils import get_combined_permissions
from .models import TemplatePermission
import logging

logger = logging.getLogger(__name__)

class SuperUserRequiredMixin(UserPassesTestMixin):
    def test_func(self):
        return self.request.user.is_superuser


class TemplatePermissionRequiredMixin(UserPassesTestMixin):
    """
    Mixin that checks if user has the required template permission for the current view.
    Uses the URL name to find the corresponding template permission.
    """
    template_permission_url_name = None  # Can be overridden in subclasses
    
    def test_func(self):
        user = self.request.user
        
        # Allow superusers
        if user.is_superuser:
            return True
            
        # Get the URL name for this view
        url_name = self.get_url_name()
        if not url_name:
            logger.warning(f"No URL name found for template permission check")
            return False
            
        # Check if there's a template permission for this URL
        template_permission = TemplatePermission.objects.filter(url_name=url_name).first()
        if not template_permission:
            logger.warning(f"No template permission found for URL: {url_name}")
            return False
            
        # Get user's combined permissions (direct + group)
        user_permissions = get_combined_permissions(user)
        user_permission_ids = [perm.id for perm in user_permissions]
        
        # Check if user has the required permission
        has_permission = template_permission.id in user_permission_ids
        
        if not has_permission:
            logger.info(f"User '{user.username}' denied access to '{url_name}' - lacks template permission '{template_permission.label}'")
            
        return has_permission
    
    def get_url_name(self):
        """
        Get the URL name for permission checking.
        Can be overridden by setting template_permission_url_name attribute.
        """
        if self.template_permission_url_name:
            return self.template_permission_url_name
            
        # Try to resolve from the current request
        try:
            resolved = resolve(self.request.path_info)
            return resolved.url_name
        except Exception as e:
            logger.error(f"Error resolving URL name: {e}")
            return None
    
    def handle_no_permission(self):
        """
        Handle the case when user doesn't have permission.
        The middleware will handle the modal display.
        """
        url_name = self.get_url_name()
        template_permission = TemplatePermission.objects.filter(url_name=url_name).first()
        
        if template_permission:
            # Set session flags for modal display (similar to middleware)
            self.request.session['permission_denied'] = True
            self.request.session['denied_template_name'] = template_permission.label
            self.request.session['denied_url_name'] = url_name
        
        return redirect('accounts:dashboard')


class PermissionContextMixin:
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if self.request.user.is_authenticated:
            context['combined_permissions'] = get_combined_permissions(self.request.user)
        return context