# permissions/utils.py
from .models import TemplatePermission

def get_combined_permissions(user):
    if not user.is_authenticated:
        return []
    
    # Get direct user permissions
    user_perms = TemplatePermission.objects.filter(
        usertemplatepermission__user=user
    ).select_related('category').distinct()
    
    # Get group permissions
    group_perms = TemplatePermission.objects.filter(
        grouptemplatepermission__group__in=user.groups.all()
    ).select_related('category').distinct()
    
    # Combine and remove duplicates while preserving order
    combined = list(user_perms)
    combined_ids = {p.id for p in combined}
    
    for perm in group_perms:
        if perm.id not in combined_ids:
            combined.append(perm)
            combined_ids.add(perm.id)
    
    return combined