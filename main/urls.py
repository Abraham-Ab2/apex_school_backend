"""
URL configuration for main project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path, include, re_path
from django.contrib.auth.views import LogoutView
from accounts.views import CustomLoginView
from django.conf import settings
from django.conf.urls.static import static
from django.views.generic import TemplateView
from .views import service_worker, permissions_event_stream

urlpatterns = [
    # Ensure admin logout redirects to the SPA index page (root path)
    path('admin/logout/', LogoutView.as_view(next_page='/'), name='admin-logout'),
    path('admin/', admin.site.urls),
    
    # API endpoints
    path('api/accounts/', include('accounts.urls')),
    path('api/permissions/', include('permissions.urls')),
    path('api/churches/', include('churches.urls')),
    path('api/schools/', include('schools.urls')),
    path('api/members/', include('members.urls')),
    # SSE realtime endpoint (replaces websocket for permissions/invalidation)
    path('api/realtime/permissions/<int:user_id>/stream/', permissions_event_stream, name='permissions-sse'),
    
    # Fallback login page for template-based auth (optional)
    path("login/", CustomLoginView.as_view(template_name="accounts/login.html"), name="login"),
]

if settings.DEBUG:
    # In DEBUG, Django's staticfiles app serves STATIC_URL automatically.
    # Only add media serving.
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

# Catch-all route to serve React SPA for non-API paths
urlpatterns += [
    # PWA: root-scoped service worker that imports the built SW
    path('sw.js', service_worker, name='pwa-sw'),
    # Exclude both with and without trailing slashes for these prefixes
    # This avoids the SPA catching "/admin" (no slash) and similar paths
    re_path(r"^(?!(?:api(?:/|$)|admin(?:/|$)|login(?:/|$)|static(?:/|$)|uploads(?:/|$))).*$", TemplateView.as_view(template_name="index.html"), name="spa-index"),
]