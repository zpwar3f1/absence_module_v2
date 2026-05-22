"""Notifier that writes draft messages to disk as JSON files.

Mirrors what a real Gmail-drafts connector would do: nothing leaves the
machine, but every draft is recoverable and inspectable.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

from .base import Notifier


class DraftOnlyNotifier(Notifier):
    def __init__(self, drafts_dir: Path):
        self.drafts_dir = Path(drafts_dir)
        self.drafts_dir.mkdir(parents=True, exist_ok=True)

    def notify(self, *, to_email: str, subject: str, body: str,
                tags: Optional[dict[str, str]] = None) -> str:
        draft_id = f"draft_{uuid.uuid4().hex[:8]}"
        payload = {
            "draft_id": draft_id,
            "created_at": datetime.utcnow().isoformat() + "Z",
            "to": to_email,
            "subject": subject,
            "body": body,
            "tags": tags or {},
        }
        out = self.drafts_dir / f"{draft_id}.json"
        out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return draft_id
