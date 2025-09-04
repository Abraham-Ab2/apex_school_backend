from django.db import migrations, models
from django.conf import settings

class Migration(migrations.Migration):
    dependencies = [
        ('accounts', '0002_profile_must_change_password'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='roles',
            name='created_by',
            field=models.ForeignKey(null=True, blank=True, on_delete=models.deletion.SET_NULL, related_name='created_roles', help_text='User who created this role', to=settings.AUTH_USER_MODEL),
        ),
    ]
