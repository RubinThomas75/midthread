import asyncio
from typing import Any, Mapping

from midthread.models import Event
from midthread.parity import drop_tool_result, relabel_speaker, run_parity
from midthread.port import ReplayPort, Session, StatelessPort


def test_replay_verifies_and_negative_fixtures_are_flagged():
    from noticeboard import Noticeboard, record_production

    thread = toy_thread()
    recorded = _recorded(thread, record_production)
    report = asyncio.run(run_parity(ReplayPort(Noticeboard()), recorded, mode="replay"))
    assert report.status == "verified", report.reason
    assert report.fidelity == "replay"
    assert [foil["name"] for foil in report.foils] == ["drop_tool_result", "relabel_speaker"]
    assert all(foil["flagged"] and foil["differences"] for foil in report.foils)


def test_a_port_that_ignores_the_stem_fails_the_foils():
    from noticeboard import record_production

    thread = toy_thread()
    recorded = _recorded(thread, record_production)
    report = asyncio.run(run_parity(_Blind(recorded["context_print"]), recorded))
    assert report.status == "failed"
    assert all(not foil["flagged"] for foil in report.foils)
    assert "not flagged" in report.reason


def test_direct_mode_does_not_match_production_memory():
    from noticeboard import Noticeboard, record_production

    thread = toy_thread()
    recorded = _recorded(thread, record_production)
    report = asyncio.run(run_parity(ReplayPort(Noticeboard()), recorded, mode="direct"))
    assert report.status == "failed"
    assert report.fidelity == "low"
    assert report.round_trip


def test_missing_print_is_unverified_not_a_self_check():
    report = asyncio.run(
        run_parity(
            StatelessPort(),
            {"events": [], "cut_at": "u1", "context_print": None, "reason": "nothing logged"},
        )
    )
    assert report.status == "unverified"
    assert report.foils == []


def test_fixture_mutators_change_one_event():
    events = list(toy_thread().events)
    dropped = drop_tool_result(events)
    assert len(dropped) == len(events) - 1
    assert all(event.kind != "tool_result" or event.id != "e3" for event in dropped)
    relabeled = relabel_speaker(events, "epicurus")
    assistants = [event for event in relabeled if event.kind == "assistant"]
    assert assistants[0].speaker == "epicurus"
    assert assistants[1].speaker == "clerk"


def test_repeat_ignores_tenant_ids():
    from noticeboard import Noticeboard, record_production

    thread = toy_thread()
    recorded = _recorded(thread, record_production)
    report = asyncio.run(run_parity(ReplayPort(Noticeboard()), recorded))
    assert report.repeat == []


def test_snapshot_restores_a_settled_store():
    from noticeboard import Noticeboard

    thread = toy_thread()
    app = Noticeboard()
    port = ReplayPort(app)

    async def run() -> tuple[Mapping[str, Any], Mapping[str, Any]]:
        session = await port.open("cut")
        session.clock = thread.clock or ""
        await port.stage(session, list(thread.events[:5]), thread.given_state, "replay")
        await port.settle(session)
        original = await port.context_print(session)
        port.remember_snapshot(session)
        other = await port.open("cut-2")
        other.clock = session.clock
        other.data["snapshot"] = session.data["snapshot"]
        await port.stage(other, [], {}, "snapshot")
        await port.settle(other)
        restored = await port.context_print(other)
        return original, restored

    original, restored = asyncio.run(run())
    assert original["memory"]
    assert restored["memory"] == original["memory"]
    assert restored["evidence_ids"] == original["evidence_ids"]
    assert restored["tenant"] != original["tenant"]


def test_draws_fork_instead_of_restaging():
    from noticeboard import Noticeboard, ReplayPort

    from midthread.port import collect_draws

    thread = toy_thread()
    app = Noticeboard()
    cuts_stem = [event.to_dict() for event in thread.events[:4]]
    cut = {
        "id": "c-demo",
        "clock": thread.clock,
        "given_state": thread.given_state,
        "stem": cuts_stem,
        "cue": thread.events[4].to_dict(),
    }
    beats = asyncio.run(collect_draws(ReplayPort(app), cut, 3))
    assert len(beats) == 3
    assert app.writes == 4 + 2 * 3


def test_sessions_do_not_share_memory():
    from noticeboard import Noticeboard, ReplayPort

    app = Noticeboard()
    port = ReplayPort(app)
    thread = toy_thread()

    async def run() -> tuple[list[str], list[str]]:
        first = await port.open("a")
        second = await port.open("b")
        first.clock = second.clock = thread.clock or ""
        await port.stage(first, [thread.events[0]], {}, "replay")
        await port.settle(first)
        await port.stage(second, [], {}, "replay")
        await port.settle(second)
        return (await port.context_print(first))["memory"], (await port.context_print(second))["memory"]

    remembered, empty = asyncio.run(run())
    assert remembered and empty == []


class _Blind:
    modes = {"replay"}

    def __init__(self, print_: Mapping[str, Any]) -> None:
        self.print_ = print_

    async def open(self, cut_id: str) -> Session:
        return Session(cut_id=cut_id, tenant="blind")

    async def stage(self, session: Session, stem: Any, given_state: Any, mode: str) -> None:
        return None

    async def settle(self, session: Session) -> None:
        return None

    async def fork(self, session: Session) -> Session:
        return Session(cut_id=session.cut_id, tenant="blind-fork", clock=session.clock)

    async def send(self, session: Session, cue: Event, clock: str) -> Mapping[str, Any]:
        return {}

    async def context_print(self, session: Session) -> Mapping[str, Any]:
        return self.print_

    async def close(self, session: Session) -> None:
        return None


def _recorded(thread: Any, record_production: Any) -> dict[str, Any]:
    return {
        "clock": thread.clock,
        "given_state": thread.given_state,
        "cut_at": "e5",
        "events": [event.to_dict() for event in thread.events],
        "context_print": record_production(list(thread.events), thread.given_state, thread.clock, "e5"),
        "reach": {
            "roster": ["user", "clerk"],
            "evidence_pattern": "^ev_[0-9a-f]+$",
            "citation_pattern": "\\[(ev_[0-9a-f]+)\\]",
        },
        "ignore_keys": ["tenant", "tenant_id", "timestamp", "timestamps"],
        "sort_lists": ["evidence_ids"],
        "alt_speaker": "epicurus",
    }


def toy_thread() -> Any:
    from pathlib import Path

    from midthread.load import load_thread

    thread, findings = load_thread(Path(__file__).resolve().parents[1] / "examples" / "toy" / "clerk.thread.json")
    assert findings == [] and thread is not None
    return thread


def test_chat_only_parity_replaces_the_tool_control_with_an_earlier_assistant_drop():
    from noticeboard import Noticeboard, record_production

    thread = toy_thread()
    events = [event for event in thread.events if event.kind not in {"tool_call", "tool_result"}]
    # A result after the cue cannot serve as the negative control.
    events.append(next(event for event in thread.events if event.kind == "tool_result"))
    recorded = {
        "events": [event.to_dict() for event in events],
        "cut_at": "e5",
        "context_print": record_production(events, {}, thread.clock, "e5"),
        "clock": thread.clock,
    }
    report = asyncio.run(run_parity(ReplayPort(Noticeboard()), recorded))
    assert report.status == "verified", report.reason
    assert [foil["name"] for foil in report.foils] == ["drop_assistant_message", "relabel_speaker"]
    assert all(foil["flagged"] and foil["differences"] for foil in report.foils)

    blind = asyncio.run(run_parity(_Blind(recorded["context_print"]), recorded))
    assert blind.status == "failed"
    assert all(not foil["flagged"] for foil in blind.foils)


def test_a_recording_without_prior_assistant_events_explains_the_missing_control():
    from noticeboard import Noticeboard, record_production

    thread = toy_thread()
    cue = thread.events[0]
    recorded = {
        "events": [event.to_dict() for event in thread.events],
        "cut_at": cue.id,
        "context_print": record_production([cue], {}, thread.clock, cue.id),
        "clock": thread.clock,
    }
    report = asyncio.run(run_parity(ReplayPort(Noticeboard()), recorded))
    assert report.status == "failed"
    assert "drop_assistant_message could not run" in report.reason
    assert "no assistant event before the cue" in report.reason
