from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('connect', '0093_completedstudent_certificate_course_label_and_more')]

    operations = [
        migrations.AddField(
            model_name=model, name=name, field=field,
        )
        for model in ('studentcourseenrollment', 'feepayment')
        for name, field in (
            ('installment_3_amount', models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)),
            ('installment_4_due_date', models.DateField(null=True, blank=True)),
        )
    ]
