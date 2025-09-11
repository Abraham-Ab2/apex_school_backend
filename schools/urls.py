from django.urls import path
from . import views

app_name = 'schools'

urlpatterns = [
    path('', views.SchoolListCreateView.as_view(), name='school-list-create'),
    path('choices/', views.school_choices, name='school-choices'),
    path('<uuid:pk>/', views.SchoolDetailView.as_view(), name='school-detail'),

    # Academic Years
    path('academic-years/', views.AcademicYearListCreateView.as_view(), name='academic-year-list-create'),
    path('academic-years/choices/', views.academic_year_choices, name='academic-year-choices'),
    path('academic-years/<uuid:pk>/', views.AcademicYearDetailView.as_view(), name='academic-year-detail'),

    # Terms
    path('terms/', views.TermListCreateView.as_view(), name='term-list-create'),
    path('terms/choices/', views.term_choices, name='term-choices'),
    path('terms/<uuid:pk>/', views.TermDetailView.as_view(), name='term-detail'),

    # Holidays
    path('holidays/', views.HolidayListCreateView.as_view(), name='holiday-list-create'),
    path('holidays/choices/', views.holiday_choices, name='holiday-choices'),
    path('holidays/<uuid:pk>/', views.HolidayDetailView.as_view(), name='holiday-detail'),
]
