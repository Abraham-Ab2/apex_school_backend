from django.urls import path
from . import views

app_name = 'permissions'

urlpatterns = [
	# Canonical aggregated user permissions endpoint (replaces legacy users/<id>/permissions/)
	path('template-users/<int:user_id>/permissions/', views.user_permissions_view, name='user-template-permissions-aggregate'),
	# Canonical list endpoints mapped to template-* models
	path('template-categories/all/', views.categories_list_view, name='template-categories-all'),
	path('template-permissions/all/', views.permissions_list_view, name='template-permissions-all'),

	# Template Category endpoints
	path('template-categories/', views.TemplateCategoryListCreateView.as_view(), name='template-category-list-create'),
	path('template-categories/bulk/create/', views.TemplateCategoryBulkCreateView.as_view(), name='template-category-bulk-create'),
	path('template-categories/choices/', views.template_category_choices, name='template-category-choices'),
	path('template-categories/bulk/delete/', views.bulk_delete_template_categories, name='template-category-bulk-delete'),
	path('template-categories/<int:pk>/', views.TemplateCategoryDetailView.as_view(), name='template-category-detail'),

	# Template Permission endpoints
	path('template-permissions/', views.TemplatePermissionListCreateView.as_view(), name='template-permission-list-create'),
	path('template-permissions/bulk/create/', views.TemplatePermissionBulkCreateView.as_view(), name='template-permission-bulk-create'),
	path('template-permissions/choices/', views.template_permission_choices, name='template-permission-choices'),
	path('template-permissions/bulk/delete/', views.bulk_delete_template_permissions, name='template-permission-bulk-delete'),
	path('template-permissions/<int:pk>/', views.TemplatePermissionDetailView.as_view(), name='template-permission-detail'),

	# User Template Permission endpoints
	path('user-template-permissions/', views.UserTemplatePermissionListCreateView.as_view(), name='user-template-permission-list-create'),
	path('user-template-permissions/bulk/create/', views.UserTemplatePermissionBulkCreateView.as_view(), name='user-template-permission-bulk-create'),
	path('user-template-permissions/bulk/delete/', views.bulk_delete_user_template_permissions, name='user-template-permission-bulk-delete'),
	path('user-template-permissions/<int:pk>/', views.UserTemplatePermissionDetailView.as_view(), name='user-template-permission-detail'),

	# Group Template Permission endpoints
	path('group-template-permissions/', views.GroupTemplatePermissionListCreateView.as_view(), name='group-template-permission-list-create'),
	path('group-template-permissions/bulk/create/', views.GroupTemplatePermissionBulkCreateView.as_view(), name='group-template-permission-bulk-create'),
	path('group-template-permissions/bulk/delete/', views.bulk_delete_group_template_permissions, name='group-template-permission-bulk-delete'),
	path('group-template-permissions/<int:pk>/', views.GroupTemplatePermissionDetailView.as_view(), name='group-template-permission-detail'),

	# Operational Time endpoints
	path('operational-times/', views.OperationalTimeCreateView.as_view(), name='operational-time-create'),
	path('operational-times/<int:pk>/', views.OperationalTimeDetailUpdateView.as_view(), name='operational-time-detail'),
	path('operational-times/by-permission/<int:permission_id>/', views.operational_time_by_permission, name='operational-time-by-permission'),
]

