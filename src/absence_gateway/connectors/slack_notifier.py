"""Slack `Notifier` for instructor-facing messages.

Different audience from the Gmail notifier:
  Gmail   -> students / parents (transactional emails)
  Slack   -> teachers / ops (DMs about assignments, shift swaps)

Set `dry_run=False` and pass a real bot token to hit the live API.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

import httpx

from .base import Notifier


class SlackNotifier(Notifier):
    API_URL = "https://slack.com/api/chat.postMessage"

    def __init__(self, *, bot_token: Optional[str] = None,
                  dry_run: bool = True,
                  log_dir: Optional[Path] = None,
                  default_channel: Optional[str] = None):
        self.bot_token = bot_token
        self.dry_run = dry_run
        self.log_dir = Path(log_dir) if log_dir else None
        if self.log_dir:
            self.log_dir.mkdir(parents=True, exist_ok=True)
        # Used if `to_email` field is empty and tags say it's a Slack target.
        self.default_channel = default_channel

    def notify(self, *, to_email: str, subject: str, body: str,
                tags: Optional[dict[str, str]] = None) -> str:
        """For Slack, `to_email` is repurposed as the recipient handle (e.g. @daniel.kim).

        We keep the same Notifier signature so the engine doesn't need to
        know the difference.
        """
        recipient = to_email
        message_id = f"slack_{uuid.uuid4().hex[:8]}"
        payload = {
            "channel": recipient,
            "text": f"*{subject}*\n{body}",
            "metadata": {"event_type": "absence_assignment",
                          "event_payload": tags or {}},
        }

        if self.dry_run:
            self._log(message_id, payload)
            print(f"[SLACK dry-run]    -> DM to {recipient}")
            print(f"                      subject: {subject}")
            for line in body.splitlines()[:6]:
                print(f"                      {line}")
            return message_id

        if not self.bot_token:
            raise RuntimeError("SlackNotifier requires bot_token when dry_run=False")
        headers = {"Authorization": f"Bearer {self.bot_token}",
                    "Content-Type": "application/json"}
        resp = httpx.post(self.API_URL, headers=headers,
                           json=payload, timeout=10.0)
        resp.raise_for_status()
        data = resp.json()
        if not data.get("ok"):
            raise RuntimeError(f"Slack send failed: {data.get('error')}")
        return data.get("ts", message_id)

    def _log(self, message_id: str, payload: dict) -> None:
        if not self.log_dir:
            return
        record = {
            "message_id": message_id,
            "sent_at": datetime.now().isoformat() + "Z",
            "payload": payload,
        }
        path = self.log_dir / f"{message_id}.json"
        path.write_text(json.dumps(record, indent=2), encoding="utf-8")
