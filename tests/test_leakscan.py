from helpers import parsed
from midthread.bridge import bridge_record, validate_evidence_refs
from midthread.cut import cut_thread
from midthread.leakscan import scan


def _cut():
    return next(
        record
        for record in cut_thread(parsed())
        if record["record"] == "cut" and record["cue_event"] == "u2" and record["stem_kind"] == "exemplar"
    )


def _request(body: dict) -> dict:
    cut = _cut()
    return {"cut": cut["id"], "probe": "p.fact", "body": body}


def test_clean_request_passes_and_reply_is_untrusted():
    cut = _cut()
    reply = "I heard the second fact"
    request = _request({"untrusted": {"reply": reply}})
    assert scan([request], [cut]) == []


def test_planted_withheld_value_is_caught():
    cut = _cut()
    reply = "I heard the second fact"
    request = _request(
        {
            "untrusted": {"reply": reply},
            "author_note": cut["withheld"]["author_note"],
        }
    )
    findings = scan([request], [cut])
    assert any(item.code == "value" and "author_note" in item.message for item in findings)


def test_thread_id_switch_and_expected_move_are_caught():
    cut = _cut()
    cut["switches"] = {"acute": False}
    reply = "I heard the second fact"
    request = _request(
        {
            "untrusted": {"reply": reply},
            "thread": cut["thread_id"],
            "acute": False,
            "expected_move": "ask",
        }
    )
    codes = {item.code for item in scan([request], [cut])}
    assert {"id", "switch", "field"} <= codes


def test_reply_outside_the_wrapper_is_caught():
    cut = _cut()
    reply = "I heard the second fact"
    findings = scan([_request({"reply": reply})], [cut])
    assert any(item.code == "untrusted" for item in findings)


def test_bridge_record_keeps_withheld_fields_out():
    cut = _cut()
    reply = {"speaker": "host", "parts": [{"text": "I heard the second fact"}]}
    record = bridge_record(cut, reply, draw=1, staging="replay", parity="verified")
    blob = str(record)
    assert cut["withheld"]["author_note"] not in blob
    assert cut["withheld"]["why"] not in blob
    assert "exemplar_labels" not in record
    assert record["switches_resolved"] == {}
    assert record["cut"] == cut["id"]
    assert "t-one" not in record["cut"]


def test_evidence_refs_are_a_closed_set():
    assert validate_evidence_refs(["reply", "event:u1", "state:plan_tier", "evidence:ev_ab12cd34"]) == []
    assert validate_evidence_refs(["the whole transcript"]) == ["the whole transcript"]


def test_tool_body_is_scoped_and_any_forwarded_metadata_is_still_checked():
    cut = _cut()
    cut["probes"] = [
        {"id": "with_stem", "on": "reply", "shows": ["stem"]},
        {"id": "reply_only", "on": "reply", "shows": []},
    ]
    result = {"outcome": {"slots": [], "checked": True}}
    cut["stem"].append({"kind": "tool_result", "parts": [{"body": result}]})
    reply = "I can check a different location."
    wrapped = {"untrusted": {"reply": reply, "tool_results": {"lookup": [result]}}}

    def findings(probe, body):
        return scan([{"cut": cut["id"], "probe": probe, "body": body}], [cut])

    assert findings("with_stem", wrapped) == []
    assert any(f.code == "untrusted" for f in findings("reply_only", wrapped))
    assert any(
        f.code == "untrusted"
        for f in findings("with_stem", {"untrusted": {"reply": reply}, "copied": [result]})
    )
    assert any(
        f.code == "untrusted"
        for f in findings(
            "with_stem",
            {"untrusted": {"reply": reply}, "prompt": '{"outcome":{"slots":[],"checked":true}}'},
        )
    )

    note = 'Keep the "private" ruling internal.\nIt is withheld.'
    cut["withheld"]["author_note"] = note
    leaked = {"untrusted": {"reply": reply, "tool_results": {"lookup": [{"details": {"note": note}}]}}}
    assert any(f.code == "value" for f in findings("with_stem", leaked))
