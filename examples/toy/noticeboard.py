"""A tiny stateful app used by the quickstart.

The clerk stores pins through a write path. User text queues a memory note
that appears only after settle. A lookup tool result carries an evidence id.
Replay staging calls the same write path with the model stubbed: assistant
events are stored as given, not generated. Direct writes skip those side
effects and are low fidelity.

`record_production` below is a self-contained demo so this example has a
print to diff. It is not a recording hook, and a host should not copy it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from midthread.models import Event, Part
from midthread.parity import staged_events
from midthread.port import ReplayPort


@dataclass
class Store:
    tenant: str
    clock: str = ""
    given_state: dict[str, Any] = field(default_factory=dict)
    messages: list[dict[str, Any]] = field(default_factory=list)
    memory_queue: list[str] = field(default_factory=list)
    memory: list[str] = field(default_factory=list)
    evidence_ids: list[str] = field(default_factory=list)


class Noticeboard:
    def __init__(self, replies: list[str] | None = None) -> None:
        self.replies = list(replies or ["I can pin the electric bill for Monday."])
        self.sent = 0
        self.writes = 0

    def open_tenant(self, tenant: str) -> Store:
        return Store(tenant=tenant)

    def inject(self, store: Store, given_state: Mapping[str, Any]) -> None:
        store.given_state = dict(given_state)

    def write(self, store: Store, event: Event, *, clock: str) -> None:
        self.writes += 1
        store.clock = clock
        store.messages.append(_message(event))
        if event.kind == "user" and event.text():
            store.memory_queue.append(" ".join(event.text().split()))
        if event.kind == "tool_result":
            for part in event.parts:
                body = part.body if isinstance(part.body, dict) else {}
                evidence_id = body.get("evidence_id")
                if evidence_id:
                    store.evidence_ids.append(str(evidence_id))

    def write_direct(self, store: Store, event: Event, *, clock: str) -> None:
        store.clock = clock
        store.messages.append(_message(event))

    def settle(self, store: Store) -> None:
        while store.memory_queue:
            store.memory.append(store.memory_queue.pop(0))

    def context_print(self, store: Store) -> dict[str, Any]:
        messages = []
        for message in store.messages:
            public = {
                "role": message["role"],
                "speaker": message["speaker"],
                "text": message["text"],
            }
            if message.get("evidence_id"):
                public["evidence_id"] = message["evidence_id"]
            if message.get("call_id"):
                public["call_id"] = message["call_id"]
            messages.append(public)
        return {
            "messages": messages,
            "speakers": [message["speaker"] for message in messages],
            "evidence_ids": list(store.evidence_ids),
            "memory": list(store.memory),
            "state": dict(store.given_state),
            "system_frame": {"date": (store.clock or "")[:10]},
            "tenant": store.tenant,
        }

    def send(self, store: Store, cue: Event, clock: str) -> Mapping[str, Any]:
        self.write(store, cue, clock=clock)
        text = self.replies[self.sent % len(self.replies)]
        self.sent += 1
        reply = Event(
            id=f"live-{self.sent}",
            kind="assistant",
            speaker="clerk",
            parts=(Part(text=text),),
        )
        self.write(store, reply, clock=clock)
        return {"speaker": "clerk", "parts": [{"text": text}]}


def build_port() -> ReplayPort:
    return ReplayPort(Noticeboard())


def record_production(
    events: list[Event],
    given_state: Mapping[str, Any],
    clock: str,
    cut_at: str,
) -> dict[str, Any]:
    """Build the quickstart's expected context print. Demo only.

    The function drives this toy app's write path so `examples/toy/quickstart.py`
    has a fixture. That is a closed demo: the same `Noticeboard` class the
    example's port wraps. A host recording comes from traces the host has
    already anonymized, or from a real run of the app's normal path.

    Do not satisfy `midthread parity` by calling the port under test, and do
    not copy this function into a host repo to stand in for that log.
    """
    # Demo only. This is the toy app, not an independent production log.
    app = Noticeboard()
    store = app.open_tenant("production-log")
    app.inject(store, given_state)
    for event in staged_events(events, cut_at):
        app.write(store, event, clock=clock)
    app.settle(store)
    return app.context_print(store)


def _message(event: Event) -> dict[str, Any]:
    evidence_id = None
    call_id = None
    for part in event.parts:
        if part.call_id:
            call_id = part.call_id
        body = part.body if isinstance(part.body, dict) else {}
        if body.get("evidence_id"):
            evidence_id = str(body["evidence_id"])
    return {
        "role": event.kind,
        "speaker": event.speaker,
        "text": event.text(),
        "event_id": event.id,
        "evidence_id": evidence_id,
        "call_id": call_id,
    }
