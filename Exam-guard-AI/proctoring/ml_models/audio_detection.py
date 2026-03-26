"""Audio anomaly helpers for browser-supplied microphone levels.

This module intentionally avoids opening microphone devices on import.
The live exam flow captures audio on the student's browser and sends
normalized levels to the backend for analysis.
"""

from __future__ import annotations


DEFAULT_AUDIO_THRESHOLD = 0.14


def normalize_audio_level(level):
    """Coerce an arbitrary level into a normalized 0..1 float."""
    try:
        numeric_level = float(level)
    except (TypeError, ValueError):
        return 0.0

    if numeric_level < 0:
        return 0.0
    if numeric_level > 1:
        return 1.0
    return round(numeric_level, 4)


def analyze_audio_level(level, threshold=DEFAULT_AUDIO_THRESHOLD, microphone_ready=None):
    """Return a consistent anomaly payload for live exam audio checks."""
    if microphone_ready is False:
        return {
            "audio_detected": True,
            "level": 0.0,
            "threshold": threshold,
            "reason": "microphone_unavailable",
            "severity": "high",
        }

    normalized_level = normalize_audio_level(level)
    if microphone_ready is None and normalized_level == 0.0:
        return {
            "audio_detected": False,
            "level": normalized_level,
            "threshold": threshold,
            "reason": "pending",
            "severity": "low",
        }

    audio_detected = normalized_level >= float(threshold)
    if normalized_level >= 0.28:
        severity = "high"
    elif normalized_level >= float(threshold):
        severity = "medium"
    else:
        severity = "low"

    return {
        "audio_detected": audio_detected,
        "level": normalized_level,
        "threshold": float(threshold),
        "reason": "audio_anomaly" if audio_detected else "clear",
        "severity": severity,
    }
