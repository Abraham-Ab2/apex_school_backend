from django.db import models
from django.contrib.auth.models import User
from phonenumber_field.modelfields import PhoneNumberField
import os

class Roles(models.Model):
    """Model to define staff roles within the business."""
    role = models.CharField(
        max_length=100,
        blank=False,
        null=False,
        unique=True,
        help_text="Full name of the role, e.g., Head of Department"
    )
    role_abbr = models.CharField(
        max_length=50,
        blank=False,
        null=False,
        unique=True,
        help_text="Abbreviation of the role, e.g., H.O.D."
    )
    # NEW: track creator of the role (nullable for legacy records)
    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_roles',
        help_text="User who created this role"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        """Return string representation of the role."""
        return self.role

    def clean(self):
        """Normalize role to title case and role_abbr to H.O.D. format."""
        self.role = self.role.title()
        abbreviation_parts = self.role_abbr.replace('.', '').strip().upper()
        self.role_abbr = '.'.join(abbreviation_parts) + '.' if abbreviation_parts else ''

    def save(self, *args, **kwargs):
        """Validate and save the role."""
        self.full_clean()
        super().save(*args, **kwargs)

    class Meta:
        verbose_name = 'Role'
        verbose_name_plural = 'Roles'
        ordering = ['role']


class Profile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    role = models.ForeignKey(
        Roles,
        on_delete=models.CASCADE,
        null=False,
        blank=False,
        related_name='profiles',
        help_text="Role of the user in the business"
    )
    bio = models.TextField(max_length=500, blank=True)
    nin_number = models.CharField(max_length=15, blank=True, unique=True, null=True)
    phone1 = PhoneNumberField(region='UG', blank=False, null=False, unique=True)
    phone2 = PhoneNumberField(region='UG', blank=True)
    address = models.CharField(max_length=255, blank=True)
    date_of_birth = models.DateField(null=True, blank=True)
    profile_pic = models.ImageField(upload_to='profile_photos', blank=True, default='profile_photos/default.avif')
    must_change_password = models.BooleanField(default=False, help_text="If true, user must change password before accessing the system")
    status = models.CharField(
        max_length=20,
        choices=[
            ('active', 'Active'),
            ('suspended', 'Suspended')
        ],
        default='active',
        help_text="Status of the user profile"
    )
    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_profiles',
        help_text="User who created this profile"
    )
    updated_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='updated_profiles',
        help_text="User who last updated this profile"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    def __str__(self):
        return f"{self.user.username}'s Profile"
    
    def delete_profile_picture(self):
        """
        Safely delete the profile picture file from storage.
        """
        if self.profile_pic and self.profile_pic.name != 'profile_photos/default.avif':
            try:
                if hasattr(self.profile_pic, 'path') and os.path.isfile(self.profile_pic.path):
                    os.remove(self.profile_pic.path)
                    return True
            except Exception:
                pass
        return False
    
    def has_custom_picture(self):
        """
        Check if the profile has a custom picture (not the default).
        """
        return (self.profile_pic and 
                self.profile_pic.name and 
                self.profile_pic.name != 'profile_photos/default.avif')
    
    class Meta:
        verbose_name = 'Profile'
        verbose_name_plural = 'Profiles'
        ordering = ['-created_at']