from django.shortcuts import render, redirect, get_object_or_404
from django.http import JsonResponse, StreamingHttpResponse, HttpResponse, HttpResponseForbidden
from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.auth import authenticate, login as auth_login, logout as auth_logout
from django.contrib.auth.models import User
from django.contrib.auth.hashers import make_password
from django.views.decorators.csrf import csrf_exempt
from django.core.files.base import ContentFile
from django.conf import settings
from django.utils import timezone

import cv2
import json
import base64
import numpy as np
import threading
import logging
import os
import time
from functools import lru_cache

from .face_utils import (
    assess_face_capture,
    count_detected_faces,
    decode_base64_image,
    extract_face_signature,
    verify_face_match,
)
from .models import (
    Admin,
    BehavioralAnomaly,
    BehavioralBaseline,
    Department,
    Student,
    Exam,
    CheatingEvent,
    Teacher,
    LocationTracking,
    Question,
    StudentAnswer,
    UserProfile,
    CheatingAudio,
    get_india_time,
)
from .system_config import get_system_config, save_system_config

# =========================================================
# GLOBALS (PROCTORING CONTROL)
# =========================================================
logger = logging.getLogger(__name__)
stop_event = threading.Event()
# Timing settings
_system_defaults = get_system_config()
max_warnings = _system_defaults["max_warnings"]
VIOLATION_GRACE_PERIOD = _system_defaults["grace_period"]  # 5 seconds grace period
DETECTION_COOLDOWN = _system_defaults["cooldown"]  # 3 seconds cooldown
WARNING_MESSAGE_DELAY = 1  # Reduce delay for snappier UI


def is_admin_user(user):
    return user.is_authenticated and Admin.objects.filter(user=user, is_active=True).exists()


def is_teacher_user(user):
    return user.is_authenticated and Teacher.objects.filter(user=user, is_active=True).exists()


def is_student_user(user):
    return user.is_authenticated and Student.objects.filter(user=user).exists()


def _normalize_exam_text(value):
    return " ".join((value or "").strip().lower().split())


def get_question_source_exam(request, attempt):
    """Resolve the paper template that owns the questions for an attempt."""
    paper_id = request.session.get(f'paper_for_attempt_{attempt.id}')
    if paper_id:
        paper = Exam.objects.filter(id=paper_id, student__isnull=True).first()
        if paper:
            return paper

    paper = Exam.objects.filter(
        exam_name=attempt.exam_name,
        teacher=attempt.teacher,
        student__isnull=True,
    ).order_by('-created_at').first()
    if paper:
        return paper

    return attempt if attempt.questions.exists() else None

# Load face cascade classifier
face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml')

# Load object detection model (using pre-trained COCO model for general object detection)
try:
    # Try to load YOLO or other object detection model
    # For now, we'll use contour-based detection for electronic devices
    object_detection_enabled = True
except:
    object_detection_enabled = False
    logger.warning("Object detection model not loaded, using basic detection")


@lru_cache(maxsize=1)
def _audio_analyzer():
    try:
        from .ml_models.audio_detection import analyze_audio_level
        return analyze_audio_level
    except Exception as exc:  # pragma: no cover - optional dependency path
        logger.warning("Audio analysis helper unavailable: %s", exc)
        return None


@lru_cache(maxsize=1)
def _gaze_analyzer():
    try:
        from .ml_models.gaze_tracking import gaze_tracking
        return gaze_tracking
    except Exception as exc:  # pragma: no cover - optional dependency path
        logger.warning("Gaze tracking helper unavailable: %s", exc)
        return None


@lru_cache(maxsize=1)
def _object_detector():
    try:
        from .ml_models.object_detection import detectObject
        return detectObject
    except Exception as exc:  # pragma: no cover - optional dependency path
        logger.warning("Object detection helper unavailable: %s", exc)
        return None

# =========================================================
# ELECTRONIC DEVICE DETECTION
# =========================================================
def detect_electronic_devices(frame):
    """
    Detect potential electronic devices using contour analysis and shape detection
    This is a simplified approach - in production, you'd use trained ML models
    """
    detected_devices = []
    
    # Convert to grayscale
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    
    # Apply Gaussian blur to reduce noise
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    
    # Edge detection
    edges = cv2.Canny(blurred, 50, 150)
    
    # Find contours
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    
    for contour in contours:
        # Filter small contours
        area = cv2.contourArea(contour)
        if area < 1000:  # Skip very small objects
            continue
            
        # Get bounding rectangle
        x, y, w, h = cv2.boundingRect(contour)
        aspect_ratio = w / h
        
        # Check for rectangular shapes typical of electronic devices
        if aspect_ratio > 0.5 and aspect_ratio < 3.0:  # Reasonable aspect ratio
            # Check if it's a screen-like object (bright in center)
            roi = frame[y:y+h, x:x+w]
            if roi.size > 0:
                # Calculate brightness in center region
                center_x, center_y = w//4, h//4
                center_roi = roi[center_y:center_y*3, center_x:center_x*3]
                if center_roi.size > 0:
                    brightness = cv2.mean(center_roi)[0]
                    
                    # Screens are typically bright
                    if brightness > 100:
                        device_type = "Electronic Device"
                        
                        # Additional heuristics for specific device types
                        if aspect_ratio > 1.5:
                            device_type = "Phone/Tablet"
                        elif w > 200:
                            device_type = "Laptop/Monitor"
                        elif aspect_ratio < 1.2:
                            device_type = "Calculator"
                            
                        detected_devices.append({
                            'type': device_type,
                            'bbox': (x, y, w, h),
                            'confidence': min(brightness / 255.0, 1.0)
                        })
    
    return detected_devices


def run_audio_analysis(audio_level, microphone_ready):
    analyzer = _audio_analyzer()
    if analyzer is None:
        return {
            "audio_detected": False,
            "level": 0.0,
            "threshold": 0.14,
            "reason": "unavailable",
            "severity": "low",
            "available": False,
        }

    result = analyzer(audio_level, microphone_ready=microphone_ready)
    result["available"] = True
    return result


def run_gaze_analysis(frame):
    analyzer = _gaze_analyzer()
    if analyzer is None:
        return {
            "gaze": "center",
            "away": False,
            "confidence": 0.0,
            "available": False,
        }

    try:
        return analyzer(frame)
    except Exception as exc:  # pragma: no cover - optional runtime dependency
        logger.warning("Gaze analysis failed: %s", exc)
        return {
            "gaze": "center",
            "away": False,
            "confidence": 0.0,
            "available": False,
        }


def run_object_detection(frame):
    detector = _object_detector()
    if detector is None:
        return {
            "available": False,
            "labels": [],
            "person_count": 0,
            "detected_objects": [],
        }

    try:
        labels, _, person_count, detected_objects = detector(frame)
        return {
            "available": True,
            "labels": labels,
            "person_count": person_count,
            "detected_objects": detected_objects,
        }
    except Exception as exc:  # pragma: no cover - optional runtime dependency
        logger.warning("Object detection failed: %s", exc)
        return {
            "available": False,
            "labels": [],
            "person_count": 0,
            "detected_objects": [],
        }


def build_violation_details(frame, exam_rules=None, audio_level=None, microphone_ready=None):
    """Inspect a frame and return face/device/audio observations and violation labels."""
    exam_rules = exam_rules or {}
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    faces = face_cascade.detectMultiScale(gray, 1.1, 4)
    electronic_devices = detect_electronic_devices(frame)
    object_result = run_object_detection(frame) if exam_rules.get("webcam_required", True) else {
        "available": False,
        "labels": [],
        "person_count": 0,
        "detected_objects": [],
    }
    restricted_objects = [
        item for item in object_result.get("detected_objects", [])
        if item in {"cell phone", "book"}
    ]
    gaze_result = (
        run_gaze_analysis(frame)
        if exam_rules.get("webcam_required", True) and len(faces) == 1
        else {"gaze": "center", "away": False, "confidence": 0.0, "available": False}
    )
    audio_result = (
        run_audio_analysis(audio_level, microphone_ready)
        if exam_rules.get("audio_monitoring")
        else {
            "audio_detected": False,
            "level": 0.0,
            "threshold": 0.14,
            "reason": "disabled",
            "severity": "low",
            "available": False,
        }
    )

    violations = []
    if len(faces) > 1:
        violations.append(f"Multiple people: {len(faces)} detected")
    elif len(faces) == 0:
        violations.append("No person detected")

    if electronic_devices:
        device_types = [device['type'] for device in electronic_devices]
        violations.append(f"Unauthorized devices: {', '.join(device_types)}")

    if restricted_objects:
        violations.append(f"Restricted objects detected: {', '.join(sorted(set(restricted_objects)))}")

    if object_result.get("person_count", 0) > max(len(faces), 1) and len(faces) <= 1:
        violations.append(f"Multiple people: {object_result['person_count']} detected")

    if gaze_result.get("away"):
        violations.append(f"Looking away from screen ({gaze_result['gaze']})")

    if audio_result.get("audio_detected"):
        if audio_result.get("reason") == "microphone_unavailable":
            violations.append("Microphone access unavailable")
        else:
            violations.append("Audio anomaly detected")

    detected_objects = [device["type"] for device in electronic_devices] + restricted_objects
    return {
        "faces": faces,
        "electronic_devices": electronic_devices,
        "violations": violations,
        "gaze_result": gaze_result,
        "audio_result": audio_result,
        "object_result": object_result,
        "detected_objects": sorted(set(detected_objects)),
    }


def save_event_image(event, frame):
    """Persist a captured evidence frame for a cheating event."""
    ret, img_encoded = cv2.imencode('.jpg', frame)
    if not ret:
        return

    from .models import CheatingImage

    content = ContentFile(img_encoded.tobytes())
    image_record = CheatingImage.objects.create(event=event)
    image_record.image.save(f"violation_{event.id}.jpg", content, save=True)


def process_proctoring_frame(student, exam, frame, audio_level=None, microphone_ready=None):
    """Run violation detection for a browser-supplied frame and update exam state."""
    details = build_violation_details(
        frame,
        exam_rules=exam.rules or {},
        audio_level=audio_level,
        microphone_ready=microphone_ready,
    )
    faces = details["faces"]
    electronic_devices = details["electronic_devices"]
    violations = details["violations"]
    now = timezone.now()
    system_config = get_system_config()
    proctoring_config = exam.proctoring_settings or {}
    grace_period = int(proctoring_config.get('grace_period', system_config['grace_period']))
    cooldown = int(proctoring_config.get('cooldown', system_config['cooldown']))
    started_at = exam.started_at or now
    last_event = (
        CheatingEvent.objects.filter(exam=exam, cheating_flag=True)
        .order_by('-timestamp')
        .first()
    )

    time_since_exam_start = (now - started_at).total_seconds()
    time_since_last_violation = (
        (now - last_event.timestamp).total_seconds()
        if last_event
        else None
    )

    should_count_violation = (
        bool(violations)
        and time_since_exam_start > grace_period
        and (
            time_since_last_violation is None
            or time_since_last_violation > cooldown
        )
        and exam.warning_count < exam.max_warnings
    )

    created_event_id = None
    if should_count_violation:
        exam.warning_count += 1
        update_fields = ['warning_count']
        if exam.warning_count >= exam.max_warnings and exam.status == 'ongoing':
            exam.status = 'cancelled'
            exam.completed_at = now
            update_fields.extend(['status', 'completed_at'])
        exam.save(update_fields=update_fields)

        event_type = "suspicious_activity"
        severity = "high"
        if details["audio_result"].get("audio_detected"):
            event_type = details["audio_result"].get("reason", "audio_anomaly")
            severity = details["audio_result"].get("severity", "medium")
        if details["gaze_result"].get("away"):
            event_type = "gaze_alert"
            severity = "medium"
        if details["detected_objects"]:
            event_type = "unauthorized_device"
            severity = "high"
        elif len(faces) == 0:
            event_type = "face_not_detected"
            severity = "high"
        elif len(faces) > 1:
            event_type = "multiple_persons"
            severity = "high"

        event = CheatingEvent.objects.create(
            student=student,
            exam=exam,
            event_type=event_type,
            description=f"AI Detection: {'; '.join(violations)}",
            severity=severity,
            detected_objects=details["detected_objects"],
            cheating_flag=True,
        )
        created_event_id = event.id
        save_event_image(event, frame)
        if details["audio_result"].get("audio_detected"):
            CheatingAudio.objects.create(event=event)

    return {
        'faces': faces,
        'electronic_devices': electronic_devices,
        'violations': violations,
        'gaze_result': details["gaze_result"],
        'audio_result': details["audio_result"],
        'object_result': details["object_result"],
        'detected_objects': details["detected_objects"],
        'event_id': created_event_id,
        'warning_count': exam.warning_count,
        'max_warnings': exam.max_warnings,
        'exam_terminated': exam.warning_count >= exam.max_warnings,
    }

# =========================================================
# DASHBOARD
# =========================================================
@login_required
def dashboard(request):
    """Redirect to role-specific dashboard"""
    try:
        profile = UserProfile.objects.get(user=request.user)
        if profile.role == 'admin':
            return redirect('admin_dashboard')
        elif profile.role == 'teacher':
            return redirect('teacher_dashboard')
        elif profile.role == 'student':
            return redirect('student_dashboard')
    except UserProfile.DoesNotExist:
        pass
    
    return render(request, "dashboard.html")

# =========================================================
# BEHAVIORAL BASELINE CALIBRATION
# =========================================================
def _resolve_student_exam(student, exam_id=None, statuses=None):
    queryset = Exam.objects.filter(student=student)
    if statuses:
        queryset = queryset.filter(status__in=statuses)
    if exam_id:
        return queryset.filter(id=exam_id).first()
    return queryset.order_by("-started_at", "-created_at").first()


@login_required
@user_passes_test(is_student_user)
def start_calibration(request):
    """Start behavioral baseline calibration phase"""
    student = request.user.student
    exam_id = request.POST.get("exam_id") or request.GET.get("exam_id")
    exam = _resolve_student_exam(student, exam_id=exam_id, statuses=["ongoing"])
    if exam_id and exam is None:
        return JsonResponse({
            'success': False,
            'error': 'Active exam attempt not found for calibration.'
        }, status=404)
    
    # Create or get baseline record
    baseline, created = BehavioralBaseline.objects.get_or_create(
        student=student,
        exam=exam,
        defaults={
            'calibration_start': get_india_time(),
            'confidence_score': 0.0
        }
    )
    if not created:
        baseline.calibration_start = get_india_time()
        baseline.calibration_end = None
        baseline.is_calibrated = False
        baseline.confidence_score = 0.0
        baseline.save(update_fields=[
            'calibration_start',
            'calibration_end',
            'is_calibrated',
            'confidence_score',
        ])
    
    return JsonResponse({
        'success': True,
        'baseline_id': baseline.id,
        'message': 'Calibration started. Please behave naturally for the first few moments of the exam.'
    })

@login_required
@user_passes_test(is_student_user)
def collect_baseline_data(request):
    """Collect behavioral data during calibration"""
    if request.method == "POST":
        baseline_id = request.POST.get('baseline_id')
        data_type = request.POST.get('data_type')  # head_movement, eye_blink, typing_rhythm, mouse_pattern
        
        try:
            baseline = BehavioralBaseline.objects.get(id=baseline_id, student=request.user.student)
            
            # Update baseline metrics based on data type
            if data_type == 'head_movement':
                movements = float(request.POST.get('movements_per_minute', 0))
                baseline.head_movement_frequency = movements
                
            elif data_type == 'eye_blink':
                blinks = float(request.POST.get('blinks_per_minute', 0))
                baseline.eye_blink_rate = blinks
                
            elif data_type == 'typing_rhythm':
                rhythm = float(request.POST.get('typing_variance', 0))
                baseline.typing_rhythm = rhythm
                
            elif data_type == 'mouse_pattern':
                pattern = request.POST.get('mouse_data', '{}')
                baseline.mouse_movement_pattern = json.loads(pattern) if pattern else {}
            
            # Calculate confidence score
            baseline.confidence_score = min(1.0, baseline.confidence_score + 0.1)
            baseline.save()
            
            return JsonResponse({
                'success': True,
                'confidence': baseline.confidence_score,
                'message': f'Updated {data_type} baseline data'
            })
            
        except Exception as e:
            return JsonResponse({
                'success': False,
                'error': str(e)
            })
    
    return JsonResponse({'success': False, 'error': 'Invalid request'})

@login_required
@user_passes_test(is_student_user)
def complete_calibration(request):
    """Complete calibration and mark baseline as ready"""
    baseline_id = request.POST.get('baseline_id')
    
    try:
        baseline = BehavioralBaseline.objects.get(id=baseline_id, student=request.user.student)
        baseline.calibration_end = get_india_time()
        baseline.is_calibrated = True
        baseline.confidence_score = min(1.0, baseline.confidence_score + 0.2)
        baseline.save()
        
        return JsonResponse({
            'success': True,
            'message': 'Calibration completed successfully',
            'baseline_metrics': {
                'head_movement_frequency': baseline.head_movement_frequency,
                'eye_blink_rate': baseline.eye_blink_rate,
                'typing_rhythm': baseline.typing_rhythm,
                'confidence_score': baseline.confidence_score
            }
        })
        
    except Exception as e:
        return JsonResponse({
            'success': False,
            'error': str(e)
        })

# =========================================================
# ADAPTIVE PROCTORING ENGINE
# =========================================================
def detect_behavioral_anomaly(student, exam, current_metrics, baseline):
    """AI-powered anomaly detection using personal baseline"""
    anomalies = []

    def baseline_ready(value):
        return value is not None and float(value) > 0.05
    
    # Head movement analysis
    if baseline_ready(baseline.head_movement_frequency) and abs(current_metrics.get('head_movement_freq', 0) - baseline.head_movement_frequency) > baseline.head_movement_frequency * 0.5:
        anomalies.append({
            'type': 'head_movement',
            'severity': 'high',
            'deviation': abs(current_metrics['head_movement_freq'] - baseline.head_movement_frequency) / baseline.head_movement_frequency,
            'confidence': 0.85
        })
    
    # Eye blink analysis
    if baseline_ready(baseline.eye_blink_rate) and abs(current_metrics.get('eye_blink_rate', 0) - baseline.eye_blink_rate) > baseline.eye_blink_rate * 0.4:
        anomalies.append({
            'type': 'eye_blink',
            'severity': 'medium',
            'deviation': abs(current_metrics['eye_blink_rate'] - baseline.eye_blink_rate) / baseline.eye_blink_rate,
            'confidence': 0.75
        })
    
    # Typing rhythm analysis
    if baseline_ready(baseline.typing_rhythm) and current_metrics.get('typing_variance', 0) > baseline.typing_rhythm * 1.8:
        anomalies.append({
            'type': 'typing_pattern',
            'severity': 'medium',
            'deviation': current_metrics['typing_variance'] / baseline.typing_rhythm,
            'confidence': 0.72
        })
    
    # Mouse movement analysis
    mouse_pattern = current_metrics.get('mouse_pattern', {})
    baseline_pattern = baseline.mouse_movement_pattern or {}
    
    # Analyze mouse movement speed and patterns
    baseline_mouse_speed = float(baseline_pattern.get('avg_speed', 0) or 0)
    if baseline_ready(baseline_mouse_speed) and mouse_pattern.get('avg_speed', 0) > baseline_mouse_speed * 2.0:
        anomalies.append({
            'type': 'mouse_behavior',
            'severity': 'high',
            'deviation': mouse_pattern['avg_speed'] / baseline_mouse_speed,
            'confidence': 0.80
        })
    
    return anomalies

@login_required
@user_passes_test(is_student_user)
def adaptive_proctoring_check(request):
    """Real-time adaptive proctoring with AI decision making"""
    if request.method == "POST":
        student = request.user.student
        exam_id = request.POST.get('exam_id')
        
        try:
            exam = Exam.objects.get(id=exam_id, student=student)
            baseline = BehavioralBaseline.objects.get(student=student, exam=exam, is_calibrated=True)
            
            # Get current behavioral metrics
            current_metrics = {
                'head_movement_freq': float(request.POST.get('head_movement_freq', 0)),
                'eye_blink_rate': float(request.POST.get('eye_blink_rate', 0)),
                'typing_variance': float(request.POST.get('typing_variance', 0)),
                'mouse_pattern': json.loads(request.POST.get('mouse_pattern', '{}'))
            }
            
            # Detect anomalies using personal baseline
            anomalies = detect_behavioral_anomaly(student, exam, current_metrics, baseline)
            
            # AI decision making - reduce false positives
            flagged_anomalies = []
            for anomaly in anomalies:
                # Only flag high-confidence anomalies
                if anomaly['confidence'] >= 0.7:
                    # Check for false positive patterns
                    if not is_likely_false_positive(anomaly, current_metrics, baseline):
                        flagged_anomalies.append(anomaly)
            
            # Log detected anomalies
            for anomaly in flagged_anomalies:
                BehavioralAnomaly.objects.create(
                    student=student,
                    exam=exam,
                    baseline=baseline,
                    anomaly_type=anomaly['type'],
                    severity=anomaly['severity'],
                    deviation_score=anomaly['deviation'],
                    confidence=anomaly['confidence'],
                    is_false_positive=False,
                    requires_review=anomaly['confidence'] < 0.85
                )

            if flagged_anomalies:
                last_behavioral_event = (
                    CheatingEvent.objects.filter(
                        exam=exam,
                        student=student,
                        event_type='behavioral_anomaly',
                        cheating_flag=True,
                    )
                    .order_by('-timestamp')
                    .first()
                )
                enough_time_elapsed = (
                    last_behavioral_event is None
                    or (timezone.now() - last_behavioral_event.timestamp).total_seconds() > DETECTION_COOLDOWN
                )

                if enough_time_elapsed and exam.warning_count < exam.max_warnings:
                    exam.warning_count += 1
                    update_fields = ['warning_count']
                    if exam.warning_count >= exam.max_warnings and exam.status == 'ongoing':
                        exam.status = 'cancelled'
                        exam.completed_at = timezone.now()
                        update_fields.extend(['status', 'completed_at'])
                    exam.save(update_fields=update_fields)

                    anomaly_types = ", ".join(sorted({item['type'] for item in flagged_anomalies}))
                    CheatingEvent.objects.create(
                        student=student,
                        exam=exam,
                        event_type='behavioral_anomaly',
                        description=f"Adaptive behavioral anomaly detected: {anomaly_types}",
                        severity='medium',
                        cheating_flag=True,
                    )
            
            return JsonResponse({
                'success': True,
                'anomalies_detected': len(flagged_anomalies),
                'anomalies': flagged_anomalies,
                'baseline_confidence': baseline.confidence_score,
                'warning_count': exam.warning_count,
                'max_warnings': exam.max_warnings,
                'message': f'Adaptive proctoring check completed'
            })
            
        except BehavioralBaseline.DoesNotExist:
            return JsonResponse({
                'success': False,
                'error': 'Behavioral baseline not found. Please complete calibration first.'
            })
        except Exception as e:
            return JsonResponse({
                'success': False,
                'error': str(e)
            })
    
    return JsonResponse({'success': False, 'error': 'Invalid request'})

def is_likely_false_positive(anomaly, current_metrics, baseline):
    """AI logic to reduce false positives"""
    # Context-aware false positive detection
    anomaly_type = anomaly['type']
    
    # Head movement false positives
    if anomaly_type == 'head_movement':
        # Consider natural head movements during thinking
        if baseline.typing_rhythm and current_metrics.get('typing_variance', 0) > baseline.typing_rhythm * 1.5:
            return True  # Likely natural movement during typing
    
    # Eye blink false positives
    if anomaly_type == 'eye_blink':
        # Consider screen brightness and fatigue
        # (This would need additional sensors)
        return False
    
    # Mouse movement false positives
    if anomaly_type == 'mouse_behavior':
        # Consider mouse acceleration during scrolling
        if current_metrics.get('scroll_activity', False):
            return True  # Likely natural scrolling
    
    return False  # Not likely false positive
def gen_frames(user=None):
    if not user or not user.is_authenticated:
        return

    try:
        student = Student.objects.get(user=user)
    except:
        return

    cam = cv2.VideoCapture(0)
    if not cam.isOpened():
        logger.error("Could not open camera")
        return

    try:
        while True:
            # Check for ongoing exam in each loop to be reactive
            exam = Exam.objects.filter(student=student, status="ongoing").last()
            
            success, frame = cam.read()
            if not success:
                break
            
            if exam:
                result = process_proctoring_frame(student, exam, frame)
                faces = result['faces']
                violations = result['violations']
                
                # Visualization on frame
                for (x, y, w, h) in faces:
                    cv2.rectangle(frame, (x, y), (x+w, y+h), (255, 165, 0), 2)
                    cv2.putText(frame, 'Proctoring Active', (x, y-10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 165, 0), 1)

                if violations:
                    y_offset = 30
                    for v in violations:
                        cv2.putText(frame, f"ALARM: {v}", (10, y_offset), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255), 2)
                        y_offset += 25
                
                # Footer status
                cv2.putText(frame, f"Warnings: {exam.warning_count}/{exam.max_warnings}", (10, frame.shape[0]-20), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
                
                if result['exam_terminated']:
                    cv2.putText(frame, "TERMINATED", (10, 100), cv2.FONT_HERSHEY_SIMPLEX, 1.5, (0, 0, 255), 3)

            else:
                cv2.putText(frame, "Waiting for Exam Session...", (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2)

            _, buffer = cv2.imencode(".jpg", frame)
            yield (
                b"--frame\r\n"
                b"Content-Type: image/jpeg\r\n\r\n"
                + buffer.tobytes()
                + b"\r\n"
            )
    finally:
        cam.release()

@login_required
@user_passes_test(is_student_user)
def video_feed(request):
    """Video streaming route. Put this in the src attribute of an img tag."""
    return StreamingHttpResponse(gen_frames(request.user),
                                content_type='multipart/x-mixed-replace; boundary=frame')


@csrf_exempt
@login_required
@user_passes_test(is_student_user)
def analyze_frame(request):
    """Analyze a browser-captured webcam frame for remote proctoring violations."""
    if request.method != "POST":
        return JsonResponse({"success": False, "error": "POST only"}, status=405)

    try:
        data = json.loads(request.body.decode("utf-8"))
        frame_data = data.get("image")
        audio_level = data.get("audio_level")
        microphone_ready = data.get("microphone_ready")
        if not frame_data or "," not in frame_data:
            return JsonResponse({"success": False, "error": "Invalid image data"}, status=400)

        encoded = base64.b64decode(frame_data.split(",", 1)[1])
        frame = cv2.imdecode(np.frombuffer(encoded, np.uint8), cv2.IMREAD_COLOR)
        if frame is None:
            return JsonResponse({"success": False, "error": "Failed to decode frame"}, status=400)

        student = request.user.student
        exam = Exam.objects.filter(student=student, status="ongoing").last()
        if not exam:
            return JsonResponse({"success": False, "error": "No active exam"}, status=400)

        if (exam.proctoring_settings or {}).get("teacher_paused"):
            return JsonResponse({
                "success": True,
                "warning_count": exam.warning_count,
                "max_warnings": exam.max_warnings,
                "exam_terminated": False,
                "violations": [],
                "faces_detected": 0,
                "devices_detected": [],
                "teacher_paused": True,
            })

        result = process_proctoring_frame(
            student,
            exam,
            frame,
            audio_level=audio_level,
            microphone_ready=microphone_ready,
        )
        return JsonResponse({
            "success": True,
            "warning_count": result["warning_count"],
            "max_warnings": result["max_warnings"],
            "exam_terminated": result["exam_terminated"],
            "violations": result["violations"],
            "faces_detected": len(result["faces"]),
            "devices_detected": result["detected_objects"],
            "gaze_direction": result["gaze_result"].get("gaze", "center"),
            "gaze_alert": result["gaze_result"].get("away", False),
            "audio_alert": result["audio_result"].get("audio_detected", False),
            "audio_reason": result["audio_result"].get("reason"),
            "audio_level": result["audio_result"].get("level", 0.0),
            "event_id": result.get("event_id"),
            "teacher_paused": False,
        })
    except Exception as e:
        return JsonResponse({"success": False, "error": str(e)}, status=500)


@login_required
@user_passes_test(is_student_user)
def upload_audio_evidence(request):
    """Attach a browser-recorded audio clip to an audio malpractice event."""
    if request.method != "POST":
        return JsonResponse({"success": False, "error": "POST only"}, status=405)

    event_id = request.POST.get("event_id")
    audio_file = request.FILES.get("audio")
    if not event_id or not audio_file:
        return JsonResponse({"success": False, "error": "Audio clip and event id are required."}, status=400)

    student = request.user.student
    event = get_object_or_404(
        CheatingEvent,
        id=event_id,
        student=student,
        cheating_flag=True,
    )

    audio_record = CheatingAudio.objects.filter(event=event).first()
    if audio_record is None:
        audio_record = CheatingAudio.objects.create(event=event)

    extension = os.path.splitext(audio_file.name or "")[1] or ".webm"
    audio_record.audio.save(f"audio_event_{event.id}{extension}", audio_file, save=True)

    return JsonResponse({
        "success": True,
        "audio_record_id": audio_record.id,
    })

# =========================================================
# WARNING STATUS CHECK
# =========================================================
@login_required
@user_passes_test(is_student_user)
def check_warning_status(request):
    """Check violation status for the current student's exam"""
    try:
        student = request.user.student
        exam_id = request.GET.get("exam_id")
        if exam_id:
            exam = Exam.objects.filter(id=exam_id, student=student).first()
        else:
            exam = Exam.objects.filter(student=student, status="ongoing").last()
        
        if not exam:
            return JsonResponse({"warning_count": 0, "active": False, "teacher_paused": False})
              
        return JsonResponse({
            "warning_count": exam.warning_count,
            "max_warnings": exam.max_warnings,
            "exam_terminated": exam.warning_count >= exam.max_warnings,
            "active": exam.status == "ongoing",
            "teacher_paused": bool((exam.proctoring_settings or {}).get("teacher_paused")),
            "status": exam.status,
        })
    except:
        return JsonResponse({"error": "Failed to fetch status"}, status=500)

@login_required
@user_passes_test(is_student_user)
def reset_warnings(request):
    """Reset warning count for current student's exam"""
    try:
        student = request.user.student
        exam = Exam.objects.filter(student=student, status="ongoing").last()
        if exam:
            exam.warning_count = 0
            exam.save()
            return JsonResponse({"success": True})
    except:
        pass
    return JsonResponse({"success": False})

# =========================================================
# ADJUST SETTINGS (For dynamic timing control)
# =========================================================
@login_required
@user_passes_test(is_admin_user)
def adjust_proctoring_settings(request):
    """Adjust proctoring settings dynamically"""
    global max_warnings, VIOLATION_GRACE_PERIOD, DETECTION_COOLDOWN
    
    if request.method == "POST":
        try:
            updated_config = save_system_config({
                'max_warnings': request.POST.get('max_warnings', max_warnings),
                'grace_period': request.POST.get('grace_period', VIOLATION_GRACE_PERIOD),
                'cooldown': request.POST.get('cooldown', DETECTION_COOLDOWN),
                'microphone_monitoring': request.POST.get('microphone_monitoring', 'true').lower() in {'1', 'true', 'on', 'yes'},
                'webcam_monitoring': request.POST.get('webcam_monitoring', 'true').lower() in {'1', 'true', 'on', 'yes'},
                'fullscreen_required': request.POST.get('fullscreen_required', 'true').lower() in {'1', 'true', 'on', 'yes'},
                'tab_switch_detection': request.POST.get('tab_switch_detection', 'true').lower() in {'1', 'true', 'on', 'yes'},
                'copy_paste_blocking': request.POST.get('copy_paste_blocking', 'true').lower() in {'1', 'true', 'on', 'yes'},
                'auto_submit': request.POST.get('auto_submit', 'true').lower() in {'1', 'true', 'on', 'yes'},
            })

            max_warnings = updated_config['max_warnings']
            VIOLATION_GRACE_PERIOD = updated_config['grace_period']
            DETECTION_COOLDOWN = updated_config['cooldown']
            
            return JsonResponse({
                "success": True,
                "settings": {
                    "max_warnings": updated_config['max_warnings'],
                    "grace_period": updated_config['grace_period'],
                    "cooldown": updated_config['cooldown'],
                    "microphone_monitoring": updated_config['microphone_monitoring'],
                    "webcam_monitoring": updated_config['webcam_monitoring'],
                    "fullscreen_required": updated_config['fullscreen_required'],
                    "tab_switch_detection": updated_config['tab_switch_detection'],
                    "copy_paste_blocking": updated_config['copy_paste_blocking'],
                    "auto_submit": updated_config['auto_submit'],
                },
                "message": "Proctoring settings updated successfully"
            })
        except Exception as e:
            return JsonResponse({
                "success": False,
                "error": str(e)
            })
    
    return JsonResponse({
        "success": False,
        "error": "Only POST method allowed"
    })

# =========================================================
# SAVE ANSWER (AUTO-SAVE, NO BACK NAVIGATION)
# =========================================================
@csrf_exempt
@login_required
@user_passes_test(is_student_user)
def save_answer(request):
    if request.method != "POST":
        return JsonResponse({"error": "POST only"}, status=405)

    try:
        data = json.loads(request.body.decode("utf-8"))
        question_id = data.get("question_id")
        answer = data.get("answer")
        exam_id = data.get("exam_id")

        if not question_id:
            return JsonResponse({"error": "Invalid question"}, status=400)

        question = Question.objects.get(id=question_id)
        student = request.user.student
        exam = None
        if exam_id:
            exam = Exam.objects.filter(id=exam_id, student=student).first()
        if not exam:
            exam = Exam.objects.filter(student=student, status="ongoing").last()
        if not exam:
            return JsonResponse({"error": "No active exam found"}, status=400)
        if exam.status != "ongoing":
            return JsonResponse({"error": "This exam is no longer active"}, status=400)
        if (exam.proctoring_settings or {}).get("teacher_paused"):
            return JsonResponse({"error": "This exam is currently paused by the teacher"}, status=409)

        question_source = get_question_source_exam(request, exam)
        if not question_source or question.exam_id != question_source.id:
            return JsonResponse({"error": "Question does not belong to this exam"}, status=400)

        submitted_answer = (answer or "").strip()
        expected_answer = (question.correct_answer or "").strip()
        if question.question_type == "mcq":
            is_correct = submitted_answer.upper() == expected_answer.upper()
        else:
            is_correct = _normalize_exam_text(submitted_answer) == _normalize_exam_text(expected_answer)

        StudentAnswer.objects.update_or_create(
            student=student,
            exam=exam,
            question=question,
            defaults={
                "answer": submitted_answer,
                "is_correct": is_correct,
                "marks_obtained": question.marks if is_correct else 0,
            }
        )

        return JsonResponse({"status": "saved"})

    except Question.DoesNotExist:
        return JsonResponse({"error": "Question not found"}, status=404)
    except Exception as e:
        return JsonResponse({"error": str(e)}, status=400)

# =========================================================
# HOME
# =========================================================
def home(request):
    return render(
        request,
        "home.html",
        {
            "emailjs_public_key": settings.EMAILJS_PUBLIC_KEY,
            "emailjs_service_id": settings.EMAILJS_SERVICE_ID,
            "emailjs_template_id": settings.EMAILJS_TEMPLATE_ID,
        },
    )

def login_page(request):
    """Login page with role selection"""
    return render(request, "login.html")

def common_registration_page(request):
    """Common registration page with role selection - only student registration allowed"""
    return render(request, "register.html")

@login_required
@user_passes_test(is_teacher_user)
def create_exam_page(request):
    """Create question paper page"""
    teacher = get_object_or_404(Teacher, user=request.user)
    return render(request, "create_exam.html", {"teacher": teacher})

@login_required
@user_passes_test(is_teacher_user)
def schedule_exam_page(request):
    """Schedule exam page"""
    try:
        teacher = get_object_or_404(Teacher, user=request.user)
        # Fetch all exams created by this teacher that have no student assigned yet (Templates/Drafts)
        draft_exams = Exam.objects.filter(teacher=teacher, student__isnull=True)
        system_config = get_system_config()
        return render(request, "schedule_exam.html", {
            'teacher': teacher,
            'draft_exams': draft_exams,
            'system_config': system_config,
        })
    except Exception as e:
        messages.error(request, f"Access denied. Only teachers can schedule exams.")
        return redirect("home")

@login_required
@user_passes_test(is_student_user)
def pre_exam_page(request, exam_id):
    """Compatibility entrypoint for the newer student instruction page."""
    return redirect("student_exam_instructions", exam_id=exam_id)

# These roles are handled by specific views above

def teacher_login_page(request):
    """Teacher login page"""
    return render(request, "teacher_login.html")

def student_login_page(request):
    """Student login page"""
    return render(request, "student_login.html")

# Handled above at line 611

# =========================================================
# REGISTRATION (FIXED — NO DUPLICATES POSSIBLE)
# =========================================================
# Registration view moved to registration_views.py


# =========================================================
# LOGIN / LOGOUT
# =========================================================
@csrf_exempt
def login_view(request):
    if request.method == "POST":
        email = request.POST.get("name")  # Using name field for email
        password = request.POST.get("password")
        
        print(f"Login attempt - Email: {email}, Password: {'*' * len(password) if password else 'None'}")
        
        user = authenticate(
            username=email,
            password=password,
        )
        
        print(f"Authentication result: {user}")
        
        if not user:
            return JsonResponse({
                "success": False,
                "error": "Invalid credentials"
            })

        # Simple login without photo verification
        auth_login(request, user)
        print(f"Login successful for user: {user.username}")
        
        return JsonResponse({
            "success": True,
            "student_name": user.first_name or email,
            "redirect_url": "/exam/"
        })

# =========================================================
# PHOTO VERIFICATION
# =========================================================
@csrf_exempt
@login_required
@user_passes_test(is_student_user)
def verify_photo(request):
    if request.method == "POST":
        try:
            data = json.loads(request.body)
            captured_photo_data = data.get("captured_photo")
            
            if not captured_photo_data:
                return JsonResponse({
                    "success": False,
                    "error": "No photo data provided"
                })
            
            # Get current user and student
            user = request.user
            student = get_object_or_404(Student, user=user)
            
            if not student.photo:
                return JsonResponse({
                    "success": False,
                    "error": "No registered photo found for comparison"
                })
            
            captured_image = decode_base64_image(captured_photo_data)
            if captured_image is None:
                return JsonResponse({
                    "success": False,
                    "error": "Failed to process the captured image"
                })

            detected_face_count = count_detected_faces(captured_image)
            if detected_face_count > 1:
                return JsonResponse({
                    "success": False,
                    "error": "Multiple faces were detected. Make sure only the registered student is visible in the camera frame."
                })

            probe_signature = extract_face_signature(captured_image)
            if not probe_signature:
                return JsonResponse({
                    "success": False,
                    "error": "Face not detected clearly. Please center your face in the webcam, make sure only one face is visible, and try again."
                })

            capture_assessment = assess_face_capture(probe_signature, captured_image.shape)
            if not capture_assessment["ok"]:
                return JsonResponse({
                    "success": False,
                    "error": capture_assessment["error"]
                })

            reference_signature = student.face_encoding
            signature_fields = {"vector", "histogram", "gradient_vector", "lbp_histogram"}
            has_face_image = bool(reference_signature and reference_signature.get("face_image"))
            if (
                not reference_signature
                or not signature_fields.issubset(reference_signature.keys())
                or not has_face_image
            ):
                registered_image = cv2.imread(student.photo.path)
                reference_signature = extract_face_signature(registered_image)
                if reference_signature:
                    student.face_encoding = reference_signature
                    student.save(update_fields=["face_encoding"])

            if not reference_signature:
                return JsonResponse({
                    "success": False,
                    "error": "No valid registered face reference is available for this account"
                })

            verification_metrics = verify_face_match(reference_signature, probe_signature)
            verified = verification_metrics["verified"]
            similarity = verification_metrics["match_score"]
            embedding_distance = verification_metrics["face_distance"]
            template_similarity = verification_metrics["template_similarity"]
            correlation_similarity = verification_metrics["correlation_similarity"]
            lbph_confidence = verification_metrics["lbph_confidence"]

            if verification_metrics["used_embeddings"]:
                verification_result = (
                    f"Identity verified successfully (match score: {similarity:.2f}, distance: {embedding_distance:.2f})"
                    if verified
                    else f"Face does not match the registered student (match score: {similarity:.2f}, distance: {embedding_distance:.2f})"
                )
            else:
                verification_result = (
                    f"Identity verified successfully (match score: {similarity:.2f})"
                    if verified
                    else f"Face does not match the registered student (match score: {similarity:.2f})"
                )
            
            return JsonResponse({
                "success": True,
                "verified": verified,
                "message": verification_result,
                "match_score": similarity,
                "face_distance": embedding_distance,
                "template_similarity": template_similarity,
                "correlation_similarity": correlation_similarity,
                "lbph_confidence": lbph_confidence,
            })
            
        except Exception as e:
            return JsonResponse({
                "success": False,
                "error": f"Verification failed: {str(e)}"
            })
    
    return JsonResponse({
        "success": False,
        "error": "Only POST method allowed"
    })

def logout_user(request):
    auth_logout(request)
    return redirect("home")

# =========================================================
# EXAM (ONE-BY-ONE FLOW, CAMERA STARTS HERE)
# =========================================================
@login_required
@user_passes_test(is_student_user)
def exam(request):
    """Exams entry point with proctoring activation"""
    try:
        student = request.user.student
        
        # Determine which exam to take
        questions = Question.objects.all().order_by("id")
        
        # Check if they already have an ongoing exam
        exam = Exam.objects.filter(student=student, status="ongoing").last()
        if not exam:
            exam = Exam.objects.create(
                student=student,
                status="ongoing",
                exam_name="Advanced AI Proctoring Test",
                started_at=timezone.now()
            )
        
        return render(request, "exam.html", {
            "questions": questions,
            "exam": exam,
            "submit_url": "/submit_exam/",
        })
    except Exception as e:
        messages.error(request, f"Failed to start exam: {e}")
        return redirect('student_dashboard')

# =========================================================
# SUBMIT / END EXAM
# =========================================================
@login_required
@user_passes_test(is_student_user)
def submit_exam(request):
    """Complete and calculate exam results"""
    try:
        student = request.user.student
        exam = Exam.objects.filter(student=student, status="ongoing").last()

        if exam:
            question_source = get_question_source_exam(request, exam)
            exam.status = "completed"
            exam.completed_at = timezone.now()
            exam.total_questions = Question.objects.filter(exam=question_source).count() if question_source else Question.objects.count()
            exam.correct_answers = StudentAnswer.objects.filter(
                student=student,
                exam=exam,
                is_correct=True
            ).count()
            exam.calculate_percentage()
            request.session.pop(f'paper_for_attempt_{exam.id}', None)
            
            # Clean up flags if any (optional)

        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return JsonResponse({"success": True, "redirect_url": "/exam_submission_success/"})

        return redirect("exam_submission_success")
    except Exception as e:
        messages.error(request, f"Error submitting exam: {e}")
        return redirect('student_dashboard')

def exam_submission_success(request):
    return render(request, "exam_submission_success.html")

# =========================================================
# RESULT
# =========================================================
@login_required
@user_passes_test(is_student_user)
def result(request):
    exams = Exam.objects.filter(student=request.user.student)
    return render(request, "result.html", {"exams": exams})

# =========================================================
# TAB SWITCH (AUTO TERMINATION)
# =========================================================
@login_required
@user_passes_test(is_student_user)
def record_tab_switch(request):
    """Record tab switching violation and potentially terminate exam"""
    if request.method != "POST":
        return JsonResponse({"error": "POST only"}, status=405)

    try:
        student = request.user.student
        exam = Exam.objects.filter(student=student, status="ongoing").last()
        
        if not exam:
            return JsonResponse({"error": "No active exam"}, status=400)
        if (exam.proctoring_settings or {}).get("teacher_paused"):
            return JsonResponse({
                "status": "paused",
                "count": exam.warning_count,
                "max": exam.max_warnings,
            })

        # Create cheating event for tab switch
        CheatingEvent.objects.create(
            student=student,
            exam=exam,
            event_type="tab_switch",
            description="Browser Tab Switch / Window Blur detected",
            severity="medium",
            cheating_flag=True,
            tab_switch_count=1,
        )
        
        # Increase warning count on the exam
        exam.warning_count += 1
        if exam.warning_count >= exam.max_warnings:
            exam.status = 'cancelled'
            exam.completed_at = timezone.now()
            exam.save(update_fields=['warning_count', 'status', 'completed_at'])
        else:
            exam.save(update_fields=['warning_count'])

        if exam.warning_count >= exam.max_warnings:
            return JsonResponse({
                "status": "terminated",
                "message": "Exam terminated due to excessive proctoring violations (Tab Switching)"
            })

        return JsonResponse({
            "status": "warning", 
            "count": exam.warning_count,
            "max": exam.max_warnings
        })
    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)

# =========================================================
# ADMIN
# =========================================================
@user_passes_test(lambda u: u.is_staff)
def admin_dashboard(request):
    students = Student.objects.all()
    return render(request, "admin_dashboard.html", {"students": students})

def user_can_view_student_report(user, student):
    if is_admin_user(user):
        return True
    if is_teacher_user(user):
        return Exam.objects.filter(student=student, teacher__user=user).exists()
    return False


def build_student_report_context(student):
    attempts = Exam.objects.filter(student=student).select_related('teacher').order_by('-created_at')
    exam = attempts.first()

    if exam:
        events = (
            CheatingEvent.objects.filter(student=student, exam=exam)
            .prefetch_related('images', 'audios')
            .order_by('-timestamp')
        )
    else:
        events = (
            CheatingEvent.objects.filter(student=student)
            .prefetch_related('images', 'audios')
            .order_by('-timestamp')
        )

    detected_objects = sorted({
        detected_object
        for event in events
        for detected_object in (event.detected_objects or [])
    })

    cheating_images = [
        {
            'url': image.image.url,
            'event_type': event.event_type or 'unknown',
            'timestamp': image.timestamp,
        }
        for event in events
        for image in event.images.all()
        if image.image
    ]

    audio_urls = [
        audio.audio.url
        for event in events
        for audio in event.audios.all()
        if audio.audio
    ]

    total_tab_switch_count = sum(
        (event.tab_switch_count or 0) if event.tab_switch_count else (1 if event.event_type == 'tab_switch' else 0)
        for event in events
    )

    return {
        'student': student,
        'exam': exam,
        'total_questions': exam.total_questions if exam else 0,
        'correct_answers': exam.correct_answers if exam else 0,
        'cheating_status': events.filter(cheating_flag=True).exists(),
        'detected_objects': ", ".join(detected_objects) if detected_objects else "No objects detected",
        'total_tab_switch_count': total_tab_switch_count,
        'cheating_images': cheating_images,
        'audio_urls': audio_urls,
        'events': events,
        'teacher_name': exam.teacher.name if exam and exam.teacher else "Not assigned",
    }


@login_required
@user_passes_test(lambda u: is_admin_user(u) or is_teacher_user(u))
def report_page(request, student_id):
    student = get_object_or_404(Student, id=student_id)
    if not user_can_view_student_report(request.user, student):
        return HttpResponseForbidden("Access denied")
    return render(request, "report_page.html", build_student_report_context(student))


@login_required
@user_passes_test(lambda u: is_admin_user(u) or is_teacher_user(u))
def download_report(request, student_id):
    student = get_object_or_404(Student, id=student_id)
    if not user_can_view_student_report(request.user, student):
        return HttpResponseForbidden("Access denied")

    context = build_student_report_context(student)
    exam = context['exam']
    events = context['events']

    report_lines = [
        "ExamGuard Student Report",
        f"Student: {student.name}",
        f"Email: {student.email}",
        f"Teacher: {context['teacher_name']}",
        f"Exam: {exam.exam_name if exam else 'No attempt found'}",
        f"Status: {exam.status if exam else 'n/a'}",
        f"Score: {exam.percentage_score if exam and exam.percentage_score is not None else 0}%",
        f"Correct Answers: {context['correct_answers']}/{context['total_questions']}",
        f"Warnings: {exam.warning_count if exam else 0}",
        f"Detected Objects: {context['detected_objects']}",
        f"Tab Switches: {context['total_tab_switch_count']}",
        "",
        "Violation Log:",
    ]

    if events:
        for event in events:
            report_lines.append(
                f"- {event.timestamp:%Y-%m-%d %H:%M:%S}: {event.event_type or 'event'} | {event.description or 'No details'}"
            )
    else:
        report_lines.append("- No malpractice events recorded.")

    response = HttpResponse("\n".join(report_lines), content_type="text/plain; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="student_report_{student.id}.txt"'
    return response

def add_question(request):
    return render(request, "add_question.html")
