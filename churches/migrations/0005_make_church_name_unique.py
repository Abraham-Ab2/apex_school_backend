from django.db import migrations, models


def check_duplicates(apps, schema_editor):
    """Abort migration with a helpful message if duplicate names exist.

    We avoid auto-renaming to prevent unintended data changes. The admin/user
    must resolve duplicates manually before re-running migrations.
    """
    Church = apps.get_model('churches', 'Church')
    from django.db.models import Count
    dups = (
        Church.objects.values('name')
        .annotate(c=Count('id'))
        .filter(c__gt=1)
    )
    if dups.exists():
        names = ', '.join(sorted([d['name'] for d in dups][:10]))
        raise RuntimeError(
            f"Cannot enforce unique Church.name while duplicates exist. Duplicate names (sample): {names}. "
            f"Please merge/rename duplicates then re-run migrations."
        )


class Migration(migrations.Migration):
    dependencies = [
        ("churches", "0004_remove_church_google_maps_link"),
    ]

    operations = [
        migrations.RunPython(check_duplicates, migrations.RunPython.noop),
        migrations.RemoveConstraint(
            model_name="church",
            name="unique_church_name_village_parish",
        ),
        migrations.AlterField(
            model_name="church",
            name="name",
            field=models.CharField(
                max_length=25,
                unique=True,
                verbose_name="Church name",
                help_text="Enter the name of the church (must be unique). Do not include the Ministry Name",
            ),
        ),
    ]
