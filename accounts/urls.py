from django.urls import path
from . import views

app_name = 'accounts'

urlpatterns = [
    # Authentication URLs
    path('auth/login/', views.CustomAuthToken.as_view(), name='api-login'),
    path('auth/logout/', views.logout_view, name='api-logout'),
    path('auth/user/', views.user_info, name='user-info'),
    path('auth/change-password/', views.change_password, name='change-password'),
    path('auth/must-change-password/', views.must_change_password_status, name='must-change-password-status'),
    path('auth/audit-logs/', views.audit_logs, name='audit-logs'),
    path('auth/sessions-summary/', views.sessions_summary, name='sessions-summary'),
    path('auth/clear-audit-logs/', views.clear_audit_logs, name='clear-audit-logs'),
    path('audit/log/', views.ingest_audit_log, name='audit-log-ingest'),
    
    # Password Reset URLs
    path('auth/password-reset/', views.password_reset_request, name='password-reset-request'),
    path('auth/password-reset-confirm/<str:uidb64>/<str:token>/', views.password_reset_confirm, name='password-reset-confirm'),
    path('auth/password-reset-validate/<str:uidb64>/<str:token>/', views.password_reset_validate_token, name='password-reset-validate'),
    
    # Role URLs
    path('roles/', views.RoleListCreateView.as_view(), name='role-list-create'),
    path('roles/<int:pk>/', views.RoleDetailView.as_view(), name='role-detail'),
    path('roles/<int:pk>/assign/', views.bulk_assign_role, name='role-bulk-assign'),
    path('roles/<int:pk>/unassign/', views.bulk_unassign_role, name='role-bulk-unassign'),
    path('roles/choices/', views.role_choices, name='role-choices'),
    path('roles/bulk/create/', views.RoleBulkCreateView.as_view(), name='role-bulk-create'),
    path('roles/bulk/delete/', views.bulk_delete_roles, name='role-bulk-delete'),
    # Role delete impact
    path('roles/<int:pk>/delete-impact/', views.role_delete_impact, name='role-delete-impact'),
    path('roles/delete-impact/bulk/', views.bulk_role_delete_impact, name='role-delete-impact-bulk'),

    # Group URLs
    path('groups/', views.GroupListCreateView.as_view(), name='group-list-create'),
    path('groups/<int:pk>/', views.GroupDetailView.as_view(), name='group-detail'),
    path('groups/bulk/create/', views.GroupBulkCreateView.as_view(), name='group-bulk-create'),
    path('groups/bulk/delete/', views.bulk_delete_groups, name='group-bulk-delete'),
    # Group delete impact
    path('groups/<int:pk>/delete-impact/', views.group_delete_impact, name='group-delete-impact'),
    path('groups/delete-impact/bulk/', views.bulk_group_delete_impact, name='group-delete-impact-bulk'),
    
    # Profile URLs
    path('profiles/', views.ProfileListView.as_view(), name='profile-list'),
    path('profiles/create/', views.ProfileCreateView.as_view(), name='profile-create'),
    path('profiles/<int:pk>/', views.ProfileDetailView.as_view(), name='profile-detail'),
    path('profiles/<int:pk>/delete/', views.ProfileDeleteView.as_view(), name='profile-delete'),
    path('profiles/<int:pk>/send-credentials/', views.send_profile_credentials, name='profile-send-credentials'),
    
    # Current user profile
    path('profile/me/', views.CurrentUserProfileView.as_view(), name='current-user-profile'),
    
    # Profile management utilities
    path('profiles/<int:pk>/status/', views.update_profile_status, name='update-profile-status'),
    path('profiles/bulk/status/', views.bulk_update_profile_status, name='bulk-update-profile-status'),
    path('profiles/bulk/delete/', views.bulk_delete_profiles, name='bulk-delete-profiles'),
    path('profiles/ids/', views.profile_ids, name='profile-ids'),
    path('profiles/<int:pk>/picture/', views.upload_profile_picture, name='upload-profile-picture'),
    path('profiles/<int:pk>/picture/delete/', views.delete_profile_picture, name='delete-profile-picture'),
    
    # Statistics and search
    path('api/stats/', views.profile_stats, name='profile-stats'),
    path('api/users/search/', views.search_users, name='search-users'),
    
    # Django permissions check
    path('api/check-permissions/', views.check_django_permissions, name='check-django-permissions'),
    path('api/user-permissions/', views.user_django_permissions, name='user-django-permissions'),
]