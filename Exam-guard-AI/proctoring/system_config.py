import json
from copy import deepcopy
from pathlib import Path


CONFIG_PATH = Path(__file__).resolve().parent / "system_config.json"

DEFAULT_SYSTEM_CONFIG = {
    "max_warnings": 10,
    "grace_period": 5,
    "cooldown": 3,
    "microphone_monitoring": True,
    "webcam_monitoring": True,
    "fullscreen_required": True,
    "tab_switch_detection": True,
    "copy_paste_blocking": True,
    "auto_submit": True,
}


def _coerce_config(raw_config):
    config = deepcopy(DEFAULT_SYSTEM_CONFIG)
    if not isinstance(raw_config, dict):
        return config

    for key, default_value in DEFAULT_SYSTEM_CONFIG.items():
        incoming = raw_config.get(key, default_value)
        if isinstance(default_value, bool):
            config[key] = bool(incoming)
        else:
            try:
                config[key] = int(incoming)
            except (TypeError, ValueError):
                config[key] = default_value
    return config


def get_system_config():
    if not CONFIG_PATH.exists():
        return deepcopy(DEFAULT_SYSTEM_CONFIG)

    try:
        with CONFIG_PATH.open("r", encoding="utf-8") as config_file:
            return _coerce_config(json.load(config_file))
    except (OSError, json.JSONDecodeError):
        return deepcopy(DEFAULT_SYSTEM_CONFIG)


def apply_runtime_config(config):
    from . import views as proctoring_views

    proctoring_views.max_warnings = config["max_warnings"]
    proctoring_views.VIOLATION_GRACE_PERIOD = config["grace_period"]
    proctoring_views.DETECTION_COOLDOWN = config["cooldown"]


def save_system_config(raw_config):
    config = _coerce_config(raw_config)
    try:
        with CONFIG_PATH.open("w", encoding="utf-8") as config_file:
            json.dump(config, config_file, indent=2)
    except OSError:
        # Fall back to in-memory runtime updates even if file persistence fails.
        pass

    apply_runtime_config(config)
    return config
