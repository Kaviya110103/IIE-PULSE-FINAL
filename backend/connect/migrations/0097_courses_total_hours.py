from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('connect', '0096_fee_review_undo_audit')]

    operations = [
        migrations.AddField(
            model_name='courses',
            name='total_hours',
            field=models.PositiveIntegerField(blank=True, null=True, validators=[MinValueValidator(1), MaxValueValidator(99999999)]),
        ),
    ]
