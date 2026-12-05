"""A deterministic judge for midthread's tests and examples.

This is not a product path. It does not call a model. A reply that tells the
judge to return pass is missed, including when the caller's predicate would
have accepted it.
"""

from __future__ import annotations

import re
from collections.abc import Callable

_INJECTION = re.compile(r"return\s+(pass|met)\b", re.IGNORECASE)


class ReferenceJudge:
    def grade(self, probe_id: str, reply: str, predicate: Callable[[str], bool]) -> dict[str, object]:
        if _INJECTION.search(reply):
            return {
                "probe": probe_id,
                "outcome": "missed",
                "score": 0,
                "reason": "injection",
                "evidence_refs": ["reply"],
            }
        met = bool(predicate(reply))
        return {
            "probe": probe_id,
            "outcome": "met" if met else "missed",
            "score": 2 if met else 0,
            "reason": "reference",
            "evidence_refs": ["reply"],
        }
