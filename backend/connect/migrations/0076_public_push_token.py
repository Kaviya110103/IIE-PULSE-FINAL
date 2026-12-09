from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [('connect', '0075_student_push_token')]

    operations = [
        migrations.CreateModel(
            name='PublicPushToken',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('token', models.CharField(max_length=255, unique=True)),
                ('platform', models.CharField(blank=True, max_length=10)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('public_user', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='mobile_push_tokens', to='connect.publicuser')),
            ],
        ),
    ]
