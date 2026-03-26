from django.core.management.base import BaseCommand
from proctoring.models import Department

class Command(BaseCommand):
    help = 'Create sample departments for testing'

    def handle(self, *args, **options):
        departments_data = [
            {'name': 'Computer Science', 'description': 'Computer Science and Engineering'},
            {'name': 'Mathematics', 'description': 'Mathematics Department'},
            {'name': 'Physics', 'description': 'Physics Department'},
            {'name': 'Chemistry', 'description': 'Chemistry Department'},
            {'name': 'Biology', 'description': 'Biology Department'},
        ]
        
        created_count = 0
        for dept_data in departments_data:
            if not Department.objects.filter(name=dept_data['name']).exists():
                dept = Department.objects.create(**dept_data)
                created_count += 1
                self.stdout.write(self.style.SUCCESS(f'Created department: {dept.name}'))
            else:
                self.stdout.write(self.style.WARNING(f'Department already exists: {dept_data["name"]}'))
        
        total_count = Department.objects.count()
        self.stdout.write(self.style.SUCCESS(f'Successfully created {created_count} new departments. Total departments: {total_count}'))
