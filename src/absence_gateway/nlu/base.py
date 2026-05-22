"""IntentParser protocol — what a chat surface hands off to."""
from __future__ import annotations

from typing import Protocol, runtime_checkable

from .intent import Intent


@runtime_checkable
class IntentParser(Protocol):
    def parse(self, text: str, *, today: "date" = None) -> Intent:  # type: ignore[name-defined]
        ...
