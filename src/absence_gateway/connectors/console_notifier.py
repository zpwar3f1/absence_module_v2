"""Notifier that prints to stdout. Useful for the demo and tests."""
from __future__ import annotations

import uuid
from typing import Optional

from .base import Notifier


class ConsoleNotifier(Notifier):
    def notify(self, *, to_email: str, subject: str, body: str,
                tags: Optional[dict[str, str]] = None) -> str:
        notif_id = f"notif_{uuid.uuid4().hex[:8]}"
        print(f"\n--- NOTIFICATION [{notif_id}] ---")
        print(f"To:      {to_email}")
        print(f"Subject: {subject}")
        if tags:
            print(f"Tags:    {tags}")
        print(f"Body:\n{body}")
        print("--- END NOTIFICATION ---\n")
        return notif_id
