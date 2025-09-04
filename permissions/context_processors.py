# permissions/context_processors.py
from django.contrib.auth.context_processors import auth
from .utils import get_combined_permissions  # You'll need to move this function

def user_permissions(request):
    context = {}
    if request.user.is_authenticated:
        context['combined_permissions'] = get_combined_permissions(request.user)
    return context