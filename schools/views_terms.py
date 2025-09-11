from rest_framework import generics, filters
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from accounts.permissions import MustChangePasswordPermission

from .models import Term
from .serializers import (
    TermListSerializer,
    TermDetailSerializer,
    TermCreateSerializer,
    TermUpdateSerializer,
    TermChoiceSerializer,
)
from .pagination import SchoolPageNumberPagination


class TermListCreateView(generics.ListCreateAPIView):
    queryset = Term.objects.select_related('school', 'academic_year').all().order_by('-start_date', 'name')
    permission_classes = [IsAuthenticated, MustChangePasswordPermission]
    pagination_class = SchoolPageNumberPagination
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ['name', 'academic_year__name', 'school__name']
    ordering_fields = ['start_date', 'end_date', 'name', 'created_at', 'updated_at']
    ordering = ['-start_date']

    def get_serializer_class(self):  # pragma: no cover
        if self.request.method == 'POST':
            return TermCreateSerializer
        return TermListSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        school_id = self.request.query_params.get('school')
        ay_id = self.request.query_params.get('academic_year')
        if school_id:
            qs = qs.filter(school_id=school_id)
        if ay_id:
            qs = qs.filter(academic_year_id=ay_id)
        return qs


class TermDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = Term.objects.select_related('school', 'academic_year').all()
    permission_classes = [IsAuthenticated, MustChangePasswordPermission]

    def get_serializer_class(self):  # pragma: no cover
        if self.request.method in ['PUT', 'PATCH']:
            return TermUpdateSerializer
        return TermDetailSerializer


@api_view(['GET'])
@permission_classes([IsAuthenticated, MustChangePasswordPermission])
def term_choices(request):
    qs = Term.objects.order_by('-is_active', '-start_date')
    school_id = request.query_params.get('school')
    ay_id = request.query_params.get('academic_year')
    if school_id:
        qs = qs.filter(school_id=school_id)
    if ay_id:
        qs = qs.filter(academic_year_id=ay_id)
    ser = TermChoiceSerializer(qs, many=True)
    return Response(ser.data)
