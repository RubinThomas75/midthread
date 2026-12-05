"""Port contract: stage a stem through the app, then settle, fork, and print.

midthread does not ship an app. A port is project code. ReplayPort is a
helper for an app whose write path accepts one event at a time, with the
model stubbed. StatelessPort only concatenates events and is low fidelity.
"""

from __future__ import annotations

import copy
import uuid
from dataclasses import dataclass, field
from typing import Any, Mapping, Protocol, Sequence

from midthread.models import Event, event_from_dict


@dataclass
class Session:
    cut_id: str
    tenant: str
    clock: str = ""
    data: dict[str, Any] = field(default_factory=dict)


class Port(Protocol):
    modes: set[str]

    async def open(self, cut_id: str) -> Session: ...

    async def stage(
        self,
        session: Session,
        stem: Sequence[Event | Mapping[str, Any]],
        given_state: Mapping[str, Any],
        mode: str,
    ) -> None: ...

    async def settle(self, session: Session) -> None: ...

    async def fork(self, session: Session) -> Session: ...

    async def send(
        self,
        session: Session,
        cue: Event | Mapping[str, Any],
        clock: str,
    ) -> Mapping[str, Any]: ...

    async def context_print(self, session: Session) -> Mapping[str, Any]: ...

    async def close(self, session: Session) -> None: ...


class EventWriter(Protocol):
    """App write path used by ReplayPort. `write` is the real path."""

    def open_tenant(self, tenant: str) -> Any: ...

    def inject(self, store: Any, given_state: Mapping[str, Any]) -> None: ...

    def write(self, store: Any, event: Event, *, clock: str) -> None: ...

    def write_direct(self, store: Any, event: Event, *, clock: str) -> None: ...

    def settle(self, store: Any) -> None: ...

    def context_print(self, store: Any) -> dict[str, Any]: ...

    def send(self, store: Any, cue: Event, clock: str) -> Mapping[str, Any]: ...


class ReplayPort:
    """Stage each stem event through `writer.write`. Direct mode skips side effects.

    Snapshot mode restores `session.data["snapshot"]`, a store previously
    returned by `writer.context_print`'s sibling store. The host saves a
    snapshot with `remember_snapshot` after a replay.
    """

    modes = {"replay", "snapshot", "direct"}

    def __init__(self, writer: EventWriter) -> None:
        self.writer = writer

    async def open(self, cut_id: str) -> Session:
        tenant = "t-" + uuid.uuid4().hex[:12]
        session = Session(cut_id=cut_id, tenant=tenant)
        session.data["store"] = self.writer.open_tenant(tenant)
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
        session.data["mode"] = mode
        if mode == "snapshot":
            snapshot = session.data.get("snapshot")
            if snapshot is None:
                raise RuntimeError("snapshot mode needs session.data['snapshot']")
            session.data["store"] = copy.deepcopy(snapshot)
            restored = session.data["store"]
            if hasattr(restored, "tenant"):
                restored.tenant = session.tenant
            return
        store = session.data["store"]
        self.writer.inject(store, given_state)
        for event in stem:
            staged = as_event(event)
            if mode == "direct":
                self.writer.write_direct(store, staged, clock=session.clock)
            else:
                self.writer.write(store, staged, clock=session.clock)

    async def settle(self, session: Session) -> None:
        if session.data.get("mode") == "direct":
            return
        self.writer.settle(session.data["store"])

    async def fork(self, session: Session) -> Session:
        child = Session(
            cut_id=session.cut_id,
            tenant=session.tenant + "-fork-" + uuid.uuid4().hex[:8],
            clock=session.clock,
        )
        child.data["store"] = copy.deepcopy(session.data["store"])
        child.data["mode"] = session.data.get("mode")
        store = child.data["store"]
        if hasattr(store, "tenant"):
            store.tenant = child.tenant
        return child

    async def send(
        self,
        session: Session,
        cue: Event | Mapping[str, Any],
        clock: str,
    ) -> Mapping[str, Any]:
        session.clock = clock
        return self.writer.send(session.data["store"], as_event(cue), clock)

    async def context_print(self, session: Session) -> Mapping[str, Any]:
        return self.writer.context_print(session.data["store"])

    async def close(self, session: Session) -> None:
        return None

    def remember_snapshot(self, session: Session) -> None:
        session.data["snapshot"] = copy.deepcopy(session.data["store"])


class StatelessPort:
    """Concatenate events. No derived state. Every result is staging direct."""

    modes = {"direct"}

    async def open(self, cut_id: str) -> Session:
        session = Session(cut_id=cut_id, tenant="stateless-" + uuid.uuid4().hex[:8])
        session.data["events"] = []
        session.data["given_state"] = {}
        return session

    async def stage(
        self,
        session: Session,
        stem: Sequence[Event | Mapping[str, Any]],
        given_state: Mapping[str, Any],
        mode: str,
    ) -> None:
        if mode != "direct":
            raise ValueError("StatelessPort only stages in direct mode")
        session.data["mode"] = "direct"
        session.data["given_state"] = dict(given_state)
        session.data["events"] = [as_event(event).public() for event in stem]

    async def settle(self, session: Session) -> None:
        return None

    async def fork(self, session: Session) -> Session:
        return Session(
            cut_id=session.cut_id,
            tenant=session.tenant + "-fork",
            clock=session.clock,
            data=copy.deepcopy(session.data),
        )

    async def send(
        self,
        session: Session,
        cue: Event | Mapping[str, Any],
        clock: str,
    ) -> Mapping[str, Any]:
        session.clock = clock
        session.data["events"].append(as_event(cue).public())
        return {"speaker": "app", "parts": [{"text": ""}]}

    async def context_print(self, session: Session) -> Mapping[str, Any]:
        return {
            "messages": list(session.data["events"]),
            "state": dict(session.data["given_state"]),
            "system_frame": {"date": (session.clock or "")[:10]},
            "staging": "direct",
        }

    async def close(self, session: Session) -> None:
        return None


async def collect_draws(
    port: Port,
    cut: Mapping[str, Any],
    k: int,
    mode: str = "replay",
) -> list[Mapping[str, Any]]:
    """Sample k replies from one staged stem. Forks; does not stage again."""
    if k < 1:
        raise ValueError("k must be at least 1")
    session = await port.open(str(cut["id"]))
    session.clock = str(cut["clock"])
    try:
        await port.stage(session, cut["stem"], cut["given_state"], mode)
        await port.settle(session)
        beats: list[Mapping[str, Any]] = []
        for _ in range(k):
            child = await port.fork(session)
            try:
                beats.append(await port.send(child, cut["cue"], session.clock))
            finally:
                await port.close(child)
        return beats
    finally:
        await port.close(session)


def as_event(value: Event | Mapping[str, Any]) -> Event:
    if isinstance(value, Event):
        return value
    return event_from_dict(value)
