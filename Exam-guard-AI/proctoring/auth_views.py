from django.shortcuts import render, redirect, get_object_or_404
from django.http import JsonResponse
from django.contrib import messages
from django.contrib.auth import authenticate, login as auth_login, logout as auth_logout
from django.contrib.auth.models import User
from django.views.decorators.csrf import csrf_exempt
from .models import Admin, Teacher, Student, UserProfile

# =========================================================
# ROLE-BASED AUTHENTICATION
# =========================================================

def home(request):
    """Home page with role selection"""
    return render(request, "home.html")

@csrf_exempt
def role_login(request):
    """Unified login endpoint - auto-detects user role"""
    if request.method == "POST":
        identifier = (request.POST.get('identifier') or request.POST.get('email') or '').strip()
        password = request.POST.get('password', '').strip()
        
        if not all([identifier, password]):
            return JsonResponse({
                "success": False,
                "error": "Email or college ID and password are required"
            })

        normalized_identifier = identifier.lower()
        user = authenticate(username=normalized_identifier, password=password)

        if not user:
            student = Student.objects.filter(student_id__iexact=identifier).select_related('user').first()
            if student and student.user:
                user = authenticate(username=student.user.username, password=password)
        
        if not user:
            return JsonResponse({
                "success": False,
                "error": "Invalid email / college ID or password"
            })
        
        # Auto-detect user role
        try:
            profile = UserProfile.objects.get(user=user)
            
            if profile.role == 'admin':
                try:
                    admin = Admin.objects.get(profile=profile)
                except Admin.DoesNotExist:
                    raise Admin.DoesNotExist
                
                if not admin.is_active:
                    return JsonResponse({
                        "success": False,
                        "error": "Admin account is deactivated"
                    })
                
                # Login admin
                auth_login(request, user)
                
                return JsonResponse({
                    "success": True,
                    "role": "admin",
                    "user_name": admin.name,
                    "redirect_url": "/admin/dashboard/"
                })
                
            elif profile.role == 'teacher':
                try:
                    teacher = Teacher.objects.get(profile=profile)
                except Teacher.DoesNotExist:
                    raise Teacher.DoesNotExist
                
                if not teacher.is_active:
                    return JsonResponse({
                        "success": False,
                        "error": "Teacher account is deactivated"
                    })
                
                # Login teacher
                auth_login(request, user)
                
                return JsonResponse({
                    "success": True,
                    "role": "teacher",
                    "user_name": teacher.name,
                    "redirect_url": "/teacher/dashboard/"
                })
                
            elif profile.role == 'student':
                try:
                    student = Student.objects.get(profile=profile)
                except Student.DoesNotExist:
                    raise Student.DoesNotExist
                
                # Login student
                auth_login(request, user)
                
                return JsonResponse({
                    "success": True,
                    "role": "student",
                    "user_name": student.name,
                    "redirect_url": "/student/dashboard/"
                })
                
            else:
                return JsonResponse({
                    "success": False,
                    "error": "Invalid user role"
                })
                
        except UserProfile.DoesNotExist:
            return JsonResponse({
                "success": False,
                "error": "User profile not found"
            })
        except (Admin.DoesNotExist, Teacher.DoesNotExist, Student.DoesNotExist):
            return JsonResponse({
                "success": False,
                "error": "User account not properly configured"
            })
        except Exception as e:
            return JsonResponse({
                "success": False,
                "error": f"Login failed: {str(e)}"
            })
    
    return JsonResponse({
        "success": False,
        "error": "Invalid request method"
    })

def logout_view(request):
    """Unified logout for all roles"""
    auth_logout(request)
    return redirect("home")
