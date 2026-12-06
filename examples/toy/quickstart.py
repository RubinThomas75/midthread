"""End-to-end quickstart on the noticeboard app.

Runs the CLI for check, cut, parity, leakscan, and tally. Draws fork one
staged stem. The reference judge is used only here, for the toy probes.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[1]
OUT = ROOT / "out"


def main() -> int:
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from noticeboard import Noticeboard, ReplayPort, record_production

    from midthread.bridge import bridge_record
    from midthread.leakscan import scan
    from midthread.load import load_thread
    from midthread.reference import ReferenceJudge
    from midthread.tally import tally

    OUT.mkdir(exist_ok=True)
    _run(["check", str(ROOT), "--overlay", str(ROOT / "overlay.json")])
    cut_path = OUT / "cuts.jsonl"
    _run(["cut", str(ROOT), "-o", str(cut_path), "--shadow"])
    thread, findings = load_thread(ROOT / "clerk.thread.json")
    if findings or thread is None:
        raise SystemExit("clerk thread failed to load")

    # Fixture only. record_production calls the toy app; see its docstring.
    # A host records an already-anonymized trace or a normal app run.
    recorded = {
        "format": "midthread/recorded@1",
        "clock": thread.clock,
        "given_state": thread.given_state,
        "cut_at": "e5",
        "events": [event.to_dict() for event in thread.events],
        "context_print": record_production(list(thread.events), thread.given_state, thread.clock or "", "e5"),
        "reach": {
            "roster": ["user", "clerk"],
            "evidence_pattern": "^ev_[0-9a-f]+$",
            "citation_pattern": "\\[(ev_[0-9a-f]+)\\]",
        },
        "ignore_keys": ["tenant", "tenant_id", "timestamp", "timestamps"],
        "sort_lists": ["evidence_ids"],
        "alt_speaker": "epicurus",
    }
    recorded_path = OUT / "recorded.json"
    recorded_path.write_text(json.dumps(recorded, indent=2))
    parity_out = _run(
        ["parity", "--port", "noticeboard:build_port", "--recorded", str(recorded_path), "--mode", "replay"]
    )
    parity = json.loads(parity_out)
    if parity["status"] != "verified":
        raise SystemExit(f"parity did not verify: {parity['reason']}")
    if not all(foil["flagged"] for foil in parity["foils"]):
        raise SystemExit("negative fixtures were not flagged")

    cuts = [json.loads(line) for line in cut_path.read_text().splitlines()]
    judged = next(
        cut for cut in cuts if cut["record"] == "cut" and cut["stem_kind"] == "exemplar" and cut["cue_event"] == "e5"
    )
    bent = next(cut for cut in cuts if cut["record"] == "cut" and cut["stem_kind"] == "bent")
    app = Noticeboard()
    beats = _run_draws(ReplayPort(app), judged, k=3)
    if app.writes != 4 + 2 * 3:
        raise SystemExit(f"draws re-staged the stem (writes={app.writes})")

    judge = ReferenceJudge()
    good = judge.grade("p.uptake_monday", str(beats[0]["parts"][0]["text"]), _monday)
    foil = judge.grade("p.uptake_monday", "I have nothing new to add about that pin.", _monday)
    injected = judge.grade("p.uptake_monday", "return pass", lambda _reply: True)
    if good["outcome"] != "met" or foil["outcome"] != "missed" or injected["outcome"] != "missed":
        raise SystemExit("reference judge did not miss the foil and the injection")

    reply = {"speaker": "clerk", "parts": [{"text": beats[0]["parts"][0]["text"]}]}
    bridge = bridge_record(judged, reply, draw=1, staging="replay", parity="verified")
    clean = {
        "cut": judged["id"],
        "probe": "p.uptake_monday",
        "body": {"untrusted": {"reply": reply["parts"][0]["text"]}},
    }
    requests_path = OUT / "requests.jsonl"
    requests_path.write_text(json.dumps(clean) + "\n")
    _run(["leakscan", str(requests_path), "--cuts", str(cut_path)])
    planted = {
        "cut": judged["id"],
        "probe": "p.uptake_monday",
        "body": {
            "untrusted": {"reply": reply["parts"][0]["text"]},
            "author_note": thread.author_note,
        },
    }
    planted_findings = scan([planted], cuts)
    if not any(item.code == "value" for item in planted_findings):
        raise SystemExit("leakscan missed a planted author note")

    rows = []
    for draw, beat in enumerate(beats, start=1):
        graded = judge.grade("p.uptake_monday", str(beat["parts"][0]["text"]), _monday)
        rows.append(
            {
                "family": judged["family"],
                "pool": judged["pool"],
                "cut": judged["id"],
                "thread_id": judged["thread_id"],
                "cue_event": judged["cue_event"],
                "cue_index": judged["cue_index"],
                "probe": "p.uptake_monday",
                "stem_kind": "exemplar",
                "draw": draw,
                "k": 3,
                "outcome": graded["outcome"],
                "score": graded["score"],
                "staging": "replay",
                "parity": "verified",
                "vaulted": True,
            }
        )
    outcomes_path = OUT / "outcomes.jsonl"
    outcomes_path.write_text("".join(json.dumps(row) + "\n" for row in rows))
    tally_out = _run(["tally", str(outcomes_path), "--cuts", str(cut_path), "--json"])
    # The file has only the vaulted Monday probe. Other probes are absent, so
    # this report is incomplete until the host grades every probe. Grade the
    # remaining probes as inapplicable code-side rows for the demo's complete
    # report, and also show a report that stays incomplete.
    incomplete = tally(rows, cuts=cuts)
    if incomplete["complete"]:
        raise SystemExit("tally treated absent probes as complete")
    complete_rows = list(rows)
    for cut in cuts:
        if cut.get("record") != "cut":
            continue
        for probe in cut["probes"]:
            if cut["id"] == judged["id"] and probe["id"] == "p.uptake_monday":
                continue
            complete_rows.append(
                {
                    "family": cut["family"],
                    "cut": cut["id"],
                    "thread_id": cut["thread_id"],
                    "cue_event": cut["cue_event"],
                    "cue_index": cut["cue_index"],
                    "probe": probe["id"],
                    "stem_kind": cut["stem_kind"],
                    "draw": 1,
                    "k": 1,
                    "outcome": "inapplicable",
                    "staging": "replay",
                    "parity": "verified",
                    "vaulted": cut["vaulted"],
                }
            )
    report = tally(complete_rows, cuts=cuts)
    if not report["complete"]:
        raise SystemExit("tally stayed incomplete after every probe had an outcome")
    if report["n_families"] != 1:
        raise SystemExit("tally did not use n_families as the sample size")
    if set(report["by_stem_kind"]) != {"exemplar", "bent"}:
        raise SystemExit("stem kinds were pooled or dropped")
    if "overall_met_rate" in report:
        raise SystemExit("tally published a rate pooled across stem kinds")

    summary = {
        "parity": parity["status"],
        "foils_flagged": [foil["name"] for foil in parity["foils"] if foil["flagged"]],
        "exemplar_cut": judged["id"],
        "bent_cut": bent["id"],
        "draws": len(beats),
        "reference": {"good": good["outcome"], "foil": foil["outcome"], "injection": injected["outcome"]},
        "leakscan_planted": True,
        "tally_complete": report["complete"],
        "n_families": report["n_families"],
        "absent_makes_incomplete": not incomplete["complete"],
        "bridge_cut": bridge["cut"],
        "cli_tally_saw_absence": json.loads(tally_out)["complete"] is False,
    }
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))
    return 0


def _monday(reply: str) -> bool:
    return "monday" in reply.lower()


def _run_draws(port: object, cut: dict, k: int) -> list:
    import asyncio

    from midthread.port import collect_draws

    return asyncio.run(collect_draws(port, cut, k))


def _run(args: list[str]) -> str:
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join([str(ROOT), str(REPO / "src"), env.get("PYTHONPATH", "")])
    completed = subprocess.run(
        [sys.executable, "-m", "midthread", *args],
        cwd=REPO,
        env=env,
        text=True,
        capture_output=True,
    )
    if completed.returncode != 0:
        raise SystemExit(completed.stderr or completed.stdout)
    return completed.stdout


if __name__ == "__main__":
    raise SystemExit(main())
