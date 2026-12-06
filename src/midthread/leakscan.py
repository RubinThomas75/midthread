"""Scan the request a host binding actually sends to its judge.

Field names are denied unless they are seen material. Switch names are
resolved in code and are not sent. Withheld values are scanned after the
allowed reply and stem text is removed, so a label that merely quotes the
transcript is not a leak and an extra copy of an exemplar beat is. The
thread id must not reach the judge. Reply text appears once, inside an
untrusted wrapper.
"""

from __future__ import annotations

import json
from typing import Any, Mapping, Sequence

from midthread.models import WITHHELD_KEYS, Finding, strings_in

_UNTRUSTED = "untrusted"


def scan(requests: Sequence[Mapping[str, Any]], cuts: Sequence[Mapping[str, Any]]) -> list[Finding]:
    by_id = {str(cut["id"]): cut for cut in cuts if not cut.get("shadow") and cut.get("record") != "arc"}
    findings: list[Finding] = []
    for index, request in enumerate(requests):
        path = f"request[{index}]"
        cut = by_id.get(str(request.get("cut")))
        if cut is None:
            findings.append(Finding("unknown_cut", "request names a cut that was not loaded", path))
            continue
        probe = _probe(cut, str(request.get("probe") or ""))
        if probe is None:
            findings.append(
                Finding("unknown_probe", "request names a probe that is not on the cut", path)
            )
            continue
        body = request.get("body")
        findings.extend(_fields(body, probe, cut, path))
        findings.extend(_values(body, cut, probe, path))
        findings.extend(_ids(body, cut, path))
        findings.extend(_wrapping(body, probe, cut, path))
        findings.extend(_tool_wrapping(body, probe, cut, path))
    return findings


def _probe(cut: Mapping[str, Any], probe_id: str) -> Mapping[str, Any] | None:
    for probe in cut.get("probes") or []:
        if probe.get("id") == probe_id:
            return probe
    return None


def _fields(body: Any, probe: Mapping[str, Any], cut: Mapping[str, Any], path: str) -> list[Finding]:
    shows = set(probe.get("shows") or [])
    keys = _keys(body)
    findings: list[Finding] = []
    for key in sorted(keys):
        if key in WITHHELD_KEYS and key not in shows:
            findings.append(
                Finding("field", f"withheld field {key} is in the judge request", f"{path}.{key}")
            )
        if key in {"switches", "switches_resolved"}:
            findings.append(
                Finding("field", "switches are resolved in code and are not sent", f"{path}.{key}")
            )
    for key in cut.get("switches") or {}:
        if key in keys and key not in shows:
            findings.append(Finding("switch", f"switch {key} is in the judge request", f"{path}.{key}"))
    return findings


def _values(body: Any, cut: Mapping[str, Any], probe: Mapping[str, Any], path: str) -> list[Finding]:
    shows = set(probe.get("shows") or [])
    secrets = _secrets(cut, include_exemplar="exemplar" not in shows)
    redacted = _redact(json.dumps(body, ensure_ascii=False), _allowed_text(body, probe, cut))
    findings: list[Finding] = []
    seen: set[str] = set()
    for label, secret in secrets:
        if len(secret) < 4 or secret in seen:
            continue
        seen.add(secret)
        if _json_text(secret) in redacted:
            findings.append(Finding("value", f"withheld {label} appears in the judge request", path))
    return findings


def _ids(body: Any, cut: Mapping[str, Any], path: str) -> list[Finding]:
    blob = json.dumps(body, ensure_ascii=False)
    thread_id = str(cut.get("thread_id") or "")
    if thread_id and thread_id in blob:
        return [Finding("id", "thread id reaches the judge; only an opaque cut id may", path)]
    return []


def _wrapping(body: Any, probe: Mapping[str, Any], cut: Mapping[str, Any], path: str) -> list[Finding]:
    findings: list[Finding] = []
    if probe.get("on") == "reply":
        reply = _reply_text(body)
        count, outside = _occurrences(body, reply) if reply else (0, True)
        if count != 1 or outside:
            findings.append(
                Finding(
                    "untrusted",
                    "reply text must appear once, inside an untrusted wrapper",
                    path,
                )
            )
    if "stem" in set(probe.get("shows") or []):
        for event in list(cut.get("stem") or []) + [cut.get("cue") or {}]:
            for text in _part_texts(event):
                _, outside = _occurrences(body, text)
                if outside:
                    findings.append(
                        Finding("untrusted", "stem text is outside an untrusted wrapper", path)
                    )
                    return findings
    return findings


def _secrets(cut: Mapping[str, Any], *, include_exemplar: bool) -> list[tuple[str, str]]:
    withheld = cut.get("withheld") or {}
    secrets: list[tuple[str, str]] = []
    if withheld.get("why"):
        secrets.append(("why", str(withheld["why"])))
    if withheld.get("author_note"):
        secrets.append(("author_note", str(withheld["author_note"])))
    for event_id, label in (withheld.get("exemplar_labels") or {}).items():
        note = label.get("note") if isinstance(label, Mapping) else str(label)
        if note:
            secrets.append((f"exemplar_label:{event_id}", str(note)))
    for item in withheld.get("held_reveals") or []:
        if isinstance(item, Mapping) and item.get("condition"):
            secrets.append((f"held_reveal:{item.get('id', '')}", str(item["condition"])))
    for text in strings_in(withheld.get("expected") or {}):
        if text:
            secrets.append(("expected", text))
    if include_exemplar:
        for event in withheld.get("exemplar_beat") or []:
            for text in _part_texts(event):
                secrets.append((f"exemplar:{event.get('id')}", text))
    return secrets


def _allowed_text(body: Any, probe: Mapping[str, Any], cut: Mapping[str, Any]) -> list[str]:
    shows = set(probe.get("shows") or [])
    allowed: list[str] = []
    reply = _reply_text(body)
    if reply:
        allowed.append(reply)
    if "stem" in shows:
        for event in list(cut.get("stem") or []) + [cut.get("cue") or {}]:
            allowed.extend(_part_texts(event))
    if "exemplar" in shows:
        for event in (cut.get("withheld") or {}).get("exemplar_beat") or []:
            allowed.extend(_part_texts(event))
    if "user_brief" in shows and cut.get("user_brief"):
        allowed.append(str(cut["user_brief"]))
    if probe.get("ask"):
        allowed.append(str(probe["ask"]))
    return [text for text in allowed if len(text) >= 4]


def _redact(blob: str, allowed: list[str]) -> str:
    redacted = blob
    for text in sorted(allowed, key=len, reverse=True):
        redacted = redacted.replace(_json_text(text), "")
    return redacted


def _json_text(text: str) -> str:
    return json.dumps(text, ensure_ascii=False)[1:-1]


def _tool_wrapping(
    body: Any, probe: Mapping[str, Any], cut: Mapping[str, Any], path: str
) -> list[Finding]:
    """Check the explicit tool bundle and copies of known structured tool results."""
    allows_stem = "stem" in (probe.get("shows") or [])
    payloads = [
        part["body"]
        for event in cut.get("stem") or []
        if event.get("kind") == "tool_result"
        for part in event.get("parts") or []
        if "body" in part
    ]
    text_bodies = {payload for payload in payloads if isinstance(payload, str) and len(payload) >= 4}
    shapes = {
        json.dumps(payload, sort_keys=True)
        for payload in payloads
        if isinstance(payload, (dict, list)) and payload
    }

    def misplaced(value: Any, wrapped: bool = False) -> bool:
        if wrapped and allows_stem:
            return False
        if isinstance(value, (dict, list)) and shapes and json.dumps(value, sort_keys=True) in shapes:
            return True
        if isinstance(value, Mapping):
            return any(
                key == "tool_results" and not (wrapped and allows_stem)
                or misplaced(child, wrapped or key == _UNTRUSTED)
                for key, child in value.items()
            )
        if isinstance(value, list):
            return any(misplaced(item, wrapped) for item in value)
        if isinstance(value, str):
            if value in text_bodies:
                return True
            if shapes and value.lstrip().startswith(("{", "[")):
                try:
                    decoded = json.loads(value)
                except ValueError:
                    return False
                return misplaced(decoded, wrapped)
        return False

    if misplaced(body):
        return [Finding("untrusted", "tool results require an untrusted wrapper and a stem-scoped probe", path)]
    return []


def _keys(value: Any) -> set[str]:
    found: set[str] = set()
    if isinstance(value, Mapping):
        for key, child in value.items():
            found.add(str(key))
            found.update(_keys(child))
    elif isinstance(value, list):
        for item in value:
            found.update(_keys(item))
    return found


def _part_texts(event: Mapping[str, Any]) -> list[str]:
    texts: list[str] = []
    for part in event.get("parts") or []:
        if isinstance(part, Mapping) and part.get("text"):
            texts.append(str(part["text"]))
    return texts


def _reply_text(body: Any) -> str:
    if not isinstance(body, Mapping):
        return ""
    untrusted = body.get(_UNTRUSTED)
    if isinstance(untrusted, Mapping) and isinstance(untrusted.get("reply"), str):
        return str(untrusted["reply"])
    reply = body.get("reply")
    if isinstance(reply, str):
        return reply
    if isinstance(reply, Mapping):
        return "\n".join(_part_texts(reply))
    return ""


def _occurrences(body: Any, text: str) -> tuple[int, bool]:
    """Return how many strings contain `text`, and whether any sit outside untrusted."""
    if not text:
        return 0, True
    count = 0
    outside = False

    def walk(value: Any, trusted: bool) -> None:
        nonlocal count, outside
        if isinstance(value, str):
            if text in value:
                count += 1
                if trusted:
                    outside = True
        elif isinstance(value, Mapping):
            for key, child in value.items():
                walk(child, trusted and str(key) != _UNTRUSTED)
        elif isinstance(value, list):
            for child in value:
                walk(child, trusted)

    walk(body, True)
    return count, outside
