from rest_framework import generics, filters
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from accounts.permissions import MustChangePasswordPermission

from .models import Holiday
from .serializers import (
    HolidayListSerializer,
    HolidayDetailSerializer,
    HolidayCreateSerializer,
    HolidayUpdateSerializer,
    HolidayChoiceSerializer,
)
from .pagination import SchoolPageNumberPagination


class HolidayListCreateView(generics.ListCreateAPIView):
    queryset = Holiday.objects.select_related('school', 'academic_year', 'term').all().order_by('-start_date', 'name')
    permission_classes = [IsAuthenticated, MustChangePasswordPermission]
    pagination_class = SchoolPageNumberPagination
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ['name', 'school__name', 'academic_year__name', 'term__name']
    ordering_fields = ['start_date', 'end_date', 'name', 'created_at', 'updated_at']
    ordering = ['-start_date']

    def get_serializer_class(self):  # pragma: no cover
        if self.request.method == 'POST':
            return HolidayCreateSerializer
        return HolidayListSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        school_id = self.request.query_params.get('school')
        ay_id = self.request.query_params.get('academic_year')
        term_id = self.request.query_params.get('term')
        if school_id:
            qs = qs.filter(school_id=school_id)
        if ay_id:
            qs = qs.filter(academic_year_id=ay_id)
        if term_id:
            qs = qs.filter(term_id=term_id)
        return qs


class HolidayDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = Holiday.objects.select_related('school', 'academic_year', 'term').all()
    permission_classes = [IsAuthenticated, MustChangePasswordPermission]

    def get_serializer_class(self):  # pragma: no cover
        if self.request.method in ['PUT', 'PATCH']:
            return HolidayUpdateSerializer
        return HolidayDetailSerializer


@api_view(['GET'])
@permission_classes([IsAuthenticated, MustChangePasswordPermission])
def holiday_choices(request):
    qs = Holiday.objects.order_by('-start_date')
    school_id = request.query_params.get('school')
    ay_id = request.query_params.get('academic_year')
    term_id = request.query_params.get('term')
    if school_id:
        qs = qs.filter(school_id=school_id)
    if ay_id:
        qs = qs.filter(academic_year_id=ay_id)
    if term_id:
        qs = qs.filter(term_id=term_id)
    ser = HolidayChoiceSerializer(qs, many=True)
    return Response(ser.data)
