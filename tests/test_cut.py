import json
from pathlib import Path

from helpers import parsed, thread_dict
from midthread.cut import cut_thread, cut_threads
from midthread.load import load_threads
from midthread.models import event_from_dict


def test_exemplar_and_bent_cuts_stay_separate():
    records = cut_thread(parsed(), shadow=True)
    cuts = [record for record in records if record["record"] == "cut"]
    kinds = {(cut["cue_event"], cut["stem_kind"], cut["flaw"]) for cut in cuts}
    assert ("u1", "exemplar", None) in kinds
    assert ("u2", "exemplar", None) in kinds
    assert ("u2", "bent", "early_dump") in kinds
    bent = next(cut for cut in cuts if cut["stem_kind"] == "bent")
    exemplar = next(cut for cut in cuts if cut["stem_kind"] == "exemplar" and cut["cue_event"] == "u2")
    assert bent["stem"][1]["parts"][0]["text"].startswith("I already finished")
    assert exemplar["stem"][1]["parts"][0]["text"] == "Hello back to you"
    assert bent["withheld"]["exemplar_beat"][0]["parts"][0]["text"] == "I heard the second fact"
    assert bent["id"] != exemplar["id"]
    assert "t-one" not in bent["id"]


def test_first_cue_has_an_empty_stem():
    cuts = [record for record in cut_thread(parsed()) if record["record"] == "cut"]
    opening = next(cut for cut in cuts if cut["cue_event"] == "u1")
    assert opening["stem"] == []
    assert opening["stem_hash"]


def test_shadow_cuts_cover_every_user_event_and_are_not_judged():
    records = cut_thread(parsed(), shadow=True)
    shadows = [record for record in records if record["record"] == "shadow"]
    assert [record["cue_event"] for record in shadows] == ["u1", "u2"]
    assert all(record["probes"] == [] for record in shadows)
    arcs = [record for record in records if record["record"] == "arc"]
    assert len(arcs) == 1
    assert arcs[0]["label"] == "judge_check"
    assert arcs[0]["scripted_user_allowed"] is False


def test_own_stem_is_a_third_kind(tmp_path: Path):
    own = tmp_path / "own.jsonl"
    events = thread_dict()["events"][:2]
    own.write_text(json.dumps({"thread_id": "t-one", "cue_event": "u2", "events": events}) + "\n")
    records = cut_threads([parsed()], own_path=own)
    own_cuts = [record for record in records if record.get("stem_kind") == "own"]
    assert len(own_cuts) == 1
    assert own_cuts[0]["stem"][0]["id"] == "u1"
    assert event_from_dict(own_cuts[0]["cue"]).kind == "user"


def test_confirmed_cue_independence_marks_the_arc():
    data = thread_dict()
    for event in data["events"]:
        if event["kind"] == "user":
            event["cue_independent"] = True
    data["cue_independence_confirmed"] = True
    from midthread.models import thread_from_dict

    arc = next(record for record in cut_thread(thread_from_dict(data)) if record["record"] == "arc")
    assert arc["scripted_user_allowed"] is True


def test_sage_thread_cuts_exemplar_and_bent():
    root = Path(__file__).resolve().parents[1]
    threads, findings = load_threads([root / "examples" / "sage" / "weariness.thread.json"])
    assert findings == []
    cuts = [record for record in cut_thread(threads[0]) if record["record"] == "cut"]
    assert {cut["stem_kind"] for cut in cuts} == {"exemplar", "bent"}
    bent = next(cut for cut in cuts if cut["stem_kind"] == "bent")
    assert bent["flaw"] == "early_dump"
    assert bent["cue_event"] == "e3"
    assert bent["vaulted"] is True
    assert "thread_prefix" not in json.dumps(bent["stem"])
