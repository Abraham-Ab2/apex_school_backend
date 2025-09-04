from django.db import migrations

class Migration(migrations.Migration):
    dependencies = [
        ("churches", "0003_church_latitude_church_longitude"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="church",
            name="google_maps_link",
        ),
    ]
