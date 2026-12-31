from django.db import migrations

ROOT_SLUG = 'noticeboard'


def mark_existing_categories(apps, schema_editor):
    """
    Keep every existing noticeboard category out of FCM topics
    """

    Category = apps.get_model('categories', 'Category')
    for category in Category.objects.filter(slug__startswith=ROOT_SLUG):
        slug = category.slug
        if slug != ROOT_SLUG and not slug.startswith(f'{ROOT_SLUG}__'):
            continue

        meta = category.meta or {}
        if meta.get('fcmTopic') is False:
            continue

        category.meta = {**meta, 'fcmTopic': False}
        category.save(update_fields=['meta'])


class Migration(migrations.Migration):

    dependencies = [
        ('noticeboard', '0002_expirednotice_notice_created_on'),
        ('categories', '0002_category_meta'),
    ]

    operations = [
        migrations.RunPython(
            mark_existing_categories, migrations.RunPython.noop
        ),
    ]
