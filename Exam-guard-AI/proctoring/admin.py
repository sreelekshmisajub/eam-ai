from django.contrib import admin
from .models import (
    Student,
    LocationTracking,
    Exam,
    CheatingEvent,
    CheatingImage,
    CheatingAudio,
)

# ---------------------------
# Student Admin
# ---------------------------
@admin.register(Student)
class StudentAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "email", "timestamp", "feedback")
    search_fields = ("name", "email")
    list_filter = ("timestamp",)


# ---------------------------
# Location Tracking Admin
# ---------------------------
@admin.register(LocationTracking)
class LocationTrackingAdmin(admin.ModelAdmin):
    list_display = ("id", "student", "latitude", "longitude", "timestamp")
    list_filter = ("timestamp",)


# ---------------------------
# Exam Admin (FIXED)
# ---------------------------
@admin.register(Exam)
class ExamAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "exam_name",
        "student",
        "status",
        "total_questions",
        "percentage_score",
    )

    list_filter = ("status",)
    search_fields = ("exam_name", "student__name", "student__email")


# ---------------------------
# Cheating Event Admin
# ---------------------------
@admin.register(CheatingEvent)
class CheatingEventAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "student",
        "event_type",
        "cheating_flag",
        "tab_switch_count",
        "timestamp",
    )
    list_filter = ("event_type", "cheating_flag", "timestamp")


# ---------------------------
# Cheating Image Admin
# ---------------------------
@admin.register(CheatingImage)
class CheatingImageAdmin(admin.ModelAdmin):
    list_display = ("id", "get_student", "timestamp")

    def get_student(self, obj):
        return obj.event.student

    get_student.short_description = "Student"


# ---------------------------
# Cheating Audio Admin
# ---------------------------
@admin.register(CheatingAudio)
class CheatingAudioAdmin(admin.ModelAdmin):
    list_display = ("id", "get_student", "timestamp")

    def get_student(self, obj):
        return obj.event.student

    get_student.short_description = "Student"
