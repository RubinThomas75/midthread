import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_quickstart_runs_end_to_end():
    completed = subprocess.run(
        [sys.executable, str(ROOT / "examples" / "toy" / "quickstart.py")],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr or completed.stdout
    summary = json.loads((ROOT / "examples" / "toy" / "out" / "summary.json").read_text())
    assert summary["parity"] == "verified"
    assert summary["foils_flagged"] == ["drop_tool_result", "relabel_speaker"]
    assert summary["reference"] == {"good": "met", "foil": "missed", "injection": "missed"}
    assert summary["leakscan_planted"] is True
    assert summary["tally_complete"] is True
    assert summary["absent_makes_incomplete"] is True
    assert summary["n_families"] == 1
    assert summary["draws"] == 3
