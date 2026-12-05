"""Semantic rules for thread files. Schema shape is checked in load.py."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any

from midthread.load import load_overlay, load_threads
from midthread.models import (
    BUILTIN_FORBIDDEN_GIVEN,
    PRODUCED_BY,
    Event,
    Finding,
    ReplyFoil,
    Thread,
)

_PATH_LIKE = (".diff", ".patch", "/")


def check_paths(paths: list[Path], overlay_path: Path | None = None) -> list[Finding]:
    overlay, findings = load_overlay(overlay_path)
    threads, load_findings = load_threads(paths)
    findings.extend(load_findings)
    findings.extend(check_threads(threads, overlay))
    return findings


def check_threads(threads: list[Thread], overlay: dict[str, Any] | None = None) -> list[Finding]:
    overlay = overlay or {}
    findings: list[Finding] = []
    by_family: dict[str, list[Thread]] = defaultdict(list)
    for thread in threads:
        findings.extend(check_thread(thread, overlay))
        by_family[thread.family].append(thread)
    for family, group in sorted(by_family.items()):
        findings.extend(_check_family(family, group))
    return findings


def check_thread(thread: Thread, overlay: dict[str, Any] | None = None) -> list[Finding]:
    overlay = overlay or {}
    findings: list[Finding] = []
    findings.extend(_events(thread, overlay))
    findings.extend(_cues(thread, overlay))
    findings.extend(_bents(thread))
    findings.extend(_foils(thread))
    findings.extend(_given_state(thread, overlay))
    findings.extend(_independence(thread))
    findings.extend(_labels(thread))
    return findings


def _events(thread: Thread, overlay: dict[str, Any]) -> list[Finding]:
    findings: list[Finding] = []
    seen: set[str] = set()
    roster = set(overlay.get("roster") or [])
    alternate = bool(overlay.get("require_role_alternation"))
    dialogue: list[Event] = []
    for event in thread.events:
        path = f"{thread.id}:{event.id}"
        if event.id in seen:
            findings.append(Finding("duplicate_id", f"duplicate event id {event.id}", path))
        seen.add(event.id)
        if roster and event.speaker not in roster:
            findings.append(
                Finding("roster", f"speaker {event.speaker} is not on the roster", path)
            )
        if event.produced_by is not None and not PRODUCED_BY.match(event.produced_by):
            findings.append(
                Finding("provenance", f"produced_by {event.produced_by!r} is not a known form", path)
            )
        if event.kind == "assistant":
            findings.extend(_assistant_provenance(thread, event, overlay))
        if event.kind == "tool_call" and not any(part.call_id and part.name for part in event.parts):
            findings.append(Finding("tool_part", "tool_call needs call_id and name", path))
        if event.kind == "tool_result" and not any(part.call_id for part in event.parts):
            findings.append(Finding("tool_part", "tool_result needs call_id", path))
        if event.kind in {"user", "assistant"} and not event.text():
            findings.append(Finding("empty_text", f"{event.kind} event has no text", path))
        if event.kind in {"user", "assistant"}:
            dialogue.append(event)
    if alternate:
        findings.extend(_alternation(thread, dialogue))
    return findings


def _assistant_provenance(
    thread: Thread, event: Event, overlay: dict[str, Any]
) -> list[Finding]:
    path = f"{thread.id}:{event.id}"
    produced = event.produced_by or ""
    if not produced:
        return [Finding("provenance", "assistant event needs produced_by", path)]
    if produced.startswith("model:"):
        return [
            Finding(
                "model_exemplar",
                "model text cannot be an exemplar; human-edit it or move it to a bent stem",
                path,
            )
        ]
    if produced.startswith("human-edited:"):
        if not event.edit_log:
            return [Finding("edit_log", "human-edited assistant text needs an edit_log", path)]
        return _edit_log(thread, event, overlay)
    return []


def _edit_log(thread: Thread, event: Event, overlay: dict[str, Any]) -> list[Finding]:
    log = event.edit_log or ""
    path = f"{thread.id}:{event.id}"
    if not any(mark in log for mark in _PATH_LIKE):
        return []
    source = Path(thread.source) if thread.source else None
    if source is None or not source.exists():
        return []
    candidate = (source.parent / log).resolve()
    if not candidate.is_file():
        return [Finding("edit_log", f"edit_log file is missing: {log}", path)]
    minimum = float(overlay.get("min_edit_ratio") or 0)
    if minimum > 0:
        ratio = edit_ratio(candidate.read_text())
        if ratio < minimum:
            return [
                Finding(
                    "edit_log",
                    f"edit_log changes {ratio:.2f} of its lines, under the overlay minimum {minimum:.2f}",
                    path,
                )
            ]
    return []


def _alternation(thread: Thread, dialogue: list[Event]) -> list[Finding]:
    findings: list[Finding] = []
    for previous, current in zip(dialogue, dialogue[1:]):
        if previous.kind == current.kind:
            findings.append(
                Finding(
                    "alternation",
                    f"{current.kind} event {current.id} follows another {current.kind}",
                    f"{thread.id}:{current.id}",
                )
            )
    return findings


def _cues(thread: Thread, overlay: dict[str, Any]) -> list[Finding]:
    findings: list[Finding] = []
    events = thread.event_map()
    declared = set(overlay.get("switch_fields") or [])
    seen: set[str] = set()
    for cue in thread.cues:
        path = f"{thread.id}:cue:{cue.at_event}"
        if cue.at_event in seen:
            findings.append(Finding("duplicate_cue", f"duplicate cue at {cue.at_event}", path))
        seen.add(cue.at_event)
        event = events.get(cue.at_event)
        if event is None:
            findings.append(Finding("cue_target", f"cue points at unknown event {cue.at_event}", path))
            continue
        if event.kind != "user":
            findings.append(Finding("cue_target", "a cue points at a user event", path))
        if not thread.clock_for(event):
            findings.append(
                Finding("clock", "cue has no clock; set event.at or thread.clock", path)
            )
        if declared and not set(cue.switches).issubset(declared):
            unknown = sorted(set(cue.switches) - declared)
            findings.append(Finding("switch", f"undeclared switch {unknown}", path))
        probe_ids = list(cue.probes)
        if len(probe_ids) != len(set(probe_ids)):
            findings.append(Finding("duplicate_probe", "cue lists a probe twice", path))
        for probe_id in probe_ids:
            probe = thread.probes.get(probe_id)
            if probe is None:
                findings.append(Finding("probe_missing", f"unknown probe {probe_id}", path))
                continue
            if probe.on != "reply":
                findings.append(Finding("probe_on", f"{probe_id} on a cue must be on reply", path))
            missing = sorted(set(probe.when) - set(cue.switches))
            if missing:
                findings.append(
                    Finding("switch", f"{probe_id} when-keys {missing} are not on the cue", path)
                )
    for probe_id in thread.arc_probes:
        probe = thread.probes.get(probe_id)
        path = f"{thread.id}:arc:{probe_id}"
        if probe is None:
            findings.append(Finding("probe_missing", f"unknown arc probe {probe_id}", path))
        elif probe.on != "arc":
            findings.append(Finding("probe_on", f"arc probe {probe_id} must be on arc", path))
        elif probe.when:
            findings.append(Finding("switch", "an arc probe does not take cue switches", path))
    return findings


def _bents(thread: Thread) -> list[Finding]:
    findings: list[Finding] = []
    events = thread.event_map()
    cue_ids = {cue.at_event for cue in thread.cues}
    for bent in thread.bent_stems:
        path = f"{thread.id}:bent:{bent.flaw}"
        if bent.for_cue not in cue_ids:
            findings.append(Finding("bent_target", f"bent stem for unknown cue {bent.for_cue}", path))
            continue
        if bent.replace_event not in events:
            findings.append(
                Finding("bent_target", f"bent stem replaces unknown event {bent.replace_event}", path)
            )
            continue
        if not PRODUCED_BY.match(bent.produced_by):
            findings.append(
                Finding("bent_provenance", f"bent produced_by {bent.produced_by!r} is not a known form", path)
            )
        cue_index = thread.index_of(bent.for_cue)
        replace_index = thread.index_of(bent.replace_event)
        if replace_index >= cue_index:
            findings.append(
                Finding(
                    "bent_target",
                    "a bent stem replaces one event upstream of its cue",
                    path,
                )
            )
    return findings


def _foils(thread: Thread) -> list[Finding]:
    findings: list[Finding] = []
    known = set(thread.probes)
    for foil in thread.reply_foils:
        path = f"{thread.id}:foil:{foil.id}"
        if not foil.from_thread and not foil.produced_by.startswith("human:"):
            if not foil.produced_by.startswith("human-edited:"):
                findings.append(
                    Finding(
                        "foil_provenance",
                        "a reply foil is written by a human, or taken from another thread",
                        path,
                    )
                )
        for probe_id in foil.for_probes:
            if probe_id not in known:
                findings.append(Finding("probe_missing", f"foil names unknown probe {probe_id}", path))
    return findings


def _given_state(thread: Thread, overlay: dict[str, Any]) -> list[Finding]:
    forbidden = set(BUILTIN_FORBIDDEN_GIVEN) | set(overlay.get("forbidden_given_keys") or [])
    findings: list[Finding] = []
    for key in sorted(forbidden & set(thread.given_state)):
        findings.append(
            Finding(
                "given_state",
                f"{key} is derived by staging and cannot be written in the thread file",
                f"{thread.id}:given_state.{key}",
            )
        )
    return findings


def _independence(thread: Thread) -> list[Finding]:
    users = [event for event in thread.events if event.kind == "user"]
    flags = [bool(event.cue_independent) for event in users]
    if any(flags) and not all(flags):
        return [
            Finding(
                "cue_independent",
                "cue_independent is claimed for every user event or for none",
                thread.id,
            )
        ]
    if flags and all(flags) and not thread.cue_independence_confirmed:
        return [
            Finding(
                "cue_independent",
                "a thread that marks every user event cue_independent needs cue_independence_confirmed",
                thread.id,
            )
        ]
    return []


def _labels(thread: Thread) -> list[Finding]:
    known = thread.event_map()
    findings: list[Finding] = []
    for event_id in thread.exemplar_labels:
        if event_id not in known:
            findings.append(
                Finding(
                    "exemplar_labels",
                    f"label points at unknown event {event_id}",
                    f"{thread.id}:exemplar_labels.{event_id}",
                )
            )
    return findings


def _check_family(family: str, group: list[Thread]) -> list[Finding]:
    findings: list[Finding] = []
    pools = {thread.pool for thread in group}
    if len(pools) > 1:
        findings.append(
            Finding(
                "family_pool",
                f"family {family} is in more than one pool ({', '.join(sorted(pools))})",
                family,
            )
        )
    if not any(cue.vaulted for thread in group for cue in thread.cues):
        findings.append(
            Finding("family_vault", f"family {family} needs a vaulted cue", family)
        )
    if not any(_family_foil(thread) for thread in group):
        findings.append(
            Finding(
                "family_foil",
                f"family {family} needs a bent stem, a failing exemplar, or an unreachable thread",
                family,
            )
        )
    covered: set[str] = set()
    used: set[str] = set()
    for thread in group:
        for foil in thread.reply_foils:
            covered.update(foil.for_probes)
        for cue in thread.cues:
            used.update(cue.probes)
        used.update(thread.arc_probes)
    missing = sorted(used - covered)
    if missing:
        findings.append(
            Finding(
                "probe_foil",
                f"family {family} has probes with no reply foil: {', '.join(missing)}",
                family,
            )
        )
    return findings


def _family_foil(thread: Thread) -> bool:
    if thread.bent_stems:
        return True
    return thread.foil_role in {"failing_exemplar", "unreachable"}


def edit_ratio(diff_text: str) -> float:
    """Share of changed lines in a unified diff. Used only when an overlay asks."""
    changed = 0
    total = 0
    for line in diff_text.splitlines():
        if line.startswith(("+++", "---", "@@")):
            continue
        if line.startswith(("+", "-")):
            changed += 1
            total += 1
        elif line.startswith(" "):
            total += 1
    if total == 0:
        return 0.0
    return changed / total


def foil_text(foil: ReplyFoil) -> str:
    return "\n".join(part.text for part in foil.parts if part.text)
