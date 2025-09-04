from django.db import models
from django_countries.fields import CountryField
from django.core.exceptions import ValidationError
from urllib.parse import urlparse

# Max upload size (3 MB) per requirements
MAX_IMAGE_SIZE_BYTES = 3 * 1024 * 1024

# Create your models here.
class Church(models.Model):
    # Core identity / location fields (indexed individually for query perf)
    # "name" must be globally unique (was previously only unique together with village+parish)
    name = models.CharField(
        max_length=25,
        unique=True,  # enforce global uniqueness at the DB level
        verbose_name="Church name",
        blank=False,
        null=False,
        help_text="Enter the name of the church (must be unique). Do not include the Ministry Name"
    )
    abbreviation = models.CharField(
        max_length=20,
        verbose_name="Abbreviation",
        blank=True,
        null=True,
        default=None
    )
    establishment_date = models.DateField(verbose_name="Establishment date", blank=True, null=True)
    country = CountryField(verbose_name="Country", blank=False, null=False)
    district = models.CharField(max_length=25, verbose_name="District", blank=True, null=True)
    county = models.CharField(max_length=25, verbose_name="County", blank=True, null=True)
    sub_county = models.CharField(max_length=25, verbose_name="Sub-county", blank=True, null=True)
    parish = models.CharField(max_length=25, verbose_name="Parish", blank=True, null=True)
    village = models.CharField(max_length=25, verbose_name="Village", blank=True, null=True)

    # Media
    photo = models.ImageField(
        upload_to='church_photos', blank=True, null=True, verbose_name="Photo"
    )

    latitude = models.FloatField(verbose_name="Latitude", blank=True, null=True)
    longitude = models.FloatField(verbose_name="Longitude", blank=True, null=True)

    # Audit fields
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Created at")
    created_by = models.ForeignKey(
        'auth.User', on_delete=models.SET_NULL, null=True, blank=True, verbose_name="Created by"
    )
    updated_at = models.DateTimeField(auto_now=True, verbose_name="Updated at")
    updated_by = models.ForeignKey(
        'auth.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+', verbose_name="Updated by"
    )

    class Meta:
        verbose_name = "Church"
        verbose_name_plural = "Churches"
        ordering = ['name', 'country', 'district', 'county', 'sub_county', 'parish', 'village']
        # Previous composite uniqueness (name, village, parish) removed in favor of global
        # uniqueness on name. If legacy duplicates exist, migration will fail and must be
        # resolved manually (rename or merge records) before applying.
        constraints = []
        indexes = [
            models.Index(fields=['name']),
            models.Index(fields=['country']),
            models.Index(fields=['district']),
            models.Index(fields=['county']),
            models.Index(fields=['sub_county']),
            models.Index(fields=['parish']),
            models.Index(fields=['village']),
        ]

    def clean(self):
        """Custom validation for image size/format and Google Maps URL domain/path."""
        # Validate photo size & extension
        if self.photo and hasattr(self.photo, 'size'):
            if self.photo.size > MAX_IMAGE_SIZE_BYTES:
                raise ValidationError({'photo': "Image file too large (max 3 MB)."})
            valid_exts = {'.jpg', '.jpeg', '.png', '.gif', '.webp'}
            name_lower = (self.photo.name or '').lower()
            if not any(name_lower.endswith(ext) for ext in valid_exts):
                raise ValidationError({'photo': "Unsupported image format. Use JPG, JPEG, PNG, GIF, or WEBP."})

        # Latitude / Longitude range validation (if provided)
        if self.latitude is not None:
            try:
                if not (-90 <= float(self.latitude) <= 90):
                    raise ValidationError({'latitude': 'Latitude must be between -90 and 90.'})
            except (TypeError, ValueError):  # pragma: no cover - defensive
                raise ValidationError({'latitude': 'Latitude must be a number.'})
        if self.longitude is not None:
            try:
                if not (-180 <= float(self.longitude) <= 180):
                    raise ValidationError({'longitude': 'Longitude must be between -180 and 180.'})
            except (TypeError, ValueError):  # pragma: no cover - defensive
                raise ValidationError({'longitude': 'Longitude must be a number.'})

    # (google_maps_link removed; validation no longer needed)

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        """Custom save method to perform additional actions before saving."""
        self.district = self.district.capitalize() if self.district else None
        self.county = self.county.capitalize() if self.county else None
        self.sub_county = self.sub_county.capitalize() if self.sub_county else None
        self.parish = self.parish.capitalize() if self.parish else None
        self.village = self.village.capitalize() if self.village else None
        self.name = self.name.capitalize() if self.name else None
        # Automatically set the abbreviation if not provided
        if not self.abbreviation and self.name:
            first_letter = self.name.strip()[0].upper()
            self.abbreviation = f"{first_letter}-ECCWCC"
        super().save(*args, **kwargs)


class HouseHold(models.Model):
    """Model representing a household within a church."""
    church = models.ForeignKey(
        Church, 
        on_delete=models.CASCADE, 
        related_name='households', 
        verbose_name="Church", 
        help_text="The church this household belongs to",
        blank=False,
        null=False
    )
    head_of_household = models.CharField(
        max_length=50, 
        verbose_name="Head of Household", 
        help_text="Full name of the head of the household",
        blank=False,
        null=False
    )
    village = models.CharField(
        max_length=50, 
        verbose_name="Village", 
        blank=True, 
        null=True, 
        help_text="Village where the household is located"
    )
    hh_number = models.CharField(
        max_length=50, 
        verbose_name="Household Number", 
        blank=True, 
        null=True, 
        editable=False
    )

    created_by = models.ForeignKey(
        'auth.User', on_delete=models.SET_NULL, null=True, blank=True, verbose_name="Created by"
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="Created at")
    updated_by = models.ForeignKey(
        'auth.User', on_delete=models.SET_NULL, null=True, blank=True, related_name='+', verbose_name="Updated by"
    )
    updated_at = models.DateTimeField(auto_now=True, verbose_name="Updated at")

    class Meta:
        verbose_name = "Household"
        verbose_name_plural = "Households"
        ordering = ['church', 'head_of_household']
        indexes = [
            models.Index(fields=['head_of_household']),
            models.Index(fields=['hh_number']),
            models.Index(fields=['village']),
            models.Index(fields=['church', 'hh_number']),
        ]
        constraints = [
            models.UniqueConstraint(fields=['hh_number'], name='unique_hh_number')
        ]

    def __str__(self):
        return f"{self.head_of_household}'s Household"

    def save(self, *args, **kwargs):
        if self.village:
            self.village = self.village.capitalize()
        # Format head_of_household as "First Letter Uppercase, rest lowercase" for each word
        if self.head_of_household:
            self.head_of_household = ' '.join(
                word.capitalize() for word in self.head_of_household.split()
            )
        # Auto-generate hh_number if not set
        if not self.hh_number and self.church and self.pk is None:
            church_name = self.church.name.upper()
            last_number = HouseHold.objects.filter(church=self.church).count() + 1
            self.hh_number = f"{church_name}/{last_number:04d}"
        super().save(*args, **kwargs)