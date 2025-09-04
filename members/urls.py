from rest_framework.routers import DefaultRouter
from django.urls import path, include

from .views import EducationLevelViewSet

router = DefaultRouter()
router.register(r'education-levels', EducationLevelViewSet, basename='education-level')

urlpatterns = [
    path('', include(router.urls)),
]
