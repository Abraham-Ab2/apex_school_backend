from rest_framework import generics, filters
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from accounts.permissions import MustChangePasswordPermission

from .models import AcademicYear
from .serializers import (
    AcademicYearListSerializer,
    AcademicYearDetailSerializer,
    AcademicYearCreateSerializer,
    AcademicYearUpdateSerializer,
    AcademicYearChoiceSerializer,
)
from .pagination import SchoolPageNumberPagination


class AcademicYearListCreateView(generics.ListCreateAPIView):
    queryset = AcademicYear.objects.select_related('school').all().order_by('-start_date', 'name')
    permission_classes = [IsAuthenticated, MustChangePasswordPermission]
    pagination_class = SchoolPageNumberPagination
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ['name', 'school__name']
    ordering_fields = ['start_date', 'end_date', 'name', 'created_at', 'updated_at']
    ordering = ['-start_date']

    def get_serializer_class(self):  # pragma: no cover
        if self.request.method == 'POST':
            return AcademicYearCreateSerializer
        return AcademicYearListSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        school_id = self.request.query_params.get('school')
        if school_id:
            qs = qs.filter(school_id=school_id)
        return qs


class AcademicYearDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = AcademicYear.objects.select_related('school').all()
    permission_classes = [IsAuthenticated, MustChangePasswordPermission]

    def get_serializer_class(self):  # pragma: no cover
        if self.request.method in ['PUT', 'PATCH']:
            return AcademicYearUpdateSerializer
        return AcademicYearDetailSerializer


@api_view(['GET'])
@permission_classes([IsAuthenticated, MustChangePasswordPermission])
def academic_year_choices(request):
    qs = AcademicYear.objects.order_by('-is_active', '-start_date')
    school_id = request.query_params.get('school')
    if school_id:
        qs = qs.filter(school_id=school_id)
    ser = AcademicYearChoiceSerializer(qs, many=True)
    return Response(ser.data)
