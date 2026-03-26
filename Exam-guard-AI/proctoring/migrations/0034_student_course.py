from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("proctoring", "0033_student_id_review_workflow"),
    ]

    operations = [
        migrations.AddField(
            model_name="student",
            name="course",
            field=models.CharField(
                blank=True,
                help_text="Program or course name",
                max_length=150,
                null=True,
            ),
        ),
    ]
