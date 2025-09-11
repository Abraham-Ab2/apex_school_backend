from rest_framework import generics, status, filters
from rest_framework.views import APIView
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from accounts.permissions import MustChangePasswordPermission
from accounts.utils import get_request_meta

from .models import School
from .serializers import (
	SchoolListSerializer,
	SchoolDetailSerializer,
	SchoolCreateSerializer,
	SchoolUpdateSerializer,
	SchoolChoiceSerializer,
)
from .pagination import SchoolPageNumberPagination

import logging

audit_logger = logging.getLogger('security.audit')


class SchoolListCreateView(generics.ListCreateAPIView):
	queryset = School.objects.all().order_by('name')
	permission_classes = [IsAuthenticated, MustChangePasswordPermission]
	pagination_class = SchoolPageNumberPagination
	filter_backends = [filters.SearchFilter, filters.OrderingFilter]
	search_fields = ['name', 'district', 'location', 'email', 'contact_phone']
	ordering_fields = ['name', 'district', 'created_at', 'updated_at']
	ordering = ['name']

	def get_serializer_class(self):  # pragma: no cover
		if self.request.method == 'POST':
			return SchoolCreateSerializer
		return SchoolListSerializer

	def list(self, request, *args, **kwargs):
		response = super().list(request, *args, **kwargs)
		try:
			hip, ua = get_request_meta(request)
			audit_logger.info(
				'SCHOOL_VIEW action=list user=%s username=%s count=%s ip=%s ua="%s"',
				request.user.id,
				request.user.username,
				len(response.data) if isinstance(response.data, list) else response.data.get('count', 'unknown'),
				hip,
				ua
			)
		except Exception:
			pass
		return response

	def create(self, request, *args, **kwargs):
		response = super().create(request, *args, **kwargs)
		try:
			hip, ua = get_request_meta(request)
			audit_logger.info(
				'SCHOOL_CREATE user=%s username=%s school_id=%s name="%s" ip=%s ua="%s"',
				request.user.id,
				request.user.username,
				response.data.get('id'),
				response.data.get('name'),
				hip,
				ua
			)
		except Exception:
			pass
		return response


class SchoolDetailView(generics.RetrieveUpdateDestroyAPIView):
	queryset = School.objects.all()
	permission_classes = [IsAuthenticated, MustChangePasswordPermission]

	def get_serializer_class(self):  # pragma: no cover
		if self.request.method in ['PUT', 'PATCH']:
			return SchoolUpdateSerializer
		return SchoolDetailSerializer

	def retrieve(self, request, *args, **kwargs):
		response = super().retrieve(request, *args, **kwargs)
		try:
			hip, ua = get_request_meta(request)
			audit_logger.info(
				'SCHOOL_VIEW action=detail user=%s username=%s school_id=%s name="%s" ip=%s ua="%s"',
				request.user.id,
				request.user.username,
				response.data.get('id'),
				response.data.get('name'),
				hip,
				ua
			)
		except Exception:
			pass
		return response

	def update(self, request, *args, **kwargs):
		response = super().update(request, *args, **kwargs)
		try:
			hip, ua = get_request_meta(request)
			audit_logger.info(
				'SCHOOL_UPDATE user=%s username=%s school_id=%s name="%s" ip=%s ua="%s"',
				request.user.id,
				request.user.username,
				response.data.get('id'),
				response.data.get('name'),
				hip,
				ua
			)
		except Exception:
			pass
		return response

	def destroy(self, request, *args, **kwargs):
		instance = self.get_object()
		sid = instance.id
		name = instance.name
		self.perform_destroy(instance)
		try:
			hip, ua = get_request_meta(request)
			audit_logger.info(
				'SCHOOL_DELETE user=%s username=%s school_id=%s name="%s" ip=%s ua="%s"',
				request.user.id,
				request.user.username,
				sid,
				name,
				hip,
				ua
			)
		except Exception:
			pass
		return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(['GET'])
@permission_classes([IsAuthenticated, MustChangePasswordPermission])
def school_choices(request):
	qs = School.objects.all().order_by('name')
	ser = SchoolChoiceSerializer(qs, many=True)
	return Response(ser.data)


# Re-export academic years/terms/holidays from split modules for URL imports
from .views_academic_years import AcademicYearListCreateView, AcademicYearDetailView, academic_year_choices  # noqa: E402
from .views_terms import TermListCreateView, TermDetailView, term_choices  # noqa: E402
from .views_holidays import HolidayListCreateView, HolidayDetailView, holiday_choices  # noqa: E402

