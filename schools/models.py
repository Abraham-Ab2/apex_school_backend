from django.db import models
import uuid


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

