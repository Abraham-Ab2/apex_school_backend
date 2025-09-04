from django.db import models
from django.conf import settings

# Create your models here.
class EducationLevel(models.Model):
    name = models.CharField(
        max_length=50,
        blank=False,
        null=False
    )
    short_name = models.CharField(
        max_length=10,
        blank=False,
        null=False
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='education_levels'
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='education_levels_updated'
    )
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        if user:
            # On creation set created_by; always set updated_by
            if not self.id:
                self.created_by = user
            self.updated_by = user
        if self.name:
            self.name = ' '.join(word.capitalize() for word in self.name.split())
        # Only derive short_name if not explicitly provided / is blank
        self.short_name = self.short_name.upper()
        super().save(*args, **kwargs)
        
    class Meta:
        verbose_name = "Education Level"
        verbose_name_plural = "Education Levels"
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(fields=['name'], name='unique_education_level_name'),
            models.UniqueConstraint(fields=['short_name'], name='unique_education_level_short_name'),
        ]