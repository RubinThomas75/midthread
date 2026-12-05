"""Bridge records and host-outcome normalization.

The record is what a host binding may draw from. It is not a judge request.
Switches stay beside the probes so the binding can decide in code.
"""

from __future__ import annotations

from typing import Any, Mapping

from midthread.models import OutcomeName

_HOST = {
    "met": "met",
    "missed": "missed",
    "undetermined": "undetermined",
    "errored": "errored",
    "inapplicable": "inapplicable",
    "pass": "met",
    "fail": "missed",
    "unknown": "undetermined",
    "error": "errored",
    "not_applicable": "inapplicable",
}
_EVIDENCE = __import__("re").compile(
    r"^(reply|event:[A-Za-z0-9_.:-]+|state:[A-Za-z0-9_.:-]+|evidence:[A-Za-z0-9_.:-]+)$"
)


def bridge_record(
    cut: Mapping[str, Any],
    reply: Mapping[str, Any],
    *,
    draw: int,
    staging: str,
    parity: str,
    context_print_ref: str | None = None,
) -> dict[str, Any]:
    """Host-side record. Withheld authoring fields are not copied in."""
    if cut.get("shadow"):
        raise ValueError("shadow cuts are not judged and have no bridge record")
    probes = list(cut.get("probes") or [])
    shows: set[str] = set()
    for probe in probes:
        shows.update(probe.get("shows") or [])
    seen: dict[str, Any] = {
        "stem": [_public_event(event) for event in cut.get("stem") or []],
        "cue": _public_event(cut["cue"]),
        "reply": reply,
    }
    if context_print_ref:
        seen["context_print_ref"] = context_print_ref
    if "exemplar" in shows:
        beat = (cut.get("withheld") or {}).get("exemplar_beat") or []
        seen["exemplar"] = [_public_event(event) for event in beat]
    if "user_brief" in shows:
        seen["user_brief"] = cut.get("user_brief")
    return {
        "cut": cut["id"],
        "draw": draw,
        "stem_kind": cut["stem_kind"],
        "staging": staging,
        "parity": parity,
        "seen": seen,
        "probes": probes,
        "switches_resolved": dict(cut.get("switches") or {}),
    }


def normalize_outcome(
    host: str,
    *,
    score: int | None = None,
    top: int = 2,
) -> OutcomeName:
    """Map a host verdict. Only the top ordinal level becomes met."""
    try:
        outcome: OutcomeName = _HOST[host]  # type: ignore[assignment]
    except KeyError as exc:
        raise ValueError(f"unknown host outcome {host!r}") from exc
    if host == "pass" and score is not None and score != top:
        return "missed"
    if outcome == "met" and score is not None and score != top and host in {"pass", "met"}:
        return "missed"
    return outcome


def validate_evidence_refs(refs: list[str]) -> list[str]:
    return [ref for ref in refs if _EVIDENCE.fullmatch(ref) is None]


def _public_event(event: Mapping[str, Any]) -> dict[str, Any]:
    data = {
        "id": event["id"],
        "kind": event["kind"],
        "speaker": event["speaker"],
        "parts": event["parts"],
    }
    if event.get("at"):
        data["at"] = event["at"]
    return data
