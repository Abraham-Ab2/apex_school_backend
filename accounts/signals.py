from django.db.models.signals import post_save, pre_delete
from django.dispatch import receiver
from django.contrib.auth.models import User, Group
from .models import Profile, Roles
import logging
import os
from .utils import (
    pluralize_role_name,
    assign_user_role_group,
    singularize_group_name,
    generate_role_abbr,
)
from django.conf import settings

logger = logging.getLogger(__name__)


@receiver(post_save, sender=User)
def create_user_profile(sender, instance, created, **kwargs):
    """
    Automatically create a Profile when a new User is created outside the normal form flow.
    This signal ensures that every User has a corresponding Profile when created via admin, shell, etc.
    """
    if created:
        # Check if profile already exists (could be created by form)
        try:
            if hasattr(instance, 'profile') and instance.profile:
                return
        except Profile.DoesNotExist:
            pass
            
        # Check if user was created through our form (has specific attributes)
        # If it's from our form, skip signal creation as form handles it
        if hasattr(instance, '_skip_profile_creation'):
            return
            
        try:
            # Get the first available role as default
            default_role = Roles.objects.first()
            if not default_role:
                logger.warning(f"No roles available when creating profile for user {instance.username}")
                return
            
            # Generate unique identifiers to avoid constraints
            import uuid
            unique_suffix = uuid.uuid4().hex[:8].upper()
            
            # Create profile with minimal required data
            Profile.objects.create(
                user=instance,
                role=default_role,
                bio=f'Profile auto-created for {instance.get_full_name() or instance.username}',
                nin_number=None,  # Use None instead of string to avoid unique constraint
                phone1=f'+25670{unique_suffix[:7]}',  # Unique phone 
                status='active'
            )
            logger.info(f"Profile automatically created for user {instance.username}")
            
        except Exception as e:
            logger.error(f"Failed to create profile for user {instance.username}: {e}")


@receiver(post_save, sender=User)
def save_user_profile(sender, instance, **kwargs):
    """
    Save the user profile when the user is saved.
    This ensures the profile is always saved when the user is updated.
    """
    try:
        if hasattr(instance, 'profile') and instance.profile:
            instance.profile.save()
    except Profile.DoesNotExist:
        # If profile doesn't exist, the create_user_profile signal will handle it
        pass
    except Exception as e:
        logger.error(f"Failed to save profile for user {instance.username}: {e}")


@receiver(pre_delete, sender=Profile)
def delete_profile_picture(sender, instance, **kwargs):
    """
    Delete the profile picture file when a Profile is deleted.
    This ensures that profile pictures are cleaned up from storage.
    """
    try:
        if instance.has_custom_picture():
            if instance.delete_profile_picture():
                logger.info(f"Deleted profile picture: {instance.profile_pic.name} for user {instance.user.username}")
            else:
                logger.warning(f"Could not delete profile picture for user {instance.user.username}")
    except Exception as e:
        logger.error(f"Error deleting profile picture for user {instance.user.username}: {e}")


@receiver(pre_delete, sender=User)
def cleanup_user_data(sender, instance, **kwargs):
    """
    Clean up user-related data before user deletion.
    This ensures comprehensive cleanup when a user is deleted.
    """
    try:
        username = instance.username
        logger.info(f"Starting cleanup for user: {username}")
        
        # The profile picture deletion will be handled by the Profile pre_delete signal
        # since User deletion cascades to Profile deletion
        
        # Log the deletion for audit purposes
        logger.info(f"User '{username}' is being deleted")
        
    except Exception as e:
        logger.error(f"Error during user cleanup: {e}")


@receiver(post_save, sender=Profile)
def sync_user_role_group(sender, instance: Profile, created, **kwargs):
    """Ensure the user's auth Group reflects their business role.

    Strategy:
    1. Derive group name from role (append 's' unless already ends with 's').
    2. Create group if missing.
    3. Remove user from other role-derived groups.
    4. Add user to target group.
    """
    try:
        role_name = instance.role.role.strip() if instance.role and instance.role.role else None
        if not role_name:
            return

        # Derive target group name & ensure group exists
        group_name = pluralize_role_name(role_name)
        target_group, _created = Group.objects.get_or_create(name=group_name)

        user = instance.user

        # Determine other role group names to remove (pluralized forms)
        other_roles = Roles.objects.exclude(pk=instance.role_id).values_list('role', flat=True)
        other_group_names = [pluralize_role_name(r.strip()) for r in other_roles if r and r.strip()]
        if other_group_names:
            stale_groups = Group.objects.filter(name__in=other_group_names)
            if stale_groups.exists():
                user.groups.remove(*stale_groups)

        assign_user_role_group(instance)  # idempotent add
        logger.info(
            f"Ensured user '{user.username}' belongs to group '{target_group.name}' for role '{role_name}'"
        )
    except Exception as e:
        logger.error(
            f"Failed to sync role group for user '{getattr(instance.user, 'username', 'unknown')}' : {e}"
        )


@receiver(post_save, sender=Group)
def ensure_role_for_group(sender, instance: Group, created, **kwargs):
    """When a new auth Group is created (e.g., 'Cleaners'), ensure a singular Role ('Cleaner') exists.

    Idempotent: if matching Role exists (case-insensitive), do nothing.
    Matching strategy:
      1. Singularize group name via heuristic.
      2. Compare against existing Roles.role case-insensitively.
      3. Create Role with generated abbreviation if missing.
    Skips if group appears to already be a pluralized version of an existing role.
    """
    if not created:
        return
    # Allow serializers or other code paths to suppress automatic role creation
    if getattr(instance, '_skip_auto_role_signal', False):
        return
    try:
        group_name = (instance.name or '').strip()
        if not group_name:
            return
        # Derive candidate singular role name
        candidate = singularize_group_name(group_name)
        if not candidate:
            return
        # If plural of candidate already equals group name (case-insensitive), we accept.
        if pluralize_role_name(candidate).lower() != group_name.lower():
            # The group may already be singular or irregular; still proceed.
            pass

        from .models import Roles  # local import to avoid circular at import time
        # Check for existing role (case-insensitive)
        if Roles.objects.filter(role__iexact=candidate).exists():
            return
        # Generate base abbreviation from the original group name (e.g., 'Cleaners' -> 'cns')
        raw_abbr = generate_role_abbr(group_name)

        def format_abbr(s: str) -> str:
            letters = ''.join(ch for ch in (s or '') if ch.isalpha())
            if not letters:
                return ''
            return '.'.join(letters.upper()) + '.'

        formatted = format_abbr(raw_abbr)
        base_raw = raw_abbr
        counter = 2
        # Ensure uniqueness against formatted stored value
        while formatted and Roles.objects.filter(role_abbr__iexact=formatted).exists():
            raw_variant = f"{base_raw}{counter}"
            formatted = format_abbr(raw_variant)
            counter += 1
            if counter > 50:  # safety break
                break
        role_obj = Roles.objects.create(role=candidate, role_abbr=formatted)
        logger.info(
            f"Auto-created Role '{role_obj.role}' (abbr: {role_obj.role_abbr}) for new Group '{group_name}'"
        )
    except Exception as e:
        logger.error(f"Failed to auto-create Role for Group '{getattr(instance, 'name', 'unknown')}': {e}")


@receiver(pre_delete, sender=Group)
def delete_corresponding_role(sender, instance: Group, **kwargs):
    """Delete the singular Role when its Group is deleted (if safe).

    Safety conditions:
      - Derive singular candidate; locate Role (case-insensitive).
      - Only delete if role exists AND has zero linked profiles to avoid cascading user data deletion.
    """
    try:
        group_name = (instance.name or '').strip()
        if not group_name:
            return
        candidate = singularize_group_name(group_name)
        if not candidate:
            return
        from .models import Roles
        try:
            role = Roles.objects.get(role__iexact=candidate)
        except Roles.DoesNotExist:
            return
        # Check if any profiles linked; if none, delete role
        if role.profiles.exists():
            logger.info(
                f"Skipping deletion of Role '{role.role}' because it still has {role.profiles.count()} profile(s)"
            )
            return
        role.delete()
        logger.info(
            f"Deleted Role '{candidate}' after Group '{group_name}' removal (no linked profiles)."
        )
    except Exception as e:
        logger.error(f"Failed to delete corresponding Role for Group '{getattr(instance, 'name', 'unknown')}': {e}")