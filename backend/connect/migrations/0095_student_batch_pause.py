from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ('connect', '0094_fee_four_installments'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [migrations.CreateModel(
        name='StudentBatchPause',
        fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('kind', models.CharField(choices=[('hold', 'Hold'), ('long_leave', 'Long Leave')], max_length=16)),
            ('reason', models.TextField(blank=True, default='')),
            ('start_date', models.DateField()),
            ('duration_days', models.PositiveIntegerField(blank=True, null=True)),
            ('end_date', models.DateField(blank=True, null=True)),
            ('created_at', models.DateTimeField(auto_now_add=True)),
            ('reactivated_at', models.DateTimeField(blank=True, null=True)),
            ('active_key', models.CharField(blank=True, max_length=80, null=True, unique=True)),
            ('student', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='batch_pauses', to='connect.students')),
            ('batch', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='student_pauses', to='connect.batches')),
            ('trainer', models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='student_pauses', to='connect.employee')),
            ('created_by', models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='created_student_pauses', to=settings.AUTH_USER_MODEL)),
            ('reactivated_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='reactivated_student_pauses', to=settings.AUTH_USER_MODEL)),
        ],
        options={'ordering': ['-created_at', '-id'], 'indexes': [models.Index(fields=['kind', 'reactivated_at'], name='student_pause_kind_active')]},
    )]
