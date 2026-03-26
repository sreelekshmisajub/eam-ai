from django.db import migrations, models
import django.db.models.deletion


def seed_id_proof_status(apps, schema_editor):
    Student = apps.get_model("proctoring", "Student")
    students_with_proof = Student.objects.exclude(id_proof="").exclude(id_proof__isnull=True)
    students_with_proof.update(id_proof_status="pending")


class Migration(migrations.Migration):

    dependencies = [
        ("proctoring", "0032_student_id_proof"),
    ]

    operations = [
        migrations.AddField(
            model_name="student",
            name="id_proof_review_notes",
            field=models.TextField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="student",
            name="id_proof_reviewed_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="student",
            name="id_proof_reviewed_by",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="verified_students",
                to="proctoring.admin",
            ),
        ),
        migrations.AddField(
            model_name="student",
            name="id_proof_status",
            field=models.CharField(
                choices=[
                    ("not_uploaded", "Not Uploaded"),
                    ("pending", "Pending Review"),
                    ("approved", "Approved"),
                    ("rejected", "Rejected"),
                ],
                default="not_uploaded",
                max_length=20,
            ),
        ),
        migrations.RunPython(seed_id_proof_status, migrations.RunPython.noop),
    ]
