# PowerShell script to run Django migrations
Set-Location "C:\Users\ADMIN\Desktop\Exam guard AI\Exam-Proctoring-System\Exam-guard-AI"

# Activate virtual environment
.\venv\Scripts\Activate.ps1

# Run migrations
python manage.py makemigrations
python manage.py migrate

Write-Host "Migrations completed successfully!"
