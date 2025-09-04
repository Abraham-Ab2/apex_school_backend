from rest_framework import generics, status, filters
from .pagination import ChurchPageNumberPagination
from common.pagination import BaseStandardPagination
from rest_framework.views import APIView
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from accounts.permissions import MustChangePasswordPermission
from accounts.utils import get_request_meta
from .models import Church, HouseHold
from .serializers import (
	ChurchListSerializer,
	ChurchDetailSerializer,
	ChurchCreateSerializer,
	ChurchUpdateSerializer,
	ChurchBulkCreateSerializer,
	ChurchChoiceSerializer,
	# Household
	HouseHoldListSerializer,
	HouseHoldDetailSerializer,
	HouseHoldCreateSerializer,
	HouseHoldUpdateSerializer,
	HouseHoldBulkCreateSerializer,
	HouseHoldChoiceSerializer,
)

import logging

audit_logger = logging.getLogger('security.audit')


class CountryAwareSearchFilter(filters.SearchFilter):
	"""Extends DRF SearchFilter to allow searching by full country name.

	If a search term matches (case-insensitive) a full country name or its prefix,
	we substitute the term with the corresponding ISO code (e.g. 'Uganda' -> 'UG')
	so that searching for the human-friendly country name matches the CountryField
	value (which stores the ISO code). We DO NOT add an additional term, because
	DRF combines separate terms with AND semantics. Adding a second code term would
	require both the name AND the code to match simultaneously, yielding no results.
	"""

	def get_search_terms(self, request):  # pragma: no cover - straightforward mapping
		terms = super().get_search_terms(request)
		if not terms:
			return terms
		try:
			from django_countries import countries
		except Exception:  # pragma: no cover - fallback: ignore enhancement
			return terms

		# Prepare full name -> code mapping and list for prefix disambiguation
		full_map = {name.lower(): code for code, name in countries}
		name_pairs = [(name.lower(), code) for code, name in countries]
		mapped = []
		for term in terms:
			lt = term.lower()
			if lt in full_map:
				mapped.append(full_map[lt])
				continue
			# Attempt unique prefix resolution
			matches = [code for fname, code in name_pairs if fname.startswith(lt)]
			if len(matches) == 1:
				mapped.append(matches[0])
			else:
				mapped.append(term)
		return mapped


class ChurchListCreateView(generics.ListCreateAPIView):
	queryset = Church.objects.select_related('created_by', 'updated_by').all().order_by('name')
	permission_classes = [IsAuthenticated, MustChangePasswordPermission]
	# Dedicated pagination class (supports ?page_size= override up to max_page_size)
	pagination_class = ChurchPageNumberPagination
	# Use custom filter that augments search terms with ISO codes for country names
	filter_backends = [CountryAwareSearchFilter, filters.OrderingFilter]
	# Include 'country' so code lookups (e.g., 'UG') produced by the custom filter will match
	search_fields = ['name', 'abbreviation', 'village', 'parish', 'district', 'county', 'country']
	# Broaden ordering fields to align with columns exposed in the frontend (prevents 400 errors when users sort by location columns)
	ordering_fields = [
		'name', 'created_at', 'updated_at', 'country',
		'district', 'county', 'sub_county', 'parish', 'village', 'abbreviation'
	]
	ordering = ['name']

	def get_queryset(self):  # pragma: no cover - simple filtering
		qs = super().get_queryset()
		country = self.request.query_params.get('country')
		if country:
			# Accept single code or comma-separated list
			codes = [c.strip() for c in country.split(',') if c.strip()]
			if len(codes) == 1:
				qs = qs.filter(country__iexact=codes[0])
			elif codes:
				qs = qs.filter(country__in=[c.upper() for c in codes])
		return qs

	def get_serializer_class(self):  # pragma: no cover - simple branch
		if self.request.method == 'POST':
			return ChurchCreateSerializer
		return ChurchListSerializer

	def list(self, request, *args, **kwargs):
		response = super().list(request, *args, **kwargs)
		try:
			hip, ua = get_request_meta(request)
			audit_logger.info(
				'CHURCH_VIEW action=list user=%s username=%s count=%s ip=%s ua="%s"',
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
				'CHURCH_CREATE user=%s username=%s church_id=%s name="%s" ip=%s ua="%s"',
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


class ChurchDetailView(generics.RetrieveUpdateDestroyAPIView):
	queryset = Church.objects.select_related('created_by', 'updated_by').all()
	permission_classes = [IsAuthenticated, MustChangePasswordPermission]

	def get_serializer_class(self):  # pragma: no cover - simple branch
		if self.request.method in ['PUT', 'PATCH']:
			return ChurchUpdateSerializer
		return ChurchDetailSerializer

	def retrieve(self, request, *args, **kwargs):
		response = super().retrieve(request, *args, **kwargs)
		try:
			hip, ua = get_request_meta(request)
			audit_logger.info(
				'CHURCH_VIEW action=detail user=%s username=%s church_id=%s name="%s" ip=%s ua="%s"',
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
				'CHURCH_UPDATE user=%s username=%s church_id=%s name="%s" ip=%s ua="%s"',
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
		cid = instance.id
		name = instance.name
		self.perform_destroy(instance)
		try:
			hip, ua = get_request_meta(request)
			audit_logger.info(
				'CHURCH_DELETE user=%s username=%s church_id=%s name="%s" ip=%s ua="%s"',
				request.user.id,
				request.user.username,
				cid,
				name,
				hip,
				ua
			)
		except Exception:
			pass
		return Response(status=status.HTTP_204_NO_CONTENT)


class ChurchBulkCreateView(APIView):
	permission_classes = [IsAuthenticated, MustChangePasswordPermission]

	def post(self, request):
		serializer = ChurchBulkCreateSerializer(data=request.data, context={'request': request})
		serializer.is_valid(raise_exception=True)
		created = serializer.save()
		data = ChurchListSerializer(created, many=True, context={'request': request}).data
		try:
			hip, ua = get_request_meta(request)
			audit_logger.info(
				'CHURCH_BULK_CREATE user=%s username=%s count=%s ip=%s ua="%s"',
				request.user.id,
				request.user.username,
				len(created),
				hip,
				ua
			)
		except Exception:
			pass
		return Response(data, status=status.HTTP_201_CREATED)


@api_view(['POST'])
@permission_classes([IsAuthenticated, MustChangePasswordPermission])
def bulk_delete_churches(request):
	"""Bulk delete churches.

	Payload: {"ids": [1,2]}
	"""
	ids = request.data.get('ids')
	if not isinstance(ids, list) or not ids:
		return Response({'error': 'Provide a non-empty list of ids'}, status=status.HTTP_400_BAD_REQUEST)
	results = []
	for cid in ids:
		try:
			church = Church.objects.get(pk=cid)
			name = church.name
			church.delete()
			results.append({'id': cid, 'status': 'deleted', 'name': name})
		except Church.DoesNotExist:
			results.append({'id': cid, 'status': 'error', 'error': 'not_found'})
		except Exception as e:  # pragma: no cover - unexpected
			results.append({'id': cid, 'status': 'error', 'error': str(e)[:200]})
	success = sum(1 for r in results if r['status'] == 'deleted')
	failed = len(results) - success
	try:
		hip, ua = get_request_meta(request)
		audit_logger.info(
			'CHURCH_BULK_DELETE user=%s username=%s success=%s failed=%s ip=%s ua="%s"',
			request.user.id,
			request.user.username,
			success,
			failed,
			hip,
			ua
		)
	except Exception:
		pass
	return Response({'summary': {'deleted': success, 'failed': failed}, 'results': results})


@api_view(['GET'])
@permission_classes([IsAuthenticated, MustChangePasswordPermission])
def church_choices(request):
	qs = Church.objects.all().order_by('name')
	ser = ChurchChoiceSerializer(qs, many=True)
	return Response(ser.data)


# ===============================================================
# Household Views
# ===============================================================


class HouseHoldListCreateView(generics.ListCreateAPIView):
	queryset = HouseHold.objects.select_related('church', 'created_by', 'updated_by').all().order_by('head_of_household')
	permission_classes = [IsAuthenticated, MustChangePasswordPermission]
	filter_backends = [filters.SearchFilter, filters.OrderingFilter]
	search_fields = ['head_of_household', 'hh_number', 'village', 'church__name']
	ordering_fields = ['head_of_household', 'hh_number', 'village', 'created_at', 'updated_at']
	ordering = ['head_of_household']
	pagination_class = BaseStandardPagination

	def get_queryset(self):  # pragma: no cover - simple filtering
		qs = super().get_queryset()
		church_id = self.request.query_params.get('church')
		village = self.request.query_params.get('village')
		if church_id and church_id.isdigit():
			qs = qs.filter(church_id=int(church_id))
		if village:
			qs = qs.filter(village__iexact=village.strip())
		return qs

	def get_serializer_class(self):  # pragma: no cover - simple branch
		if self.request.method == 'POST':
			return HouseHoldCreateSerializer
		return HouseHoldListSerializer

	def list(self, request, *args, **kwargs):
		response = super().list(request, *args, **kwargs)
		try:
			hip, ua = get_request_meta(request)
			audit_logger.info(
				'HOUSEHOLD_VIEW action=list user=%s username=%s count=%s ip=%s ua="%s"',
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
				'HOUSEHOLD_CREATE user=%s username=%s household_id=%s hh_number="%s" ip=%s ua="%s"',
				request.user.id,
				request.user.username,
				response.data.get('id'),
				response.data.get('hh_number'),
				hip,
				ua
			)
		except Exception:
			pass
		return response


class HouseHoldDetailView(generics.RetrieveUpdateDestroyAPIView):
	queryset = HouseHold.objects.select_related('church', 'created_by', 'updated_by').all()
	permission_classes = [IsAuthenticated, MustChangePasswordPermission]

	def get_serializer_class(self):  # pragma: no cover
		if self.request.method in ['PUT', 'PATCH']:
			return HouseHoldUpdateSerializer
		return HouseHoldDetailSerializer

	def retrieve(self, request, *args, **kwargs):
		response = super().retrieve(request, *args, **kwargs)
		try:
			hip, ua = get_request_meta(request)
			audit_logger.info(
				'HOUSEHOLD_VIEW action=detail user=%s username=%s household_id=%s hh_number="%s" ip=%s ua="%s"',
				request.user.id,
				request.user.username,
				response.data.get('id'),
				response.data.get('hh_number'),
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
				'HOUSEHOLD_UPDATE user=%s username=%s household_id=%s hh_number="%s" ip=%s ua="%s"',
				request.user.id,
				request.user.username,
				response.data.get('id'),
				response.data.get('hh_number'),
				hip,
				ua
			)
		except Exception:
			pass
		return response

	def destroy(self, request, *args, **kwargs):
		instance = self.get_object()
		hid = instance.id
		hh_number = instance.hh_number
		self.perform_destroy(instance)
		try:
			hip, ua = get_request_meta(request)
			audit_logger.info(
				'HOUSEHOLD_DELETE user=%s username=%s household_id=%s hh_number="%s" ip=%s ua="%s"',
				request.user.id,
				request.user.username,
				hid,
				hh_number,
				hip,
				ua
			)
		except Exception:
			pass
		return Response(status=status.HTTP_204_NO_CONTENT)


class HouseHoldBulkCreateView(APIView):
	permission_classes = [IsAuthenticated, MustChangePasswordPermission]

	def post(self, request):
		serializer = HouseHoldBulkCreateSerializer(data=request.data, context={'request': request})
		serializer.is_valid(raise_exception=True)
		created = serializer.save()
		data = HouseHoldListSerializer(created, many=True, context={'request': request}).data
		try:
			hip, ua = get_request_meta(request)
			audit_logger.info(
				'HOUSEHOLD_BULK_CREATE user=%s username=%s count=%s ip=%s ua="%s"',
				request.user.id,
				request.user.username,
				len(created),
				hip,
				ua
			)
		except Exception:
			pass
		return Response(data, status=status.HTTP_201_CREATED)


@api_view(['POST'])
@permission_classes([IsAuthenticated, MustChangePasswordPermission])
def bulk_delete_households(request):
	"""Bulk delete households.

	Payload: {"ids": [1,2]}
	"""
	ids = request.data.get('ids')
	if not isinstance(ids, list) or not ids:
		return Response({'error': 'Provide a non-empty list of ids'}, status=status.HTTP_400_BAD_REQUEST)
	results = []
	for hid in ids:
		try:
			hh = HouseHold.objects.get(pk=hid)
			num = hh.hh_number
			hh.delete()
			results.append({'id': hid, 'status': 'deleted', 'hh_number': num})
		except HouseHold.DoesNotExist:
			results.append({'id': hid, 'status': 'error', 'error': 'not_found'})
		except Exception as e:  # pragma: no cover - unexpected
			results.append({'id': hid, 'status': 'error', 'error': str(e)[:200]})
	success = sum(1 for r in results if r['status'] == 'deleted')
	failed = len(results) - success
	try:
		hip, ua = get_request_meta(request)
		audit_logger.info(
			'HOUSEHOLD_BULK_DELETE user=%s username=%s success=%s failed=%s ip=%s ua="%s"',
			request.user.id,
			request.user.username,
			success,
			failed,
			hip,
			ua
		)
	except Exception:
		pass
	return Response({'summary': {'deleted': success, 'failed': failed}, 'results': results})


@api_view(['GET'])
@permission_classes([IsAuthenticated, MustChangePasswordPermission])
def household_choices(request):
	qs = HouseHold.objects.select_related('church').all().order_by('head_of_household')
	church_id = request.query_params.get('church')
	if church_id and church_id.isdigit():
		qs = qs.filter(church_id=int(church_id))
	ser = HouseHoldChoiceSerializer(qs, many=True)
	return Response(ser.data)


@api_view(['GET'])
@permission_classes([IsAuthenticated, MustChangePasswordPermission])
def validate_church_name(request):
	"""Return availability of a prospective church name.

	Query params:
	  name: required candidate name
	  exclude_id: optional church id to exclude (during updates)

	Response: {"name": "Central", "available": true/false}
	"""
	raw = request.query_params.get('name', '')
	candidate = (raw or '').strip()
	if not candidate:
		return Response({'detail': 'Missing name parameter.'}, status=status.HTTP_400_BAD_REQUEST)
	qs = Church.objects.all()
	exclude_id = request.query_params.get('exclude_id')
	if exclude_id and exclude_id.isdigit():
		qs = qs.exclude(pk=int(exclude_id))
	exists = qs.filter(name__iexact=candidate).exists()
	return Response({'name': candidate, 'available': not exists})

