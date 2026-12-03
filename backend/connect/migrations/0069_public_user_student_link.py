from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [('connect', '0068_public_user_legal_consent')]
    operations = [migrations.AddField(
        model_name='publicuser', name='enrolled_student',
        field=models.OneToOneField(blank=True, null=True,
            on_delete=django.db.models.deletion.SET_NULL,
            related_name='public_registration', to='connect.students'),
    )]
