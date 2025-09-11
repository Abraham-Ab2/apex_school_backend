from django.db import models
import uuid
from django.core.exceptions import ValidationError


class School(models.Model):
	"""Basic School model aligned with provided schema.

	Fields mirror apex_asms.sql (id UUID PK, name, location, district, contact_phone, email, is_active, timestamps).
	Adds optional created_by/updated_by audit fields consistent with Church model style.
	"""

	id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
	name = models.CharField(max_length=255, unique=True)
	location = models.CharField(max_length=255, blank=True, null=True)
	district = models.CharField(max_length=100, blank=True, null=True)
	contact_phone = models.CharField(max_length=20, blank=True, null=True)
	email = models.EmailField(max_length=255, blank=True, null=True)
	is_active = models.BooleanField(default=True)

	created_at = models.DateTimeField(auto_now_add=True)
	updated_at = models.DateTimeField(auto_now=True)
	created_by = models.ForeignKey('auth.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
	updated_by = models.ForeignKey('auth.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

	class Meta:
		ordering = ["name"]
		indexes = [
			models.Index(fields=["name"]),
			models.Index(fields=["district"]),
			models.Index(fields=["is_active"]),
		]
		verbose_name = "School"
		verbose_name_plural = "Schools"

	def __str__(self) -> str:  # pragma: no cover
		return self.name

	def save(self, *args, **kwargs):  # pragma: no cover - light normalization
		if self.name:
			self.name = self.name.strip()
		if self.location:
			self.location = self.location.strip()
		if self.district:
			self.district = self.district.strip()
		super().save(*args, **kwargs)


class AcademicYear(models.Model):
	"""Academic Year model scoped to a School.

	Matches apex_asms.sql (UUID PK, school, name, start_date, end_date, is_active, timestamps).
	Only one active academic year per school.
	"""

	id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
	school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="academic_years")
	name = models.CharField(max_length=255)
	start_date = models.DateField()
	end_date = models.DateField()
	is_active = models.BooleanField(default=False)

	created_at = models.DateTimeField(auto_now_add=True)
	updated_at = models.DateTimeField(auto_now=True)
	created_by = models.ForeignKey('auth.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
	updated_by = models.ForeignKey('auth.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

	class Meta:
		ordering = ["-start_date", "name"]
		indexes = [
			models.Index(fields=["school", "name"]),
			models.Index(fields=["school", "is_active"]),
		]
		unique_together = ("school", "name")

	def __str__(self) -> str:  # pragma: no cover
		return f"{self.name} ({self.school.name})"

	def clean(self):
		if self.end_date and self.start_date and self.end_date <= self.start_date:
			raise ValidationError({"end_date": "End date must be after start date"})

	def save(self, *args, **kwargs):
		self.full_clean()
		# Normalize name spacing
		if self.name:
			self.name = self.name.strip()
		super().save(*args, **kwargs)
		# Ensure only one active year per school
		if self.is_active:
			AcademicYear.objects.filter(school=self.school, is_active=True).exclude(pk=self.pk).update(is_active=False)


class Term(models.Model):
	"""Term model scoped to AcademicYear and School.

	Only one active term per academic year per school.
	"""

	id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
	school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="terms")
	academic_year = models.ForeignKey(AcademicYear, on_delete=models.CASCADE, related_name="terms")
	name = models.CharField(max_length=50)
	start_date = models.DateField()
	end_date = models.DateField()
	is_active = models.BooleanField(default=False)

	created_at = models.DateTimeField(auto_now_add=True)
	updated_at = models.DateTimeField(auto_now=True)
	created_by = models.ForeignKey('auth.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
	updated_by = models.ForeignKey('auth.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

	class Meta:
		ordering = ["-start_date", "name"]
		indexes = [
			models.Index(fields=["school", "academic_year", "name"]),
			models.Index(fields=["school", "academic_year", "is_active"]),
		]
		unique_together = ("academic_year", "name")

	def __str__(self) -> str:  # pragma: no cover
		return f"{self.name} - {self.academic_year.name}"

	def clean(self):
		if self.end_date and self.start_date and self.end_date <= self.start_date:
			raise ValidationError({"end_date": "End date must be after start date"})
		# Ensure academic_year belongs to same school
		if self.academic_year and self.school and self.academic_year.school_id != self.school_id:
			raise ValidationError({"academic_year": "Academic year must belong to the same school"})

	def save(self, *args, **kwargs):
		self.full_clean()
		super().save(*args, **kwargs)
		if self.is_active:
			# Activate year if not active and deactivate other terms for this AY
			if not self.academic_year.is_active:
				AcademicYear.objects.filter(pk=self.academic_year_id).update(is_active=True)
			Term.objects.filter(school=self.school, academic_year=self.academic_year, is_active=True).exclude(pk=self.pk).update(is_active=False)


class Holiday(models.Model):
	"""Holiday model optionally linked to a Term; always linked to AcademicYear and School."""

	id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
	school = models.ForeignKey(School, on_delete=models.CASCADE, related_name="holidays")
	academic_year = models.ForeignKey(AcademicYear, on_delete=models.CASCADE, related_name="holidays")
	term = models.ForeignKey(Term, on_delete=models.SET_NULL, null=True, blank=True, related_name="holidays")
	name = models.CharField(max_length=100)
	start_date = models.DateField()
	end_date = models.DateField()
	description = models.TextField(blank=True, null=True)

	created_at = models.DateTimeField(auto_now_add=True)
	updated_at = models.DateTimeField(auto_now=True)
	created_by = models.ForeignKey('auth.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
	updated_by = models.ForeignKey('auth.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

	class Meta:
		ordering = ["-start_date", "name"]
		indexes = [
			models.Index(fields=["school", "academic_year", "start_date"]),
		]

	def __str__(self) -> str:  # pragma: no cover
		return f"{self.name} ({self.start_date} - {self.end_date})"

	def clean(self):
		if self.end_date and self.start_date and self.end_date < self.start_date:
			raise ValidationError({"end_date": "End date must be on/after start date"})
		# Ensure relationships are consistent
		if self.term:
			if self.term.academic_year_id != self.academic_year_id:
				raise ValidationError({"term": "Term must belong to the specified academic year"})
			if self.term.school_id != self.school_id:
				raise ValidationError({"term": "Term must belong to the specified school"})

	def save(self, *args, **kwargs):
		self.full_clean()
		super().save(*args, **kwargs)

