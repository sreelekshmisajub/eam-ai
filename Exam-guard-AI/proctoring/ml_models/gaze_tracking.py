from __future__ import annotations

import cv2
import numpy as np

try:
    import mediapipe as mp
except ImportError:  # pragma: no cover - optional dependency
    mp = None


_face_mesh = None


def _get_face_mesh():
    global _face_mesh
    if mp is None:
        return None
    if _face_mesh is None:
        _face_mesh = mp.solutions.face_mesh.FaceMesh(
            refine_landmarks=True,
            max_num_faces=1,
            min_detection_confidence=0.5,
            min_tracking_confidence=0.5,
        )
    return _face_mesh


def _mean_point(points):
    return np.mean([(point.x, point.y) for point in points], axis=0)


def gaze_tracking(frame):
    """Estimate gaze direction from a single frame using MediaPipe if available."""
    mesh = _get_face_mesh()
    if mesh is None or frame is None:
        return {
            "gaze": "center",
            "away": False,
            "confidence": 0.0,
            "available": False,
        }

    frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    results = mesh.process(frame_rgb)
    if not results.multi_face_landmarks:
        return {
            "gaze": "center",
            "away": False,
            "confidence": 0.0,
            "available": True,
        }

    landmarks = results.multi_face_landmarks[0].landmark
    left_eye_outer = landmarks[33]
    left_eye_inner = landmarks[133]
    right_eye_inner = landmarks[362]
    right_eye_outer = landmarks[263]
    left_iris_center = _mean_point([landmarks[index] for index in (468, 469, 470, 471)])
    right_iris_center = _mean_point([landmarks[index] for index in (473, 474, 475, 476)])

    left_span = max(left_eye_inner.x - left_eye_outer.x, 1e-6)
    right_span = max(right_eye_outer.x - right_eye_inner.x, 1e-6)
    left_ratio = float((left_iris_center[0] - left_eye_outer.x) / left_span)
    right_ratio = float((right_iris_center[0] - right_eye_inner.x) / right_span)
    horizontal_ratio = (left_ratio + right_ratio) / 2.0

    if horizontal_ratio < 0.35:
        gaze = "left"
    elif horizontal_ratio > 0.65:
        gaze = "right"
    else:
        gaze = "center"

    confidence = round(min(abs(horizontal_ratio - 0.5) * 3.0, 1.0), 4)
    return {
        "gaze": gaze,
        "away": gaze != "center" and confidence >= 0.22,
        "confidence": confidence,
        "available": True,
    }
