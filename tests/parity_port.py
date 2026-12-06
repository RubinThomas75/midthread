"""Ports for the parity command's exit-code tests.

`ListingPort` echoes staged events, so the negative fixtures change the print.
`ConstantPort` returns one print, so those fixtures do not.
"""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from midthread.models import Event
from midthread.port import Session, as_event


class ListingPort:
    modes = {"replay"}

    async def open(self, cut_id: str) -> Session:
        return Session(cut_id=cut_id, tenant="listing")

    async def stage(
        self,
        session: Session,
        stem: Sequence[Event | Mapping[str, Any]],
        given_state: Mapping[str, Any],
        mode: str,
    ) -> None:
        session.data["messages"] = [as_event(event).public() for event in stem]

    async def settle(self, session: Session) -> None:
        return None

    async def fork(self, session: Session) -> Session:
        return Session(
            cut_id=session.cut_id,
            tenant=session.tenant,
            clock=session.clock,
            data={"messages": list(session.data.get("messages") or [])},
        )

    async def send(
        self,
        session: Session,
        cue: Event | Mapping[str, Any],
        clock: str,
    ) -> Mapping[str, Any]:
        return {"speaker": "app", "parts": [{"text": ""}]}

    async def context_print(self, session: Session) -> Mapping[str, Any]:
        return {"messages": list(session.data.get("messages") or [])}

    async def close(self, session: Session) -> None:
        return None


class ConstantPort:
    modes = {"replay"}

    def __init__(self, print_: Mapping[str, Any]) -> None:
        self.print_ = dict(print_)

    async def open(self, cut_id: str) -> Session:
        return Session(cut_id=cut_id, tenant="constant")

    async def stage(
        self,
        session: Session,
        stem: Sequence[Event | Mapping[str, Any]],
        given_state: Mapping[str, Any],
        mode: str,
    ) -> None:
        return None

    async def settle(self, session: Session) -> None:
        return None

    async def fork(self, session: Session) -> Session:
        return Session(cut_id=session.cut_id, tenant=session.tenant, clock=session.clock)

    async def send(
        self,
        session: Session,
        cue: Event | Mapping[str, Any],
        clock: str,
    ) -> Mapping[str, Any]:
        return {}

    async def context_print(self, session: Session) -> Mapping[str, Any]:
        return dict(self.print_)

    async def close(self, session: Session) -> None:
        return None


_CONSTANT = {
    "messages": [
        {"id": "fixed", "kind": "user", "speaker": "user", "parts": [{"text": "hi"}]},
    ]
}


def build_port() -> ListingPort:
    return ListingPort()


def build_constant_port() -> ConstantPort:
    return ConstantPort(_CONSTANT)
