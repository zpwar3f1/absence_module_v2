"""Telegram bot `ChatSurface`.

Talks to the Telegram Bot API via long-polling (no webhook required).
Configure with the bot token from `@BotFather`.

Dry-run mode is on by default for portfolio demos — receive() returns
any injected messages, reply() logs the payload that *would* be sent
without making an HTTP request.
"""
from __future__ import annotations

import json
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Optional

import httpx

from .base import ChatSurface


class TelegramChatSurface(ChatSurface):
    """Long-poll Telegram chat surface.

    >>> chat = TelegramChatSurface(bot_token="123:ABC", dry_run=True)
    >>> chat.inject(conversation_id="987", text="Sarah needs a day off June 2")
    >>> chat.receive()  # returns injected message
    >>> chat.reply(conversation_id="987", text="Got it.")
    # In dry-run: logged to disk; in live: POST to Telegram API
    """

    API_BASE = "https://api.telegram.org"

    def __init__(self, bot_token: str, *, dry_run: bool = True,
                  log_dir: Optional[Path] = None):
        self.bot_token = bot_token
        self.dry_run = dry_run
        self._update_offset = 0
        # Buffer used in dry_run mode for injected inbound messages.
        self._injected: deque[dict] = deque()
        self.log_dir = Path(log_dir) if log_dir else None
        if self.log_dir:
            self.log_dir.mkdir(parents=True, exist_ok=True)

    # --- dry-run helpers ---------------------------------------------------
    def inject(self, *, conversation_id: str, text: str,
                meta: Optional[dict] = None) -> None:
        """Simulate an inbound Telegram message in dry-run / tests."""
        self._injected.append({
            "conversation_id": conversation_id,
            "text": text,
            "meta": meta or {},
            "received_at": datetime.now().isoformat() + "Z",
        })

    # --- ChatSurface interface ---------------------------------------------
    def receive(self) -> list[dict]:
        if self.dry_run:
            items = list(self._injected)
            self._injected.clear()
            return items

        url = f"{self.API_BASE}/bot{self.bot_token}/getUpdates"
        params = {"offset": self._update_offset, "timeout": 30}
        resp = httpx.get(url, params=params, timeout=35.0)
        resp.raise_for_status()
        out: list[dict] = []
        for update in resp.json().get("result", []):
            self._update_offset = max(self._update_offset, update["update_id"] + 1)
            msg = update.get("message") or update.get("edited_message")
            if not msg or "text" not in msg:
                continue
            out.append({
                "conversation_id": str(msg["chat"]["id"]),
                "text": msg["text"],
                "meta": {
                    "from": msg.get("from", {}).get("username"),
                    "message_id": msg["message_id"],
                },
                "received_at": datetime.utcfromtimestamp(msg["date"]).isoformat() + "Z",
            })
        return out

    def reply(self, *, conversation_id: str, text: str) -> None:
        if self.dry_run:
            self._log_reply(conversation_id, text)
            print(f"[TELEGRAM dry-run] -> chat {conversation_id}:")
            for line in text.splitlines() or [""]:
                print(f"    {line}")
            return

        url = f"{self.API_BASE}/bot{self.bot_token}/sendMessage"
        payload = {"chat_id": conversation_id, "text": text,
                    "parse_mode": "Markdown"}
        resp = httpx.post(url, json=payload, timeout=10.0)
        resp.raise_for_status()

    # --- internal ----------------------------------------------------------
    def _log_reply(self, conversation_id: str, text: str) -> None:
        if not self.log_dir:
            return
        stamp = datetime.now().strftime("%Y%m%dT%H%M%S%f")
        path = self.log_dir / f"telegram_reply_{stamp}.json"
        path.write_text(
            json.dumps({"chat_id": conversation_id, "text": text}, indent=2),
            encoding="utf-8",
        )
