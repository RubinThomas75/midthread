"""Cut threads into pinned-prefix cases, shadow cuts, and arcs.

Stem kinds stay separate. A one-shot chat case is a cue on the only user
event, so its stem is empty. Shadow cuts are not judged; they carry the
exemplar beat so a later tally can measure stem drift.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from midthread.models import (
    BentStem,
    Event,
    Thread,
    apply_bent,
    beat_after,
    digest,
    event_from_dict,
)


def cut_threads(
    threads: list[Thread],
    *,
    shadow: bool = False,
    own_path: Path | None = None,
) -> list[dict[str, Any]]:
    own = _load_own(own_path) if own_path else {}
    records: list[dict[str, Any]] = []
    for thread in threads:
        records.extend(cut_thread(thread, shadow=shadow, own=own.get(thread.id, {})))
    return records


def cut_thread(
    thread: Thread,
    *,
    shadow: bool = False,
    own: dict[str, list[Event]] | None = None,
) -> list[dict[str, Any]]:
    own = own or {}
    records: list[dict[str, Any]] = []
    cue_by_event = {cue.at_event: cue for cue in thread.cues}
    for index, event in enumerate(thread.events):
        if event.kind != "user":
            continue
        cue = cue_by_event.get(event.id)
        if shadow:
            records.append(_cut(thread, index, "exemplar", shadow=True))
        if cue is None:
            continue
        records.append(_cut(thread, index, "exemplar", shadow=False))
        for bent in thread.bent_stems:
            if bent.for_cue == event.id:
                records.append(_cut(thread, index, "bent", shadow=False, bent=bent))
        if event.id in own:
            records.append(_cut(thread, index, "own", shadow=False, own_events=own[event.id]))
    records.append(_arc(thread))
    return records


def write_jsonl(records: list[dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(record, ensure_ascii=False, sort_keys=True) for record in records]
    path.write_text("\n".join(lines) + ("\n" if lines else ""))


def _cut(
    thread: Thread,
    index: int,
    stem_kind: str,
    *,
    shadow: bool,
    bent: BentStem | None = None,
    own_events: list[Event] | None = None,
) -> dict[str, Any]:
    cue_event = thread.events[index]
    cue = next(item for item in thread.cues if item.at_event == cue_event.id) if not shadow else None
    if stem_kind == "own":
        stem = list(own_events or [])
    elif stem_kind == "bent" and bent is not None:
        stem = apply_bent(thread.events, bent)[:index]
    else:
        stem = list(thread.events[:index])
    exemplar = beat_after(thread.events, index)
    flaw = bent.flaw if bent is not None else None
    identity = [thread.id, cue_event.id, stem_kind, flaw or "", shadow]
    prefix = "s-" if shadow else "c-"
    probes = []
    switches: dict[str, Any] = {}
    vaulted = False
    why = ""
    expected = None
    if cue is not None:
        probes = [thread.probes[probe_id].to_dict() for probe_id in cue.probes]
        switches = cue.switches
        vaulted = cue.vaulted
        why = cue.why
        expected = cue.expected
    withheld = _withheld(thread, exemplar, why, expected)
    return {
        "record": "shadow" if shadow else "cut",
        "format": "midthread/cut@1",
        "id": digest(identity, prefix),
        "thread_id": thread.id,
        "family": thread.family,
        "pool": thread.pool,
        "stem_kind": stem_kind,
        "flaw": flaw,
        "shadow": shadow,
        "vaulted": vaulted,
        "clock": thread.clock_for(cue_event),
        "cue_event": cue_event.id,
        "cue_index": _user_index(thread, index),
        "given_state": thread.given_state,
        "stem": [event.to_dict() for event in stem],
        "stem_hash": digest([event.to_dict() for event in stem], ""),
        "cue": cue_event.to_dict(),
        "probes": probes,
        "switches": switches,
        "user_brief": thread.user_brief,
        "withheld": withheld,
    }


def _arc(thread: Thread) -> dict[str, Any]:
    users = [event for event in thread.events if event.kind == "user"]
    scripted = bool(users) and all(event.cue_independent for event in users)
    scripted = scripted and thread.cue_independence_confirmed
    variants = []
    for bent in thread.bent_stems:
        events = apply_bent(thread.events, bent)
        variants.append(
            {
                "flaw": bent.flaw,
                "events": [event.to_dict() for event in events],
            }
        )
    return {
        "record": "arc",
        "format": "midthread/arc@1",
        "id": digest([thread.id, "arc"], "a-"),
        "thread_id": thread.id,
        "family": thread.family,
        "pool": thread.pool,
        "label": "judge_check",
        "user_brief": thread.user_brief,
        "events": [event.to_dict() for event in thread.events],
        "probes": [thread.probes[probe_id].to_dict() for probe_id in thread.arc_probes],
        "bent": variants,
        "scripted_user_allowed": scripted,
        "withheld": _withheld(thread, [], "", None),
    }


def _withheld(
    thread: Thread,
    exemplar: list[Event],
    why: str,
    expected: dict[str, Any] | None,
) -> dict[str, Any]:
    return {
        "why": why,
        "author_note": thread.author_note or "",
        "exemplar_labels": thread.exemplar_labels,
        "exemplar_beat": [event.to_dict() for event in exemplar],
        "expected": expected or {},
        "held_reveals": list(thread.held_reveals),
    }


def _user_index(thread: Thread, event_index: int) -> int:
    return sum(1 for event in thread.events[:event_index] if event.kind == "user")


def _load_own(path: Path) -> dict[str, dict[str, list[Event]]]:
    grouped: dict[str, dict[str, list[Event]]] = {}
    for line_number, line in enumerate(path.read_text().splitlines(), 1):
        if not line.strip():
            continue
        try:
            raw = json.loads(line)
            events = [event_from_dict(event) for event in raw["events"]]
        except (json.JSONDecodeError, KeyError, TypeError) as exc:
            raise ValueError(f"{path}:{line_number}: {exc}") from exc
        grouped.setdefault(raw["thread_id"], {})[raw["cue_event"]] = events
    return grouped

