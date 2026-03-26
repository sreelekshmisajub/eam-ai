from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("proctoring", "0030_student_department_and_stage"),
    ]

    operations = [
        migrations.AddField(
            model_name="exam",
            name="department",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="exam_papers",
                to="proctoring.department",
            ),
        ),
        migrations.AddField(
            model_name="question",
            name="teacher",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="questions",
                to="proctoring.teacher",
            ),
        ),
        migrations.AddField(
            model_name="question",
            name="topic",
            field=models.CharField(blank=True, max_length=120, null=True),
        ),
    ]
