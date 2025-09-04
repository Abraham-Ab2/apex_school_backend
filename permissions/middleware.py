from django.shortcuts import redirect
from django.urls import reverse, resolve, NoReverseMatch
from django.utils import timezone
from django.contrib import messages
from django.http import JsonResponse
from .models import OperationalTime, TemplatePermission
from permissions.views import get_combined_permissions
import logging

logger = logging.getLogger(__name__)


class OperationalTimeMiddleware:
    """
    Middleware to check if user has access to a view based on:
    1. Template permission access control
    2. Operational time restrictions
    
    Features:
    - Permission-based access control for template permissions
    - Time-based restrictions when OperationalTime.is_active is True
    - Modal notifications for both types of access denials
    - Exemptions for superusers and users with 'add_operationaltime' permission (for time restrictions only)
    """
    
    def __init__(self, get_response):
        self.get_response = get_response
        # Exempt URLs that should never be restricted
        self.exempt_urls = [
            'login',
            'logout', 
            'dashboard',
            'password_reset',
            'password_reset_done',
            'password_reset_confirm',
            'password_reset_complete',
            'password_change',
            'password_change_done',
            'profile',
            'admin:index',
        ]
        # URLs that start with these patterns should be exempt
        self.exempt_url_patterns = [
            'admin/',
            '/admin/',
            '/static/',
            '/media/',
        ]

    def __call__(self, request):
        # Skip processing for non-authenticated users
        if not request.user.is_authenticated:
            return self.get_response(request)
            
        # Check if URL should be exempt from restrictions
        if self._is_exempt_url(request):
            return self.get_response(request)
            
        # First check permission-based access control
        permission_response = self._check_permission_access(request)
        if permission_response:
            return permission_response
            
        # Then check operational time restrictions (only if permission check passed)
        time_response = self._check_operational_time_access(request)
        if time_response:
            return time_response
            
        return self.get_response(request)
    
    def _is_exempt_url(self, request):
        """Check if the current URL should be exempt from all restrictions"""
        try:
            # Get the URL name
            url_name = resolve(request.path_info).url_name
            
            # Check if URL name is in exempt list
            if url_name in self.exempt_urls:
                return True
                
            # Check if URL path starts with exempt patterns
            for pattern in self.exempt_url_patterns:
                if request.path_info.startswith(pattern):
                    return True
                    
        except Exception as e:
            logger.warning(f"Error resolving URL {request.path_info}: {e}")
            
        return False
    
    def _check_permission_access(self, request):
        """
        Check if user has permission to access the template/URL.
        This handles general permission access control.
        Returns response if access denied, None if access allowed.
        """
        try:
            # Get the current URL name
            url_name = resolve(request.path_info).url_name
            
            if not url_name:
                return None
                
            # Get template permissions for this URL
            template_permissions = TemplatePermission.objects.filter(url_name=url_name)
            
            if not template_permissions.exists():
                # No template permission configured for this URL, allow access
                return None
                
            # Skip for superusers (they bypass all permission checks)
            if request.user.is_superuser:
                return None
                
            # Get user's combined permissions (direct + group)
            user_permissions = get_combined_permissions(request.user)
            user_permission_ids = [perm.id for perm in user_permissions]
            
            # Check if user has any of the required permissions
            required_permissions = template_permissions.filter(id__in=user_permission_ids)
            
            if not required_permissions.exists():
                # User doesn't have the required permission
                logger.warning(f"User '{request.user.username}' denied access to '{url_name}' due to insufficient permissions")
                
                # Get the template permission name for the message
                template_permission = template_permissions.first()
                
                # Handle AJAX requests
                if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                    return JsonResponse({
                        'success': False,
                        'message': f'You do not have permission to access {template_permission.label}.',
                        'redirect_url': reverse('accounts:dashboard'),
                        'show_modal': True,
                        'modal_type': 'permission_denied'
                    })
                
                # For regular requests, set session flags for modal display
                request.session['permission_denied'] = True
                request.session['denied_template_name'] = template_permission.label
                request.session['denied_url_name'] = url_name
                
                return redirect(reverse('accounts:dashboard'))
                
        except Exception as e:
            logger.error(f"Error checking permission access: {e}")
            
        return None
    
    def _check_operational_time_access(self, request):
        """
        Check if user has access based on operational time restrictions.
        Only applies when OperationalTime.is_active is True.
        Exempts superusers and users with 'add_operationaltime' permission.
        Returns response if access denied, None if access allowed.
        """
        # Skip for superusers and users with operational time management permission
        if request.user.is_superuser or request.user.has_perm('permissions.add_operationaltime'):
            return None
            
        try:
            # Get the current URL name
            url_name = resolve(request.path_info).url_name
            
            if not url_name:
                return None
                
            # Get all template permissions for this URL
            template_permissions = TemplatePermission.objects.filter(url_name=url_name)
            
            if not template_permissions.exists():
                # No template permission configured for this URL, allow access
                return None
                
            # Get user's combined permissions (direct + group)
            user_permissions = get_combined_permissions(request.user)
            user_permission_ids = [perm.id for perm in user_permissions]
            
            # Check if user has any of the required permissions
            required_permissions = template_permissions.filter(id__in=user_permission_ids)
            
            if not required_permissions.exists():
                # User doesn't have the required permission, but this was already checked
                # in _check_permission_access, so allow access here
                return None
                
            # Check operational time restrictions for the user's permissions
            current_time = timezone.now().time()
            
            for permission in required_permissions:
                try:
                    operational_time = OperationalTime.objects.get(
                        template_permission=permission,
                        is_active=True
                    )
                    
                    # Check if current time is within allowed range
                    if operational_time.start_time <= current_time <= operational_time.end_time:
                        return None  # At least one permission allows access
                        
                except OperationalTime.DoesNotExist:
                    # No operational time restriction for this permission, allow access
                    return None
                    
            # If we get here, all permissions have time restrictions and none allow current access
            logger.warning(f"User '{request.user.username}' denied access to '{url_name}' due to time restriction")
            
            # Handle AJAX requests
            if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return JsonResponse({
                    'success': False,
                    'message': 'Sorry, this operation cannot be performed at this time of the day.',
                    'redirect_url': reverse('accounts:dashboard'),
                    'show_modal': True,
                    'modal_type': 'time_restriction'
                })
            
            # For regular requests, set session flags for modal display
            request.session['time_restriction_denied'] = True
            request.session['restricted_template_name'] = required_permissions.first().label
            
            return redirect(reverse('accounts:dashboard'))
            
        except Exception as e:
            logger.error(f"Error checking operational time access: {e}")
            # In case of error, allow access (fail open)
            return None
