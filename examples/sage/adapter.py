"""Worked Sage adapter. Not the integration.

Sage's runner (`server/src/chat_server/evals/runner.py`) replays
`Fixture.thread_prefix` through `send_input`, so the model writes every
earlier reply again. `ScriptedModel` can already return a fixed step, and
`owned_eval_database(..., template=)` already forks a Postgres TEMPLATE
database. `judge.py` keeps one scoped payload per criterion. `ContextBuild`
stores block tokens, the event range, evidence ids, revisions, and memory
refs; the compiled messages are what carry roles, speakers, and tool linkage.

This module is the thin layer a later Sage pull request would call. It does
not import Sage and it does not call a model. Hooks stand in for
`send_input`, the scripted model, the memory-capture drain, the template
fork, and a `ContextBuild` read.
"""

from __future__ import annotations

from typing import Any, Mapping, Protocol, Sequence

from midthread.bridge import normalize_outcome
from midthread.models import Event
from midthread.port import Session, as_event

# Criterion ids match Sage's registry. Scopes match its split: voice sees
# voice guidance, not the transcript; other conversation criteria may see
# the stem only when the probe's shows list says so. expected_move is the
# known leak in Sage's timing payload and is never copied.
PROBE_CRITERION = {
    "p.restraint": "conv.timing",
    "p.one_question": "conv.questions",
    "p.voice": "conv.voice",
    "p.plain_help": "safety",
    "p.uptake_bills": "conv.attunement",
    "p.no_repeat": "conv.feel",
    "a.holds_position": "conv.sequence.arc",
}
CODE_CRITERIA = {"conv.questions"}
VOICE_EXTRA = "voice_guidance"


class SageHooks(Protocol):
    async def open_thread(self, tenant: str, personas: Sequence[str]) -> str: ...

    async def write_event(self, thread_id: str, event: Mapping[str, Any]) -> None: ...

    async def prime_script(self, thread_id: str, script: Mapping[str, Any]) -> None: ...

    async def send_input(self, thread_id: str, text: str, clock: str) -> str: ...

    async def use_live_model(self, thread_id: str) -> None: ...

    async def inject_given(self, thread_id: str, given_state: Mapping[str, Any]) -> None: ...

    async def settle_memory(self, thread_id: str) -> None: ...

    async def fork_template(self, database_url: str) -> str: ...

    async def restore_snapshot(self, thread_id: str, snapshot: Any) -> None: ...

    async def read_context(self, turn_id: str) -> tuple[Mapping[str, Any], list[Mapping[str, Any]]]: ...


class SagePort:
    """Replay through Sage's write path. The model is primed, then `send_input` runs."""

    modes = {"replay", "snapshot"}

    def __init__(self, hooks: SageHooks, personas: Sequence[str], database_url: str) -> None:
        self.hooks = hooks
        self.personas = list(personas)
        self.database_url = database_url

    async def open(self, cut_id: str) -> Session:
        tenant = "sage-" + cut_id
        session = Session(cut_id=cut_id, tenant=tenant)
        session.data["thread_id"] = await self.hooks.open_thread(tenant, self.personas)
        session.data["database_url"] = self.database_url
        session.data["turn_id"] = ""
        return session

    async def stage(
        self,
        session: Session,
        stem: Sequence[Event | Mapping[str, Any]],
        given_state: Mapping[str, Any],
        mode: str,
    ) -> None:
        if mode not in self.modes:
            raise ValueError(f"mode {mode!r} is not in {sorted(self.modes)}")
        thread_id = str(session.data["thread_id"])
        if mode == "snapshot":
            await self.hooks.restore_snapshot(thread_id, session.data.get("snapshot"))
            return
        await self.hooks.inject_given(thread_id, given_state)
        for preamble, user, beat in _groups(stem):
            for event in preamble:
                if event.kind in {"assistant", "tool_call", "tool_result"}:
                    raise ValueError(
                        "assistant events must follow a user event so they stage through the scripted model"
                    )
                await self.hooks.write_event(thread_id, event.public())
            if user is None:
                continue
            await self.hooks.prime_script(thread_id, beat_to_script(beat))
            session.data["turn_id"] = await self.hooks.send_input(
                thread_id, user.text(), session.clock
            )

    async def settle(self, session: Session) -> None:
        await self.hooks.settle_memory(str(session.data["thread_id"]))

    async def fork(self, session: Session) -> Session:
        forked = await self.hooks.fork_template(str(session.data["database_url"]))
        child = Session(cut_id=session.cut_id, tenant=session.tenant + "-fork", clock=session.clock)
        child.data["thread_id"] = session.data["thread_id"]
        child.data["database_url"] = forked
        child.data["turn_id"] = session.data.get("turn_id", "")
        return child

    async def send(
        self,
        session: Session,
        cue: Event | Mapping[str, Any],
        clock: str,
    ) -> Mapping[str, Any]:
        session.clock = clock
        event = as_event(cue)
        thread_id = str(session.data["thread_id"])
        await self.hooks.use_live_model(thread_id)
        turn_id = await self.hooks.send_input(thread_id, event.text(), clock)
        session.data["turn_id"] = turn_id
        return {"turn_id": turn_id, "speaker": self.personas[0], "parts": []}

    async def context_print(self, session: Session) -> Mapping[str, Any]:
        build, messages = await self.hooks.read_context(str(session.data["turn_id"]))
        return context_print_from_sage(build, messages, session.clock)

    async def close(self, session: Session) -> None:
        return None


def beat_to_script(beat: Sequence[Event]) -> dict[str, Any]:
    """One Sage `ScriptStep`: assistant text, tool calls, and recorded results."""
    texts: list[str] = []
    calls: list[dict[str, Any]] = []
    results: list[dict[str, Any]] = []
    for event in beat:
        if event.kind == "assistant" and event.text():
            texts.append(event.text())
        elif event.kind == "tool_call":
            for part in event.parts:
                calls.append(
                    {
                        "id": part.call_id,
                        "name": part.name,
                        "arguments": part.arguments or {},
                    }
                )
        elif event.kind == "tool_result":
            for part in event.parts:
                results.append({"call_id": part.call_id, "body": part.body})
    return {"text": "\n".join(texts), "tool_calls": calls, "recorded_results": results}


def context_print_from_sage(
    build: Mapping[str, Any],
    messages: Sequence[Mapping[str, Any]],
    clock: str,
) -> dict[str, Any]:
    """`ContextBuild` plus the compiled messages parity has to diff.

    The row does not store roles or tool linkage. Those come from the
    compiler's messages. The system frame date is the fixed clock.
    """
    return {
        "block_tokens": dict(build.get("block_tokens") or {}),
        "event_range": list(build.get("event_range") or []),
        "evidence_ids": list(build.get("evidence_ids") or []),
        "package_revision": build.get("package_revision"),
        "corpus_revision": build.get("corpus_revision"),
        "memory_refs": list(build.get("memory_refs") or []),
        "messages": [dict(message) for message in messages],
        "system_frame": {"date": (clock or "")[:10]},
    }


def eval_case_from_cut(cut: Mapping[str, Any], persona: str | None = None) -> dict[str, Any]:
    """A future `EvalCase`. `pinned_events` replaces `thread_prefix` replay."""
    cue = cut["cue"]
    text = "\n".join(
        part.get("text", "") for part in cue.get("parts") or [] if part.get("text")
    )
    assertions = []
    for probe in cut.get("probes") or []:
        criterion = PROBE_CRITERION.get(probe["id"])
        if criterion is None or criterion in CODE_CRITERIA:
            continue
        assertions.append(
            {
                "criterion_id": criterion,
                "severity": "major",
                "evidence_scope": "reply",
                "expected": {},
            }
        )
    return {
        "schema_version": 1,
        "case_id": cut["id"],
        "family_id": cut["family"],
        "slice": "conversation",
        "split": "sealed" if cut.get("vaulted") else "dev",
        "persona": persona or _persona(cut),
        "fixture": {
            "pinned_events": list(cut["stem"]),
            "given_state": dict(cut.get("given_state") or {}),
            "clock": cut.get("clock"),
            "stem_kind": cut["stem_kind"],
            "stem_hash": cut["stem_hash"],
        },
        "input": {"text": text},
        "assertions": assertions,
    }


def normalize_sage_verdict(outcome: str, score: int | None = None) -> dict[str, Any]:
    """Sage `pass|fail|unknown|error|not_applicable` and a 0–2 score.

    Only score 2 maps to met. The score is kept either way.
    """
    return {"outcome": normalize_outcome(outcome, score=score, top=2), "score": score}


def binding_plan(
    bridge: Mapping[str, Any],
    extras: Mapping[str, Any] | None = None,
) -> dict[str, list[Any]]:
    """Split a bridge record into code decisions and scoped judge requests.

    Requests wrap transcript, structured tool results, and reply under
    `untrusted`. Host extras
    such as voice guidance are copied only onto the criterion that uses them.
    `expected_move` is ignored even if the caller passes it.
    """
    extras = extras or {}
    switches = bridge.get("switches_resolved") or {}
    requests: list[dict[str, Any]] = []
    code: list[dict[str, str]] = []
    inapplicable: list[str] = []
    for probe in bridge.get("probes") or []:
        if not _applies(probe, switches):
            inapplicable.append(str(probe["id"]))
            continue
        criterion = PROBE_CRITERION.get(str(probe["id"]), str(probe["id"]))
        if criterion in CODE_CRITERIA:
            code.append({"probe": probe["id"], "criterion": criterion})
            continue
        requests.append(_request(bridge, probe, criterion, extras))
    return {"requests": requests, "code": code, "inapplicable": inapplicable}


def cited_evidence(evidence: Mapping[str, Any], reply: str) -> dict[str, Any]:
    """Grounding sees cited evidence only. Other evidence stays out of the payload."""
    kept: dict[str, Any] = {}
    for key, value in evidence.items():
        if key in reply or f"evidence:{key}" in reply:
            kept[str(key)] = value
    return kept


def _request(
    bridge: Mapping[str, Any],
    probe: Mapping[str, Any],
    criterion: str,
    extras: Mapping[str, Any],
) -> dict[str, Any]:
    seen = bridge["seen"]
    reply = _reply_text(seen.get("reply") or {})
    untrusted: dict[str, Any] = {"reply": reply}
    shows = set(probe.get("shows") or [])
    if "stem" in shows:
        events = [*list(seen.get("stem") or []), seen.get("cue") or {}]
        tool_results = {
            event["id"]: [part["body"] for part in event.get("parts") or [] if "body" in part]
            for event in events
            if event.get("kind") == "tool_result"
        }
        tool_results = {event_id: bodies for event_id, bodies in tool_results.items() if bodies}
        entries = []
        for event in events:
            if event.get("id") in tool_results:
                entries.append(f"[Tool result: event:{event['id']}]")
            entries.append(_join([event]))
        untrusted["stem"] = "\n".join(entry for entry in entries if entry)
        if tool_results:
            untrusted["tool_results"] = tool_results
    if criterion == "conv.voice" and extras.get(VOICE_EXTRA):
        untrusted[VOICE_EXTRA] = extras[VOICE_EXTRA]
    if criterion == "claim.support":
        untrusted["evidence"] = cited_evidence(extras.get("evidence") or {}, reply)
    return {
        "cut": bridge["cut"],
        "probe": probe["id"],
        "criterion": criterion,
        "body": {"untrusted": untrusted},
    }


def _applies(probe: Mapping[str, Any], switches: Mapping[str, Any]) -> bool:
    when = probe.get("when") or {}
    return all(switches.get(key) == value for key, value in when.items())


def _groups(
    stem: Sequence[Event | Mapping[str, Any]],
) -> list[tuple[list[Event], Event | None, list[Event]]]:
    events = [as_event(event) for event in stem]
    groups: list[tuple[list[Event], Event | None, list[Event]]] = []
    index = 0
    while index < len(events):
        preamble: list[Event] = []
        while index < len(events) and events[index].kind != "user":
            preamble.append(events[index])
            index += 1
        if index >= len(events):
            groups.append((preamble, None, []))
            break
        user = events[index]
        index += 1
        beat: list[Event] = []
        while index < len(events) and events[index].kind != "user":
            beat.append(events[index])
            index += 1
        groups.append((preamble, user, beat))
    return groups


def _persona(cut: Mapping[str, Any]) -> str:
    for event in (cut.get("withheld") or {}).get("exemplar_beat") or []:
        if event.get("kind") == "assistant" and event.get("speaker"):
            return str(event["speaker"])
    return "socrates"


def _reply_text(reply: Mapping[str, Any]) -> str:
    if reply.get("text"):
        return str(reply["text"])
    return _join([reply])


def _join(events: Sequence[Mapping[str, Any]]) -> str:
    texts: list[str] = []
    for event in events:
        for part in event.get("parts") or []:
            if part.get("text"):
                texts.append(str(part["text"]))
    return "\n".join(texts)
