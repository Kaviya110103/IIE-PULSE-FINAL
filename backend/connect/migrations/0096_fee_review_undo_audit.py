from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [('connect', '0095_student_batch_pause'), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [
        migrations.AddField(model_name='feetransaction', name='payment_request', field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='recorded_transactions', to='connect.feepaymentrequest')),
        migrations.AddField(model_name='feetransaction', name='voided_at', field=models.DateTimeField(blank=True, null=True)),
        migrations.AddField(model_name='feetransaction', name='voided_by', field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='voided_fee_transactions', to=settings.AUTH_USER_MODEL)),
        migrations.CreateModel(name='FeePaymentReviewEvent', fields=[
            ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
            ('action', models.CharField(max_length=24)),
            ('from_status', models.CharField(max_length=20)),
            ('to_status', models.CharField(max_length=20)),
            ('amount', models.DecimalField(decimal_places=2, max_digits=10)),
            ('previous_reviewed_at', models.DateTimeField(blank=True, null=True)),
            ('created_at', models.DateTimeField(auto_now_add=True)),
            ('payment_request', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='review_events', to='connect.feepaymentrequest')),
            ('actor', models.ForeignKey(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='fee_review_events', to=settings.AUTH_USER_MODEL)),
            ('transaction', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='review_events', to='connect.feetransaction')),
            ('previous_reviewed_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
        ], options={'ordering': ['created_at', 'id']}),
    ]
