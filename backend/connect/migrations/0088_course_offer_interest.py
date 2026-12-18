from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [('connect', '0087_course_offer')]

    operations = [
        migrations.CreateModel(
            name='CourseOfferInterest',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('offer', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='interests', to='connect.courseoffer')),
                ('student', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, to='connect.students')),
                ('public_user', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, to='connect.publicuser')),
            ],
            options={'db_table': 'course_offer_interests'},
        ),
        migrations.AddConstraint(model_name='courseofferinterest', constraint=models.UniqueConstraint(fields=('offer', 'student'), name='unique_student_offer_interest')),
        migrations.AddConstraint(model_name='courseofferinterest', constraint=models.UniqueConstraint(fields=('offer', 'public_user'), name='unique_public_offer_interest')),
        migrations.AddConstraint(model_name='courseofferinterest', constraint=models.CheckConstraint(check=(models.Q(student__isnull=False, public_user__isnull=True) | models.Q(student__isnull=True, public_user__isnull=False)), name='one_learner_per_offer_interest')),
    ]
