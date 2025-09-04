from django.db import IntegrityError
from rest_framework import viewsets, status
from common.pagination import BaseStandardPagination
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.parsers import MultiPartParser, FormParser
import csv
from io import TextIOWrapper, StringIO

from .models import EducationLevel
from .serializers import (
	EducationLevelSerializer,
	EducationLevelCreateSerializer,
	EducationLevelUpdateSerializer,
	EducationLevelListSerializer,
	EducationLevelDetailSerializer,
)


class EducationLevelViewSet(viewsets.ModelViewSet):
	"""CRUD API for Education Levels.

	Serializer selection is action-based. Creation & update pass current user
	down so model can populate audit fields.
	"""

	queryset = EducationLevel.objects.all()
	permission_classes = [IsAuthenticated]
	lookup_field = "id"
	search_fields = ["name", "short_name"]
	ordering_fields = ["name", "created_at", "updated_at"]
	ordering = ["name"]
	pagination_class = BaseStandardPagination

	parser_classes = viewsets.ModelViewSet.parser_classes + [MultiPartParser, FormParser]

	def get_serializer_class(self):  # pragma: no cover - simple mapping
		return {
			"create": EducationLevelCreateSerializer,
			"update": EducationLevelUpdateSerializer,
			"partial_update": EducationLevelUpdateSerializer,
			"list": EducationLevelListSerializer,
			"retrieve": EducationLevelDetailSerializer,
		}.get(self.action, EducationLevelSerializer)

	# We keep serializer create/update logic, just ensure context user is set
	def perform_create(self, serializer):
		try:
			serializer.save()  # user pulled from context in serializer
		except IntegrityError as exc:
			return self._integrity_error_response(exc)

	def perform_update(self, serializer):
		try:
			serializer.save()
		except IntegrityError as exc:
			return self._integrity_error_response(exc)

	def _integrity_error_response(self, exc):  # pragma: no cover - rare path
		msg = "Duplicate education level name or short name." if "unique_education_level" in str(exc).lower() else "Integrity error."
		return Response({"detail": msg}, status=status.HTTP_400_BAD_REQUEST)

	def get_serializer_context(self):
		ctx = super().get_serializer_context()
		ctx["request"] = self.request
		return ctx

	@action(detail=False, methods=["post"], url_path="bulk-delete")
	def bulk_delete(self, request):
		ids = request.data.get("ids")
		if not isinstance(ids, list) or not ids:
			return Response({"detail": "Provide non-empty list 'ids'."}, status=400)
		qs = EducationLevel.objects.filter(id__in=ids)
		deleted = qs.count()
		qs.delete()
		return Response({"deleted": deleted}, status=200)

	@action(detail=False, methods=["get"], url_path="bulk-import-template")
	def bulk_import_template(self, request):
		"""Return a small CSV template for bulk import."""
		headers = ["name", "short_name"]
		output = StringIO()
		writer = csv.writer(output)
		writer.writerow(headers)
		writer.writerow(["Primary Seven", "P7"])  # example row
		writer.writerow(["Ordinary Level", "O-Level"])  # example row
		return Response(
			output.getvalue(),
			headers={
				"Content-Type": "text/csv; charset=utf-8",
				"Content-Disposition": "attachment; filename=education_levels_template.csv",
			},
		)

	@action(detail=False, methods=["post"], url_path="bulk-import")
	def bulk_import(self, request):
		"""Import multiple EducationLevel rows from an uploaded CSV or XLSX file.

		Accepted formats:
		- CSV (.csv) with header: name, short_name(optional)
		- Excel (.xlsx) first sheet with columns: name, short_name (header row required)

		Duplicates (by name or short_name) are skipped. Returns counts and errors.
		"""
		file_obj = request.FILES.get("file")
		if not file_obj:
			return Response({"detail": "Upload a CSV or XLSX file using 'file' field."}, status=400)

		filename = getattr(file_obj, 'name', '').lower()
		rows_iter = []
		is_excel = filename.endswith('.xlsx')
		try:
			if is_excel:
				try:
					from openpyxl import load_workbook  # type: ignore
				except Exception:
					return Response({"detail": "XLSX support unavailable (openpyxl not installed)."}, status=400)
				wb = load_workbook(file_obj, read_only=True)
				ws = wb.active
				headers = [str(c.value).strip().lower() if c.value else '' for c in next(ws.iter_rows(min_row=1, max_row=1))]
				if 'name' not in headers:
					return Response({"detail": "Missing 'name' column in header."}, status=400)
				short_idx = headers.index('short_name') if 'short_name' in headers else None
				name_idx = headers.index('name')
				for r in ws.iter_rows(min_row=2):
					name_val = r[name_idx].value if name_idx < len(r) else ''
					short_val = r[short_idx].value if short_idx is not None and short_idx < len(r) else ''
					rows_iter.append({"name": name_val, "short_name": short_val})
			else:
				wrapper = TextIOWrapper(file_obj.file, encoding="utf-8")
				reader = csv.DictReader(wrapper)
				rows_iter = list(reader)
		except Exception:
			return Response({"detail": "Invalid file format."}, status=400)

		created = 0
		skipped = 0
		errors = []
		user = request.user if request.user.is_authenticated else None
		for idx, row in enumerate(rows_iter, start=2):
			name = (str(row.get("name")) if row.get("name") is not None else "").strip()
			short_name = (str(row.get("short_name")) if row.get("short_name") is not None else "").strip() or None
			if not name:
				errors.append({"line": idx, "error": "Missing name"})
				continue
			if EducationLevel.objects.filter(name__iexact=name).exists():
				skipped += 1
				continue
			if short_name and EducationLevel.objects.filter(short_name__iexact=short_name).exists():
				short_name = None
			try:
				instance = EducationLevel(name=name, short_name=short_name)
				instance.save(user=user)
				created += 1
			except IntegrityError:
				skipped += 1

		return Response({"created": created, "skipped": skipped, "errors": errors}, status=201 if created else 200)

