import json
import os
import subprocess
import sys
from pathlib import Path

from midthread.cli import main

ROOT = Path(__file__).resolve().parents[1]


def test_check_and_cut_commands(tmp_path: Path):
    overlay = ROOT / "examples" / "toy" / "overlay.json"
    assert main(["check", str(ROOT / "examples" / "toy"), "--overlay", str(overlay)]) == 0
    out = tmp_path / "cuts.jsonl"
    assert main(["cut", str(ROOT / "examples" / "sage"), "-o", str(out), "--shadow"]) == 0
    records = [json.loads(line) for line in out.read_text().splitlines()]
    assert {record["record"] for record in records} >= {"cut", "shadow", "arc"}
    assert main(["check", str(tmp_path / "missing.thread.json")]) == 1


def test_there_is_no_judge_or_compare_command():
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join([str(ROOT / "src"), env.get("PYTHONPATH", "")])
    completed = subprocess.run(
        [sys.executable, "-m", "midthread", "--help"],
        cwd=ROOT,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    assert "{check,cut,parity,leakscan,tally}" in completed.stdout
    assert "compare" not in completed.stdout
    assert "harbor" not in completed.stdout


def test_leakscan_command(tmp_path: Path):
    cuts = tmp_path / "cuts.jsonl"
    assert main(["cut", str(ROOT / "examples" / "toy"), "-o", str(cuts)]) == 0
    records = [json.loads(line) for line in cuts.read_text().splitlines()]
    cut = next(record for record in records if record["cue_event"] == "e5" and record["stem_kind"] == "exemplar")
    reply = "I can pin the electric bill for Monday."
    clean = tmp_path / "clean.jsonl"
    body = {"untrusted": {"reply": reply}}
    clean.write_text(json.dumps({"cut": cut["id"], "probe": "p.uptake_monday", "body": body}) + "\n")
    assert main(["leakscan", str(clean), "--cuts", str(cuts)]) == 0
    planted = tmp_path / "planted.jsonl"
    planted.write_text(
        json.dumps(
            {
                "cut": cut["id"],
                "probe": "p.uptake_monday",
                "body": {"untrusted": {"reply": reply}, "author_note": cut["withheld"]["author_note"]},
            }
        )
        + "\n"
    )
    assert main(["leakscan", str(planted), "--cuts", str(cuts)]) == 1
