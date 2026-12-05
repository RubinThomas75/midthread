"""Typed records for thread files, cuts, and arcs."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any, Literal, Mapping

PRODUCED_BY = re.compile(r"^(human:[^:]+|human-edited:.+|model:.+|app:.+)$")
BUILTIN_FORBIDDEN_GIVEN = ("memory_notes", "retrieved_evidence", "evidence_ids")
WITHHELD_KEYS = (
    "author_note",
    "exemplar_labels",
    "why",
    "expected",
    "held_reveals",
    "expected_move",
    "reveal_condition",
    "edit_log",
)
EventKind = Literal["user", "assistant", "tool_call", "tool_result", "system"]
StemKind = Literal["exemplar", "bent", "own"]
OutcomeName = Literal["met", "missed", "undetermined", "errored", "inapplicable"]


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def digest(value: Any, prefix: str) -> str:
    raw = hashlib.sha256(canonical(value).encode()).hexdigest()[:16]
    return f"{prefix}{raw}"


@dataclass
class Part:
    text: str | None = None
    call_id: str | None = None
    name: str | None = None
    arguments: dict[str, Any] | None = None
    body: Any = None

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {}
        if self.text is not None:
            data["text"] = self.text
        if self.call_id is not None:
            data["call_id"] = self.call_id
        if self.name is not None:
            data["name"] = self.name
        if self.arguments is not None:
            data["arguments"] = self.arguments
        if self.body is not None:
            data["body"] = self.body
        return data


@dataclass
class Event:
    id: str
    kind: EventKind
    speaker: str
    parts: tuple[Part, ...]
    at: str | None = None
    produced_by: str | None = None
    edit_log: str | None = None
    cue_independent: bool | None = None

    def text(self) -> str:
        return "\n".join(part.text for part in self.parts if part.text)

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "id": self.id,
            "kind": self.kind,
            "speaker": self.speaker,
            "parts": [part.to_dict() for part in self.parts],
        }
        if self.at is not None:
            data["at"] = self.at
        if self.produced_by is not None:
            data["produced_by"] = self.produced_by
        if self.edit_log is not None:
            data["edit_log"] = self.edit_log
        if self.cue_independent is not None:
            data["cue_independent"] = self.cue_independent
        return data

    def public(self) -> dict[str, Any]:
        """Conversation fields a judge may see. Provenance stays on the host side."""
        return {
            "id": self.id,
            "kind": self.kind,
            "speaker": self.speaker,
            "parts": [part.to_dict() for part in self.parts],
            **({"at": self.at} if self.at else {}),
        }


@dataclass
class Probe:
    id: str
    ask: str
    on: str
    shows: tuple[str, ...] = ()
    when: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"id": self.id, "ask": self.ask, "on": self.on}
        if self.shows:
            data["shows"] = list(self.shows)
        if self.when:
            data["when"] = self.when
        return data

    def applies(self, switches: Mapping[str, Any]) -> bool:
        return all(switches.get(key) == value for key, value in self.when.items())


@dataclass
class Cue:
    at_event: str
    why: str
    probes: tuple[str, ...]
    switches: dict[str, Any] = field(default_factory=dict)
    vaulted: bool = False
    expected: dict[str, Any] | None = None


@dataclass
class BentStem:
    for_cue: str
    flaw: str
    replace_event: str
    parts: tuple[Part, ...]
    produced_by: str


@dataclass
class ReplyFoil:
    id: str
    for_probes: tuple[str, ...]
    parts: tuple[Part, ...]
    produced_by: str
    for_cue: str | None = None
    from_thread: str | None = None


@dataclass
class Thread:
    id: str
    family: str
    pool: Literal["open", "vault"]
    user_brief: str
    events: tuple[Event, ...]
    cues: tuple[Cue, ...]
    probes: dict[str, Probe]
    arc_probes: tuple[str, ...]
    source: str = ""
    author_note: str | None = None
    clock: str | None = None
    given_state: dict[str, Any] = field(default_factory=dict)
    bent_stems: tuple[BentStem, ...] = ()
    reply_foils: tuple[ReplyFoil, ...] = ()
    exemplar_labels: dict[str, Any] = field(default_factory=dict)
    held_reveals: tuple[dict[str, Any], ...] = ()
    foil_role: str | None = None
    cue_independence_confirmed: bool = False

    def event_map(self) -> dict[str, Event]:
        return {event.id: event for event in self.events}

    def index_of(self, event_id: str) -> int:
        for index, event in enumerate(self.events):
            if event.id == event_id:
                return index
        raise KeyError(event_id)

    def clock_for(self, event: Event) -> str:
        return event.at or self.clock or ""


@dataclass
class Finding:
    code: str
    message: str
    path: str = ""

    def to_dict(self) -> dict[str, str]:
        return {"code": self.code, "message": self.message, "path": self.path}


def part_from_dict(raw: Mapping[str, Any]) -> Part:
    return Part(
        text=raw.get("text"),
        call_id=raw.get("call_id"),
        name=raw.get("name"),
        arguments=raw.get("arguments"),
        body=raw.get("body"),
    )


def event_from_dict(raw: Mapping[str, Any]) -> Event:
    return Event(
        id=raw["id"],
        kind=raw["kind"],
        speaker=raw["speaker"],
        parts=tuple(part_from_dict(part) for part in raw["parts"]),
        at=raw.get("at"),
        produced_by=raw.get("produced_by"),
        edit_log=raw.get("edit_log"),
        cue_independent=raw.get("cue_independent"),
    )


def probe_from_dict(probe_id: str, raw: Mapping[str, Any]) -> Probe:
    return Probe(
        id=probe_id,
        ask=raw["ask"],
        on=raw["on"],
        shows=tuple(raw.get("shows") or ()),
        when=dict(raw.get("when") or {}),
    )


def thread_from_dict(raw: Mapping[str, Any], source: str = "") -> Thread:
    probes = {probe_id: probe_from_dict(probe_id, body) for probe_id, body in raw["probes"].items()}
    return Thread(
        id=raw["id"],
        family=raw["family"],
        pool=raw["pool"],
        user_brief=raw["user_brief"],
        events=tuple(event_from_dict(event) for event in raw["events"]),
        cues=tuple(
            Cue(
                at_event=cue["at_event"],
                why=cue["why"],
                probes=tuple(cue["probes"]),
                switches=dict(cue.get("switches") or {}),
                vaulted=bool(cue.get("vaulted", False)),
                expected=cue.get("expected"),
            )
            for cue in raw["cues"]
        ),
        probes=probes,
        arc_probes=tuple(raw["arc"]["probes"]),
        source=source,
        author_note=raw.get("author_note"),
        clock=raw.get("clock"),
        given_state=dict(raw.get("given_state") or {}),
        bent_stems=tuple(
            BentStem(
                for_cue=bent["for_cue"],
                flaw=bent["flaw"],
                replace_event=bent["replace_event"],
                parts=tuple(part_from_dict(part) for part in bent["parts"]),
                produced_by=bent["produced_by"],
            )
            for bent in raw.get("bent_stems") or []
        ),
        reply_foils=tuple(
            ReplyFoil(
                id=foil["id"],
                for_probes=tuple(foil["for_probes"]),
                parts=tuple(part_from_dict(part) for part in foil["parts"]),
                produced_by=foil["produced_by"],
                for_cue=foil.get("for_cue"),
                from_thread=foil.get("from_thread"),
            )
            for foil in raw.get("reply_foils") or []
        ),
        exemplar_labels=dict(raw.get("exemplar_labels") or {}),
        held_reveals=tuple(raw.get("held_reveals") or ()),
        foil_role=raw.get("foil_role"),
        cue_independence_confirmed=bool(raw.get("cue_independence_confirmed", False)),
    )


def beat_after(events: tuple[Event, ...] | list[Event], index: int) -> list[Event]:
    beat: list[Event] = []
    for event in list(events)[index + 1 :]:
        if event.kind == "user":
            break
        beat.append(event)
    return beat


def apply_bent(events: tuple[Event, ...] | list[Event], bent: BentStem) -> list[Event]:
    replaced = False
    out: list[Event] = []
    for event in events:
        if event.id == bent.replace_event:
            out.append(
                Event(
                    id=event.id,
                    kind=event.kind,
                    speaker=event.speaker,
                    parts=bent.parts,
                    at=event.at,
                    produced_by=bent.produced_by,
                )
            )
            replaced = True
        else:
            out.append(event)
    if not replaced:
        raise KeyError(bent.replace_event)
    return out


def strings_in(value: Any) -> list[str]:
    found: list[str] = []
    if isinstance(value, str):
        found.append(value)
    elif isinstance(value, Mapping):
        found.extend(strings_in(list(value.values())))
    elif isinstance(value, (list, tuple)):
        for item in value:
            found.extend(strings_in(item))
    return found
