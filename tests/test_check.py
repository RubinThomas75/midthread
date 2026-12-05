import copy
from pathlib import Path

from helpers import thread_dict
from midthread.check import check_paths, check_threads
from midthread.load import validate_thread_data
from midthread.models import thread_from_dict

ROOT = Path(__file__).resolve().parents[1]


def test_examples_pass_check():
    findings = check_paths(
        [ROOT / "examples" / "toy", ROOT / "examples" / "sage"],
        None,
    )
    toy = check_paths([ROOT / "examples" / "toy"], ROOT / "examples" / "toy" / "overlay.json")
    sage = check_paths([ROOT / "examples" / "sage"], ROOT / "examples" / "sage" / "overlay.json")
    assert findings == []
    assert toy == []
    assert sage == []


def test_schema_rejects_unknown_fields():
    data = thread_dict()
    data["risk_tier"] = "high"
    findings = validate_thread_data(data, "mem")
    assert findings
    assert findings[0].code == "schema"


def test_model_exemplar_is_rejected():
    data = thread_dict()
    data["events"][1]["produced_by"] = "model:some-model"
    findings = check_threads([thread_from_dict(data)])
    assert any(item.code == "model_exemplar" for item in findings)


def test_human_edit_needs_a_log():
    data = thread_dict()
    data["events"][1]["produced_by"] = "human-edited:draft"
    findings = check_threads([thread_from_dict(data)])
    assert any(item.code == "edit_log" for item in findings)


def test_derived_state_cannot_be_written_in_the_file():
    data = thread_dict()
    data["given_state"] = {"memory_notes": ["remembered"]}
    findings = check_threads([thread_from_dict(data)])
    assert any(item.code == "given_state" for item in findings)


def test_family_needs_a_foil_and_a_vaulted_cue():
    data = thread_dict()
    data["bent_stems"] = []
    data["cues"][1]["vaulted"] = False
    findings = check_threads([thread_from_dict(data)])
    codes = {item.code for item in findings}
    assert "family_foil" in codes
    assert "family_vault" in codes


def test_paraphrases_share_a_pool():
    first = thread_from_dict(thread_dict())
    other = copy.deepcopy(thread_dict())
    other["id"] = "t-two"
    other["pool"] = "vault"
    findings = check_threads([first, thread_from_dict(other)])
    assert any(item.code == "family_pool" for item in findings)


def test_every_probe_needs_a_foil():
    data = thread_dict()
    data["reply_foils"] = [data["reply_foils"][0]]
    findings = check_threads([thread_from_dict(data)])
    assert any(item.code == "probe_foil" for item in findings)


def test_cue_must_point_at_a_user_event():
    data = thread_dict()
    data["cues"][0]["at_event"] = "a1"
    findings = check_threads([thread_from_dict(data)])
    assert any(item.code == "cue_target" for item in findings)


def test_alternation_is_off_unless_the_overlay_asks():
    data = thread_dict()
    data["events"].insert(
        2,
        {
            "id": "a1b",
            "kind": "assistant",
            "speaker": "guest",
            "produced_by": "human:ada",
            "parts": [{"text": "I will answer after the host."}],
        },
    )
    thread = thread_from_dict(data)
    assert check_threads([thread]) == []
    findings = check_threads([thread], {"require_role_alternation": True})
    assert any(item.code == "alternation" for item in findings)


def test_cue_independence_needs_a_human_confirmation():
    data = thread_dict()
    for event in data["events"]:
        if event["kind"] == "user":
            event["cue_independent"] = True
    findings = check_threads([thread_from_dict(data)])
    assert any(item.code == "cue_independent" for item in findings)
    data["cue_independence_confirmed"] = True
    assert check_threads([thread_from_dict(data)]) == []


def test_bent_stem_replaces_one_upstream_event():
    data = thread_dict()
    data["bent_stems"][0]["replace_event"] = "u2"
    findings = check_threads([thread_from_dict(data)])
    assert any(item.code == "bent_target" for item in findings)
