"""Parity between a staged context print and a recorded production print.

A round trip with no recorded print is unverified. A self-match is not a
substitute. The two negative fixtures (a dropped tool result, a relabeled
assistant speaker) must change the print. Chat-only histories substitute
a dropped earlier assistant event for the dropped tool result. A port whose check passes those
fixtures is broken.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Sequence

from midthread.models import Event, event_from_dict
from midthread.port import Port

ReachRule = Callable[[Mapping[str, Any], Sequence[Event]], list[str]]
DEFAULT_IGNORE = ("tenant", "tenant_id", "timestamp", "timestamps")


@dataclass
class ParityReport:
    status: str
    staging: str
    fidelity: str
    reason: str = ""
    round_trip: list[str] = field(default_factory=list)
    repeat: list[str] = field(default_factory=list)
    reach: list[str] = field(default_factory=list)
    foils: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "staging": self.staging,
            "fidelity": self.fidelity,
            "reason": self.reason,
            "round_trip": self.round_trip,
            "repeat": self.repeat,
            "reach": self.reach,
            "foils": self.foils,
        }


async def run_parity(
    port: Port,
    recorded: Mapping[str, Any],
    *,
    mode: str = "replay",
    rules: Sequence[ReachRule] | None = None,
) -> ParityReport:
    fidelity = "low" if mode == "direct" else mode
    if recorded.get("context_print") is None:
        return ParityReport(
            status="unverified",
            staging=mode,
            fidelity=fidelity,
            reason=str(recorded.get("reason") or "no recorded production context print"),
        )
    events = [event_from_dict(event) for event in recorded["events"]]
    staged = staged_events(events, str(recorded["cut_at"]))
    given = dict(recorded.get("given_state") or {})
    clock = str(recorded.get("clock") or "")
    ignore = tuple(recorded.get("ignore_keys") or DEFAULT_IGNORE)
    sort_lists = tuple(recorded.get("sort_lists") or ("evidence_ids",))
    active_rules = list(rules) if rules is not None else rules_from_recorded(recorded)

    first = await _print(port, staged, given, clock, mode)
    second = await _print(port, staged, given, clock, mode)
    expected = normalize(recorded["context_print"], ignore, sort_lists)
    baseline = normalize(first, ignore, sort_lists)
    round_trip = diff(baseline, expected)
    repeat = diff(baseline, normalize(second, ignore, sort_lists))
    reach = _reach(active_rules, first, staged)

    foils: list[dict[str, Any]] = []
    mutations: list[tuple[str, Callable[[list[Event]], list[Event]]]] = [
        ("drop_tool_result", drop_tool_result)
        if any(event.kind == "tool_result" for event in staged)
        else ("drop_assistant_message", drop_assistant_message),
        (
            "relabel_speaker",
            lambda items: relabel_speaker(items, str(recorded.get("alt_speaker") or "relabeled-speaker")),
        ),
    ]
    for name, mutate in mutations:
        try:
            mutated = mutate(staged)
        except ValueError as exc:
            foils.append({"name": name, "flagged": False, "differences": [], "error": str(exc)})
            continue
        foil_print = await _print(port, mutated, given, clock, mode)
        differences = diff(normalize(foil_print, ignore, sort_lists), baseline)
        foils.append({"name": name, "flagged": bool(differences), "differences": differences})

    problems = []
    if round_trip:
        problems.append("round trip differs from the recorded print")
    if repeat:
        problems.append("staging the same stem twice did not match")
    if reach:
        problems.append("reach rules failed")
    for foil in foils:
        if foil.get("error"):
            problems.append(f"negative fixture {foil['name']} could not run: {foil['error']}")
        elif not foil["flagged"]:
            problems.append(f"negative fixture {foil['name']} was not flagged")
    status = "verified" if not problems else "failed"
    return ParityReport(
        status=status,
        staging=mode,
        fidelity=fidelity,
        reason="; ".join(problems),
        round_trip=round_trip,
        repeat=repeat,
        reach=reach,
        foils=foils,
    )


def staged_events(events: Sequence[Event], cut_at: str) -> list[Event]:
    """Events through the cue, excluding the beat that follows it."""
    for index, event in enumerate(events):
        if event.id == cut_at:
            if event.kind != "user":
                raise ValueError(f"cut_at {cut_at} is not a user event")
            return list(events[: index + 1])
    raise ValueError(f"cut_at {cut_at} is not in the recording")


def drop_tool_result(events: Sequence[Event]) -> list[Event]:
    return _drop_first(events, "tool_result")


def drop_assistant_message(events: Sequence[Event]) -> list[Event]:
    return _drop_first(events, "assistant")


def _drop_first(events: Sequence[Event], kind: str) -> list[Event]:
    for index, event in enumerate(events):
        if event.kind == kind:
            return [*events[:index], *events[index + 1 :]]
    raise ValueError(f"recording has no {kind} event before the cue")


def relabel_speaker(events: Sequence[Event], speaker: str) -> list[Event]:
    relabeled = False
    out: list[Event] = []
    for event in events:
        if not relabeled and event.kind == "assistant":
            out.append(
                Event(
                    id=event.id,
                    kind=event.kind,
                    speaker=speaker,
                    parts=event.parts,
                    at=event.at,
                    produced_by=event.produced_by,
                    edit_log=event.edit_log,
                    cue_independent=event.cue_independent,
                )
            )
            relabeled = True
        else:
            out.append(event)
    if not relabeled:
        raise ValueError("recording has no assistant event before the cue")
    return out


def normalize(value: Any, ignore: Sequence[str], sort_lists: Sequence[str], key: str = "") -> Any:
    if isinstance(value, Mapping):
        out = {}
        for name in sorted(value):
            if name in ignore:
                continue
            out[name] = normalize(value[name], ignore, sort_lists, name)
        return out
    if isinstance(value, list):
        items = [normalize(item, ignore, sort_lists, key) for item in value]
        if key in sort_lists and all(isinstance(item, str) for item in items):
            return sorted(items)
        return items
    return value


def diff(left: Any, right: Any, path: str = "$") -> list[str]:
    if type(left) is not type(right):
        return [path]
    if isinstance(left, dict):
        found: list[str] = []
        for key in sorted(set(left) | set(right)):
            child = f"{path}.{key}"
            if key not in left or key not in right:
                found.append(child)
            else:
                found.extend(diff(left[key], right[key], child))
        return found
    if isinstance(left, list):
        if len(left) != len(right):
            return [f"{path}[{len(left)}!={len(right)}]"]
        found = []
        for index, (item, other) in enumerate(zip(left, right)):
            found.extend(diff(item, other, f"{path}[{index}]"))
        return found
    if left != right:
        return [path]
    return []


def speaker_roster_rule(roster: set[str]) -> ReachRule:
    def rule(print_: Mapping[str, Any], events: Sequence[Event]) -> list[str]:
        speakers = [message.get("speaker") for message in print_.get("messages", [])]
        speakers.extend(event.speaker for event in events)
        unknown = sorted({speaker for speaker in speakers if speaker and speaker not in roster})
        return [f"speaker {speaker} is not on the roster" for speaker in unknown]

    return rule


def evidence_format_rule(pattern: str) -> ReachRule:
    compiled = re.compile(pattern)

    def rule(print_: Mapping[str, Any], events: Sequence[Event]) -> list[str]:
        problems = []
        for evidence_id in print_.get("evidence_ids", []):
            if not compiled.fullmatch(str(evidence_id)):
                problems.append(f"evidence id {evidence_id} does not match {pattern}")
        return problems

    return rule


def citation_tool_rule(pattern: str) -> ReachRule:
    """A citation with no tool result in the same beat fails."""
    compiled = re.compile(pattern)

    def rule(print_: Mapping[str, Any], events: Sequence[Event]) -> list[str]:
        problems: list[str] = []
        beat_ids: set[str] = set()
        for message in print_.get("messages", []):
            role = message.get("role") or message.get("kind")
            if role == "user":
                beat_ids = set()
                continue
            if role == "tool_result" and message.get("evidence_id"):
                beat_ids.add(str(message["evidence_id"]))
            if role != "assistant":
                continue
            for evidence_id in compiled.findall(str(message.get("text") or "")):
                if evidence_id not in beat_ids:
                    problems.append(f"citation {evidence_id} has no tool result in its beat")
        return problems

    return rule


def rules_from_recorded(recorded: Mapping[str, Any]) -> list[ReachRule]:
    reach = recorded.get("reach") or {}
    rules: list[ReachRule] = []
    if reach.get("roster"):
        rules.append(speaker_roster_rule(set(reach["roster"])))
    if reach.get("evidence_pattern"):
        rules.append(evidence_format_rule(str(reach["evidence_pattern"])))
    if reach.get("citation_pattern"):
        rules.append(citation_tool_rule(str(reach["citation_pattern"])))
    return rules


async def _print(
    port: Port,
    events: Sequence[Event],
    given_state: Mapping[str, Any],
    clock: str,
    mode: str,
) -> Mapping[str, Any]:
    session = await port.open("parity")
    session.clock = clock
    try:
        await port.stage(session, events, given_state, mode)
        await port.settle(session)
        return await port.context_print(session)
    finally:
        await port.close(session)


def _reach(
    rules: Sequence[ReachRule],
    print_: Mapping[str, Any],
    events: Sequence[Event],
) -> list[str]:
    found: list[str] = []
    for rule in rules:
        found.extend(rule(print_, events))
    return found
