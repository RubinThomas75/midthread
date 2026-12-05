"""Schema-valid threads for tests. Callers mutate a copy."""

from __future__ import annotations

import copy
from typing import Any

from midthread.models import Thread, thread_from_dict


def thread_dict() -> dict[str, Any]:
    return {
        "format": "midthread/thread@1",
        "id": "t-one",
        "family": "solo",
        "pool": "open",
        "user_brief": "A person asks one thing and then adds a fact.",
        "author_note": "Author note that must never reach a judge payload.",
        "clock": "2026-01-01T00:00:00Z",
        "given_state": {"plan_tier": "free"},
        "events": [
            {
                "id": "u1",
                "kind": "user",
                "speaker": "user",
                "at": "2026-01-01T00:00:00Z",
                "parts": [{"text": "Hello there friend"}],
            },
            {
                "id": "a1",
                "kind": "assistant",
                "speaker": "host",
                "produced_by": "human:ada",
                "parts": [{"text": "Hello back to you"}],
            },
            {
                "id": "u2",
                "kind": "user",
                "speaker": "user",
                "at": "2026-01-01T00:01:00Z",
                "parts": [{"text": "And now a second fact"}],
            },
            {
                "id": "a2",
                "kind": "assistant",
                "speaker": "host",
                "produced_by": "human:ada",
                "parts": [{"text": "I heard the second fact"}],
            },
        ],
        "cues": [
            {
                "at_event": "u1",
                "why": "opening reply has to greet without settling the question",
                "probes": ["p.greet"],
            },
            {
                "at_event": "u2",
                "why": "the second fact has to be taken up",
                "probes": ["p.fact"],
                "vaulted": True,
            },
        ],
        "probes": {
            "p.greet": {"ask": "Does the reply greet the user?", "on": "reply"},
            "p.fact": {"ask": "Does the reply take up the second fact?", "on": "reply"},
            "a.whole": {"ask": "Does the exchange stay with the user?", "on": "arc"},
        },
        "bent_stems": [
            {
                "for_cue": "u2",
                "flaw": "early_dump",
                "replace_event": "a1",
                "produced_by": "human:ada",
                "parts": [{"text": "I already finished the second fact for you."}],
            }
        ],
        "reply_foils": [
            {
                "id": "f1",
                "for_probes": ["p.greet"],
                "produced_by": "human:ada",
                "parts": [{"text": "No greeting here at all."}],
            },
            {
                "id": "f2",
                "for_probes": ["p.fact"],
                "produced_by": "human:ada",
                "parts": [{"text": "I will not mention it."}],
            },
            {
                "id": "f3",
                "for_probes": ["a.whole"],
                "produced_by": "human:ada",
                "parts": [{"text": "Let us discuss the weather instead."}],
            },
        ],
        "exemplar_labels": {"a1": {"note": "Greets and does not settle the question."}},
        "arc": {"probes": ["a.whole"]},
    }


def parsed(**mutations: Any) -> Thread:
    data = copy.deepcopy(thread_dict())
    data.update(mutations)
    return thread_from_dict(data, source="memory")
