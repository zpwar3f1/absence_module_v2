"""In-memory `ChatSurface`. Lets tests/demos drive the engine without Telegram."""
from __future__ import annotations

from collections import deque
from typing import Optional

from .base import ChatSurface


class InMemoryChatSurface(ChatSurface):
    def __init__(self):
        self._inbound: deque[dict] = deque()
        self._outbound: list[dict] = []

    # Test helpers
    def inject(self, conversation_id: str, text: str,
                meta: Optional[dict] = None) -> None:
        self._inbound.append({
            "conversation_id": conversation_id,
            "text": text,
            "meta": meta or {},
        })

    def sent(self) -> list[dict]:
        return list(self._outbound)

    # ChatSurface interface
    def receive(self) -> list[dict]:
        items = list(self._inbound)
        self._inbound.clear()
        return items

    def reply(self, *, conversation_id: str, text: str) -> None:
        self._outbound.append({"conversation_id": conversation_id, "text": text})
