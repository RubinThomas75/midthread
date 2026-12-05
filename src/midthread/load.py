"""Load thread files and project overlays."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError

from midthread.models import Finding, Thread, thread_from_dict

_SCHEMA_DIR = Path(__file__).parent / "schemas"
_THREAD_SCHEMA = json.loads((_SCHEMA_DIR / "thread.schema.json").read_text())
_OVERLAY_SCHEMA = json.loads((_SCHEMA_DIR / "overlay.schema.json").read_text())
_THREAD_VALIDATOR = Draft202012Validator(_THREAD_SCHEMA)
_OVERLAY_VALIDATOR = Draft202012Validator(_OVERLAY_SCHEMA)


def schema_path() -> Path:
    return _SCHEMA_DIR / "thread.schema.json"


def iter_thread_paths(paths: list[Path]) -> list[Path]:
    found: list[Path] = []
    for path in paths:
        if path.is_dir():
            found.extend(sorted(path.rglob("*.thread.json")))
        else:
            found.append(path)
    return found


def read_json(path: Path) -> tuple[Any, list[Finding]]:
    try:
        return json.loads(path.read_text()), []
    except json.JSONDecodeError as exc:
        return None, [Finding("json", f"{path}: {exc.msg}", str(path))]
    except OSError as exc:
        return None, [Finding("json", str(exc), str(path))]


def validate_thread_data(data: Any, source: str) -> list[Finding]:
    findings: list[Finding] = []
    for error in sorted(_THREAD_VALIDATOR.iter_errors(data), key=_error_path):
        findings.append(Finding("schema", error.message, f"{source}:{_pointer(error)}"))
    return findings


def load_thread(path: Path) -> tuple[Thread | None, list[Finding]]:
    data, findings = read_json(path)
    if findings:
        return None, findings
    findings = validate_thread_data(data, str(path))
    if findings:
        return None, findings
    return thread_from_dict(data, source=str(path)), []


def load_threads(paths: list[Path]) -> tuple[list[Thread], list[Finding]]:
    threads: list[Thread] = []
    findings: list[Finding] = []
    for path in iter_thread_paths(paths):
        thread, errors = load_thread(path)
        findings.extend(errors)
        if thread is not None:
            threads.append(thread)
    return threads, findings


def load_overlay(path: Path | None) -> tuple[dict[str, Any], list[Finding]]:
    if path is None:
        return {}, []
    data, findings = read_json(path)
    if findings:
        return {}, findings
    errors = [
        Finding("schema", error.message, f"{path}:{_pointer(error)}")
        for error in sorted(_OVERLAY_VALIDATOR.iter_errors(data), key=_error_path)
    ]
    if errors:
        return {}, errors
    return data, []


def _pointer(error: ValidationError) -> str:
    if not error.absolute_path:
        return "$"
    return "$." + ".".join(str(part) for part in error.absolute_path)


def _error_path(error: ValidationError) -> tuple[str, ...]:
    return tuple(str(part) for part in error.absolute_path)
