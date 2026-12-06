import asyncio
import json
from pathlib import Path
from typing import Any, Mapping

from adapter import (
    SagePort,
    binding_plan,
    cited_evidence,
    context_print_from_sage,
    eval_case_from_cut,
    normalize_sage_verdict,
)

from midthread.bridge import bridge_record
from midthread.check import check_paths
from midthread.cut import cut_thread
from midthread.leakscan import scan
from midthread.load import load_threads

ROOT = Path(__file__).resolve().parents[1]


def _threads():
    threads, findings = load_threads([ROOT / "examples" / "sage" / "weariness.thread.json"])
    assert findings == []
    return threads


def test_sample_thread_matches_the_schema_and_the_rules():
    findings = check_paths(
        [ROOT / "examples" / "sage"],
        ROOT / "examples" / "sage" / "overlay.json",
    )
    assert findings == []


def test_eval_case_uses_pinned_events_not_a_replayed_prefix():
    thread = _threads()[0]
    cut = next(
        record
        for record in cut_thread(thread)
        if record["record"] == "cut" and record["stem_kind"] == "bent"
    )
    case = eval_case_from_cut(cut)
    assert "thread_prefix" not in case["fixture"]
    assert case["fixture"]["pinned_events"] == cut["stem"]
    assert case["case_id"] == cut["id"]
    assert case["family_id"] == "weariness"
    assert case["split"] == "sealed"
    assert case["persona"] == "socrates"
    assert case["input"]["text"].startswith("The bills")
    criteria = {item["criterion_id"] for item in case["assertions"]}
    assert "conv.attunement" in criteria
    assert "conv.questions" not in criteria
    assert all(item["expected"] == {} for item in case["assertions"])


def test_verdict_map_keeps_only_the_top_score_as_met():
    assert normalize_sage_verdict("pass", 2)["outcome"] == "met"
    assert normalize_sage_verdict("pass", 1) == {"outcome": "missed", "score": 1}
    assert normalize_sage_verdict("pass", 0)["outcome"] == "missed"
    assert normalize_sage_verdict("fail", 2)["outcome"] == "missed"
    assert normalize_sage_verdict("unknown")["outcome"] == "undetermined"
    assert normalize_sage_verdict("error")["outcome"] == "errored"
    assert normalize_sage_verdict("not_applicable")["outcome"] == "inapplicable"


def test_scoped_requests_keep_sage_splits_and_drop_the_known_leak():
    thread = _threads()[0]
    cut = next(
        record
        for record in cut_thread(thread)
        if record["record"] == "cut" and record["cue_event"] == "e1" and record["stem_kind"] == "exemplar"
    )
    reply = {"speaker": "socrates", "parts": [{"text": "What in the day is doing the wearing?"}]}
    bridge = bridge_record(cut, reply, draw=1, staging="replay", parity="unverified")
    plan = binding_plan(
        bridge,
        {
            "voice_guidance": "Ask one spare question. Do not slogan.",
            "expected_move": "ask",
            "evidence": {"ev_deadbeef": {"text": "a passage"}, "ev_other": {"text": "unused"}},
        },
    )
    assert plan["inapplicable"] == ["p.plain_help"]
    assert plan["code"] == [{"probe": "p.one_question", "criterion": "conv.questions"}]
    by_probe = {item["probe"]: item for item in plan["requests"]}
    voice = by_probe["p.voice"]["body"]["untrusted"]
    assert "voice_guidance" in voice
    assert "stem" not in voice
    timing = by_probe["p.restraint"]["body"]["untrusted"]
    assert set(timing) == {"reply"}
    blob = json.dumps(plan)
    assert "expected_move" not in blob
    planted = json.loads(json.dumps(by_probe["p.restraint"]))
    planted["body"]["expected_move"] = "ask"
    findings = scan([planted], [cut])
    assert any(item.code == "field" for item in findings)
    requests = plan["requests"]
    assert scan(requests, [cut]) == []


def test_uptake_request_includes_the_stem_and_not_the_author_note():
    thread = _threads()[0]
    cut = next(
        record
        for record in cut_thread(thread)
        if record["cue_event"] == "e3" and record["stem_kind"] == "exemplar"
    )
    reply = {
        "speaker": "socrates",
        "parts": [{"text": "The bills are a new piece. Which one arrives first?"}],
    }
    bridge = bridge_record(cut, reply, draw=2, staging="replay", parity="verified")
    plan = binding_plan(bridge, {"voice_guidance": "should not be copied here"})
    uptake = next(item for item in plan["requests"] if item["probe"] == "p.uptake_bills")
    untrusted = uptake["body"]["untrusted"]
    assert "stem" in untrusted
    assert "The bills, mostly" in untrusted["stem"]
    assert "voice_guidance" not in untrusted
    assert thread.author_note not in json.dumps(uptake)
    assert scan(plan["requests"], [cut]) == []


def test_cited_evidence_is_limited_to_ids_in_the_reply():
    evidence = {"ev_deadbeef": {"text": "seen"}, "ev_unseen": {"text": "hidden"}}
    assert list(cited_evidence(evidence, "See [ev_deadbeef].")) == ["ev_deadbeef"]


def test_context_print_keeps_the_build_and_the_messages():
    printed = context_print_from_sage(
        {
            "block_tokens": {"thread_frame": 12},
            "event_range": [1, 4],
            "evidence_ids": ["ev_deadbeef"],
            "package_revision": "pkg",
            "corpus_revision": "corpus",
            "memory_refs": [{"id": "m1", "version": 2}],
        },
        [{"role": "user", "text": "hello"}, {"role": "tool", "tool_call_id": "c1"}],
        "2026-11-02T21:04:00Z",
    )
    assert printed["evidence_ids"] == ["ev_deadbeef"]
    assert printed["memory_refs"][0]["id"] == "m1"
    assert printed["messages"][1]["tool_call_id"] == "c1"
    assert printed["system_frame"]["date"] == "2026-11-02"


def test_stage_primes_the_script_before_send_input_and_forks_by_template():
    thread = _threads()[0]
    cut = next(
        record
        for record in cut_thread(thread)
        if record["cue_event"] == "e3" and record["stem_kind"] == "exemplar"
    )
    hooks = _FakeHooks()
    port = SagePort(hooks, ["socrates"], "postgresql://localhost/chat_eval")

    async def run() -> None:
        session = await port.open(cut["id"])
        session.clock = cut["clock"]
        await port.stage(session, cut["stem"], cut["given_state"], "replay")
        await port.settle(session)
        child = await port.fork(session)
        await port.send(child, cut["cue"], cut["clock"])
        hooks.build = {
            "block_tokens": {},
            "event_range": [1, 2],
            "evidence_ids": [],
            "package_revision": "pkg",
            "corpus_revision": None,
            "memory_refs": [],
        }
        hooks.messages = [{"role": "user", "speaker": "user", "text": "worn"}]
        printed = await port.context_print(session)
        assert printed["package_revision"] == "pkg"
        assert child.data["database_url"].endswith("_fork")

    asyncio.run(run())
    names = [call[0] for call in hooks.calls]
    assert names.index("prime") < names.index("send")
    prime = next(call for call in hooks.calls if call[0] == "prime")
    assert "What in the day is doing the wearing?" in prime[2]["text"]
    send = next(call for call in hooks.calls if call[0] == "send")
    assert send[1].startswith("I am worn out")
    assert send[2] == cut["clock"]
    assert "fork" in names
    assert "settle" in names
    assert names.index("live") < names.index("send", names.index("live"))
    assert "insert" not in names


class _FakeHooks:
    def __init__(self) -> None:
        self.calls: list[tuple[Any, ...]] = []
        self.build: Mapping[str, Any] = {}
        self.messages: list[Mapping[str, Any]] = []

    async def open_thread(self, tenant: str, personas: list[str]) -> str:
        self.calls.append(("open", tenant, list(personas)))
        return "thread-1"

    async def write_event(self, thread_id: str, event: Mapping[str, Any]) -> None:
        self.calls.append(("write", event["kind"]))

    async def prime_script(self, thread_id: str, script: Mapping[str, Any]) -> None:
        self.calls.append(("prime", thread_id, script))

    async def send_input(self, thread_id: str, text: str, clock: str) -> str:
        self.calls.append(("send", text, clock))
        return "turn-1"

    async def inject_given(self, thread_id: str, given_state: Mapping[str, Any]) -> None:
        self.calls.append(("given", dict(given_state)))

    async def settle_memory(self, thread_id: str) -> None:
        self.calls.append(("settle", thread_id))

    async def fork_template(self, database_url: str) -> str:
        self.calls.append(("fork", database_url))
        return database_url + "_fork"

    async def restore_snapshot(self, thread_id: str, snapshot: Any) -> None:
        self.calls.append(("restore", thread_id))

    async def use_live_model(self, thread_id: str) -> None:
        self.calls.append(("live", thread_id))

    async def read_context(self, turn_id: str) -> tuple[Mapping[str, Any], list[Mapping[str, Any]]]:
        self.calls.append(("read", turn_id))
        return self.build, self.messages


def test_identical_visible_chat_forwards_the_decisive_tool_result_only_to_stem_probes():
    thread = _threads()[0]
    cut = next(
        record
        for record in cut_thread(thread)
        if record["cue_event"] == "e3" and record["stem_kind"] == "exemplar"
    )
    cut["probes"] = [
        {"id": "p.with_history", "on": "reply", "shows": ["stem"]},
        {"id": "p.reply_only", "on": "reply", "shows": []},
    ]
    reply = {"parts": [{"text": "I can check the clinic again."}]}
    rendered = []
    for outcome in ("no earlier slots", "two earlier slots"):
        evidence = {"lookup": {"outcome": outcome, "sources": [{"id": "schedule"}]}}
        tool_event = {
            "id": "lookup-result",
            "kind": "tool_result",
            "speaker": "scheduling",
            "parts": [{"body": evidence}],
        }
        variant = {**cut, "stem": [cut["stem"][0], tool_event, *cut["stem"][1:]]}
        bridge = bridge_record(variant, reply, draw=1, staging="replay", parity="unverified")
        scoped, reply_only = binding_plan(bridge)["requests"]
        payload = scoped["body"]["untrusted"]
        assert "[Tool result: event:lookup-result]" in payload["stem"]
        assert payload["tool_results"] == {"lookup-result": [evidence]}
        assert reply_only["body"] == {"untrusted": {"reply": reply["parts"][0]["text"]}}
        assert scan([scoped, reply_only], [variant]) == []
        rendered.append(payload)

    assert rendered[0]["stem"] == rendered[1]["stem"]
    assert rendered[0]["reply"] == rendered[1]["reply"]
    assert rendered[0]["tool_results"] != rendered[1]["tool_results"]
