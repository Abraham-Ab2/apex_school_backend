from django.urls import path
from . import views

app_name = 'schools'

urlpatterns = [
    path('', views.SchoolListCreateView.as_view(), name='school-list-create'),
    path('choices/', views.school_choices, name='school-choices'),
    path('<uuid:pk>/', views.SchoolDetailView.as_view(), name='school-detail'),
]
