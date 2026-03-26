from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("proctoring", "0031_exam_department_question_teacher_topic"),
    ]

    operations = [
        migrations.AddField(
            model_name="student",
            name="id_proof",
            field=models.FileField(blank=True, null=True, upload_to="student_ids/"),
        ),
    ]
