from __future__ import annotations

from pathlib import Path
import logging

import cv2
import numpy as np

try:
    from ultralytics import YOLO
except ImportError:  # pragma: no cover - optional dependency
    YOLO = None


logger = logging.getLogger(__name__)
MODEL_PATH = Path(__file__).resolve().parent / "yolo11s.pt"
CONFIDENCE_THRESHOLD = 0.5
_model = None
_model_ready = None


def _get_model():
    global _model, _model_ready
    if _model_ready is False:
        return None
    if YOLO is None or not MODEL_PATH.exists():
        _model_ready = False
        return None
    if _model is None:
        try:
            _model = YOLO(str(MODEL_PATH))
            print(f"✅ YOLO Object Detection model loaded successfully: {MODEL_PATH}")
            _model_ready = True
        except Exception as exc:  # pragma: no cover - optional runtime dependency
            logger.warning("YOLO model unavailable for object detection: %s", exc)
            _model_ready = False
            return None
    return _model


def detectObject(frame, confidence_threshold=CONFIDENCE_THRESHOLD, resize_width=640):
    """Detect people and restricted objects from a single frame."""
    labels_this_frame = []
    detected_objects = []
    person_count = 0

    if frame is None or not isinstance(frame, np.ndarray):
        raise ValueError("Invalid frame. Please provide a valid numpy array.")

    height, width = frame.shape[:2]
    if width > resize_width:
        aspect_ratio = height / width
        frame = cv2.resize(frame, (resize_width, int(resize_width * aspect_ratio)))

    model = _get_model()
    if model is None:
        return labels_this_frame, frame, person_count, detected_objects

    try:  # pragma: no branch - single execution path when model exists
        results = model(frame, verbose=False)
        for result in results:
            for box in result.boxes.data.cpu().numpy():
                x1, y1, x2, y2, score, class_id = box
                if score <= confidence_threshold:
                    continue

                label = model.names[int(class_id)]
                labels_this_frame.append((label, float(score)))
                lowered_label = label.lower()

                if lowered_label == "person":
                    person_count += 1
                    detected_objects.append("person")
                elif lowered_label == "cell phone":
                    detected_objects.append("cell phone")
                elif lowered_label == "book":
                    detected_objects.append("book")

                cv2.rectangle(frame, (int(x1), int(y1)), (int(x2), int(y2)), (255, 0, 0), 2)
                cv2.putText(
                    frame,
                    f"{label} {score:.2f}",
                    (int(x1), int(y1) - 10),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.5,
                    (0, 0, 255),
                    2,
                )
    except Exception as exc:  # pragma: no cover - optional runtime dependency
        logger.warning("Error during object detection: %s", exc)

    return labels_this_frame, frame, person_count, detected_objects
