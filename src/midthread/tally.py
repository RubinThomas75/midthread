"""Tally host outcomes without pooling stem kinds or treating cuts as the sample.

`n_families` is the sample size. Cues and draws are repeated measures. The
interval is a normal approximation on family means. Undetermined, errored,
and absent results make the report incomplete. inapplicable is a code
decision and does not.
"""

from __future__ import annotations

import math
import statistics
from collections import defaultdict
from typing import Any, Mapping, Sequence

OUTCOMES = {"met", "missed", "undetermined", "errored", "inapplicable"}
LENGTH_RATIO_LOW = 0.5
LENGTH_RATIO_HIGH = 2.0
QUESTION_GAP = 2
OVERLAP_LOW = 0.2
_Z = 1.96


def tally(
    rows: Sequence[Mapping[str, Any]],
    *,
    cuts: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    judged = [row for row in rows if not row.get("shadow") and row.get("outcome")]
    drift_rows = [row for row in rows if row.get("shadow") or row.get("record") == "drift"]
    reasons: list[str] = []
    normalized: list[dict[str, Any]] = []
    for row in judged:
        outcome = str(row.get("outcome"))
        if outcome not in OUTCOMES:
            reasons.append(f"outcome {outcome!r} is not a midthread outcome")
            outcome = "errored"
        item = dict(row)
        item["outcome"] = outcome
        normalized.append(item)
        if outcome in {"undetermined", "errored"}:
            reasons.append(f"{item.get('cut')}:{item.get('probe')} is {outcome}")

    if cuts is not None:
        reasons.extend(_absent(normalized, cuts))

    families = sorted({str(row.get("family")) for row in normalized if row.get("family")})
    stem_kinds = sorted({str(row.get("stem_kind") or "exemplar") for row in normalized})
    by_kind = {
        kind: _stem_report([row for row in normalized if row.get("stem_kind", "exemplar") == kind])
        for kind in stem_kinds
    }
    drift = stem_drift(drift_rows)
    stale = {(item["thread_id"], item["cue_index"]) for item in drift if item["stale"]}
    flagged = []
    for row in normalized:
        thread_id = str(row.get("thread_id") or "")
        index = int(row.get("cue_index") or 0)
        if any(thread_id == stale_thread and stale_index < index for stale_thread, stale_index in stale):
            flagged.append({"cut": row.get("cut"), "cue_event": row.get("cue_event"), "note": "stem may be stale"})
    ks = sorted({int(row.get("k") or 1) for row in normalized}) or [1]
    staging = sorted({str(row.get("staging") or "replay") for row in normalized})
    parity = sorted({str(row.get("parity") or "unverified") for row in normalized})
    report = {
        "framing": "Reply quality given the stem kind. This is not a conversation-quality score.",
        "complete": not reasons,
        "incomplete_reasons": _unique(reasons),
        "n_families": len(families),
        "families": families,
        "cut_count": len({row.get("cut") for row in normalized}),
        "cut_count_meaning": "repeated measures, not the sample size",
        "k": ks,
        "k_label": "k=1" if ks == [1] else None,
        "by_stem_kind": by_kind,
        "stem_drift": drift,
        "stem_may_be_stale": _unique_dicts(flagged),
        "staging": staging,
        "parity": parity,
        "direct_labelled": "direct" in staging,
        "unverified_labelled": "unverified" in parity,
    }
    return report


def stem_drift(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    reports = []
    for row in rows:
        exemplar = str(row.get("exemplar_text") or "")
        own = str(row.get("own_text") or "")
        if not exemplar and not own:
            continue
        length_ratio = (len(own) / len(exemplar)) if exemplar else None
        questions = abs(_questions(own) - _questions(exemplar))
        overlap = _jaccard(exemplar, own)
        move_exemplar = row.get("exemplar_move")
        move_own = row.get("own_move")
        move_changed = bool(move_exemplar and move_own and move_exemplar != move_own)
        stale = False
        if length_ratio is not None and (length_ratio < LENGTH_RATIO_LOW or length_ratio > LENGTH_RATIO_HIGH):
            stale = True
        if questions >= QUESTION_GAP or overlap < OVERLAP_LOW or move_changed:
            stale = True
        reports.append(
            {
                "thread_id": row.get("thread_id"),
                "cue_event": row.get("cue_event"),
                "cue_index": int(row.get("cue_index") or 0),
                "length_ratio": length_ratio,
                "question_gap": questions,
                "overlap": overlap,
                "move_changed": move_changed,
                "stale": stale,
            }
        )
    return reports


def _stem_report(rows: list[dict[str, Any]]) -> dict[str, Any]:
    open_rows = [row for row in rows if not row.get("vaulted")]
    vaulted_rows = [row for row in rows if row.get("vaulted")]
    return {
        "framing": "Reply quality given this stem kind.",
        "open": _bucket(open_rows),
        "vaulted": _bucket(vaulted_rows),
    }


def _bucket(rows: list[dict[str, Any]]) -> dict[str, Any]:
    probes = sorted({str(row.get("probe")) for row in rows if row.get("probe")})
    return {
        "n_families": len({row.get("family") for row in rows if row.get("family")}),
        "probes": {probe: _probe_stats(rows, probe) for probe in probes},
    }


def _probe_stats(rows: list[dict[str, Any]], probe: str) -> dict[str, Any]:
    selected = [row for row in rows if row.get("probe") == probe]
    decided = [row for row in selected if row["outcome"] in {"met", "missed"}]
    family_rates: dict[str, list[str]] = defaultdict(list)
    for row in decided:
        family_rates[str(row.get("family"))].append(str(row["outcome"]))
    rates = [
        sum(outcome == "met" for outcome in outcomes) / len(outcomes)
        for outcomes in family_rates.values()
        if outcomes
    ]
    mean = sum(rates) / len(rates) if rates else None
    groups: dict[tuple[Any, ...], list[dict[str, Any]]] = defaultdict(list)
    for row in selected:
        groups[(row.get("cut"), row.get("probe"))].append(row)
    all_k_groups = 0
    all_k_met = 0
    for group in groups.values():
        k = int(group[0].get("k") or len(group))
        if len(group) != k:
            continue
        if any(row["outcome"] in {"undetermined", "errored"} for row in group):
            continue
        decided_group = [row for row in group if row["outcome"] in {"met", "missed"}]
        if len(decided_group) != k:
            continue
        all_k_groups += 1
        if all(row["outcome"] == "met" for row in decided_group):
            all_k_met += 1
    return {
        "met": sum(row["outcome"] == "met" for row in selected),
        "missed": sum(row["outcome"] == "missed" for row in selected),
        "undetermined": sum(row["outcome"] == "undetermined" for row in selected),
        "errored": sum(row["outcome"] == "errored" for row in selected),
        "inapplicable": sum(row["outcome"] == "inapplicable" for row in selected),
        "met_rate": mean,
        "family_clustered_interval": _interval(rates),
        "all_k_rate": (all_k_met / all_k_groups) if all_k_groups else None,
        "n_families": len(family_rates),
    }


def _interval(rates: list[float]) -> dict[str, Any] | None:
    if len(rates) < 2:
        return None
    mean = sum(rates) / len(rates)
    spread = statistics.stdev(rates)
    margin = _Z * spread / math.sqrt(len(rates))
    return {
        "low": mean - margin,
        "high": mean + margin,
        "method": "family-mean normal approximation",
    }


def _absent(rows: Sequence[Mapping[str, Any]], cuts: Sequence[Mapping[str, Any]]) -> list[str]:
    present = {(row.get("cut"), row.get("probe"), int(row.get("draw") or 1)) for row in rows}
    reasons = []
    for cut in cuts:
        if cut.get("shadow") or cut.get("record") != "cut":
            continue
        k = 1
        draws = [row for row in rows if row.get("cut") == cut["id"]]
        if draws:
            k = max(int(row.get("k") or 1) for row in draws)
        for probe in cut.get("probes") or []:
            for draw in range(1, k + 1):
                if (cut["id"], probe["id"], draw) not in present:
                    reasons.append(f"absent:{cut['id']}:{probe['id']}:draw {draw}")
    return reasons


def _questions(text: str) -> int:
    return text.count("?")


def _jaccard(left: str, right: str) -> float:
    a = set(_tokens(left))
    b = set(_tokens(right))
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _tokens(text: str) -> list[str]:
    return [token.strip(".,;:!?\"'()[]").lower() for token in text.split() if token.strip(".,;:!?\"'()[]")]


def _unique(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _unique_dicts(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    out = []
    for item in items:
        key = json_key(item)
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out


def json_key(item: Mapping[str, Any]) -> str:
    return str(sorted(item.items()))
