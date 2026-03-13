from __future__ import annotations

import json
from pathlib import Path


class SettingsError(Exception):
    pass


SETTINGS_KEYS = (
    "LIBRARY_ROOT",
    "SMTP_HOST",
    "SMTP_PORT",
    "SMTP_USERNAME",
    "SMTP_PASSWORD",
    "SMTP_USE_TLS",
    "SMTP_USE_SSL",
    "MAIL_FROM",
    "ALLOWED_RECIPIENTS",
)


def load_settings(path: Path, env: dict[str, str]) -> dict:
    settings = _defaults_from_env(env)
    if not path.exists():
        return settings

    try:
        raw_settings = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SettingsError(f"Settings file is invalid JSON: {path}") from exc
    except OSError as exc:
        raise SettingsError(f"Could not read settings file: {path}") from exc

    if not isinstance(raw_settings, dict):
        raise SettingsError("Settings file must contain a JSON object.")

    for key in SETTINGS_KEYS:
        if key not in raw_settings:
            continue
        if key in {"SMTP_USE_TLS", "SMTP_USE_SSL"}:
            settings[key] = bool(raw_settings[key])
        elif key == "ALLOWED_RECIPIENTS":
            settings[key] = _parse_recipients(raw_settings[key])
        else:
            settings[key] = str(raw_settings[key]).strip()

    return settings


def save_settings(path: Path, settings: dict) -> None:
    serializable = {}
    for key in SETTINGS_KEYS:
        value = settings.get(key, "")
        if key in {"SMTP_USE_TLS", "SMTP_USE_SSL"}:
            serializable[key] = bool(value)
        elif key == "ALLOWED_RECIPIENTS":
            serializable[key] = _parse_recipients(value)
        else:
            serializable[key] = str(value).strip()

    try:
        path.write_text(json.dumps(serializable, indent=2), encoding="utf-8")
    except OSError as exc:
        raise SettingsError(f"Could not write settings file: {path}") from exc


def _defaults_from_env(env: dict[str, str]) -> dict:
    return {
        "LIBRARY_ROOT": env.get("LIBRARY_ROOT", "").strip(),
        "SMTP_HOST": env.get("SMTP_HOST", "").strip(),
        "SMTP_PORT": env.get("SMTP_PORT", "587").strip(),
        "SMTP_USERNAME": env.get("SMTP_USERNAME", "").strip(),
        "SMTP_PASSWORD": env.get("SMTP_PASSWORD", "").strip(),
        "SMTP_USE_TLS": _parse_bool(env.get("SMTP_USE_TLS", "true")),
        "SMTP_USE_SSL": _parse_bool(env.get("SMTP_USE_SSL", "false")),
        "MAIL_FROM": env.get("MAIL_FROM", "").strip(),
        "ALLOWED_RECIPIENTS": _parse_recipients(env.get("ALLOWED_RECIPIENTS", "")),
    }


def _parse_bool(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_recipients(value: object) -> list[str]:
    if isinstance(value, str):
        recipients = [item.strip() for item in value.split(",") if item.strip()]
    elif isinstance(value, list):
        recipients = [str(item).strip() for item in value if str(item).strip()]
    else:
        recipients = []

    return sorted(dict.fromkeys(recipients))
