from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("proctoring", "0029_exam_configuration_and_baseline_fix"),
    ]

    operations = [
        migrations.AddField(
            model_name="student",
            name="academic_stage",
            field=models.CharField(
                blank=True,
                help_text="Current year or semester",
                max_length=50,
                null=True,
            ),
        ),
        migrations.AddField(
            model_name="student",
            name="department",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="students",
                to="proctoring.department",
            ),
        ),
    ]
