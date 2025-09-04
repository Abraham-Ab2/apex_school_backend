from django.urls import path
from . import views

app_name = 'churches'

urlpatterns = [
    path('', views.ChurchListCreateView.as_view(), name='church-list-create'),
    path('bulk-create/', views.ChurchBulkCreateView.as_view(), name='church-bulk-create'),
    path('bulk-delete/', views.bulk_delete_churches, name='church-bulk-delete'),
    path('choices/', views.church_choices, name='church-choices'),
    path('validate-name/', views.validate_church_name, name='church-validate-name'),
    path('<int:pk>/', views.ChurchDetailView.as_view(), name='church-detail'),

    # Household endpoints
    path('households/', views.HouseHoldListCreateView.as_view(), name='household-list-create'),
    path('households/bulk-create/', views.HouseHoldBulkCreateView.as_view(), name='household-bulk-create'),
    path('households/bulk-delete/', views.bulk_delete_households, name='household-bulk-delete'),
    path('households/choices/', views.household_choices, name='household-choices'),
    path('households/<int:pk>/', views.HouseHoldDetailView.as_view(), name='household-detail'),
]
