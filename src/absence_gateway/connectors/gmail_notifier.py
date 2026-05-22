"""Gmail `Notifier` for student / parent emails.

In production, uses the Gmail API to create drafts (preferred) or send
directly. The portfolio default is `mode="draft"` — every email is
written to Gmail Drafts for ops review before send.

Dry-run writes the same shape to disk as JSON. Same exact code path
otherwise — flip `dry_run=False` and provide a credentials path to go live.
"""
from __future__ import annotations

import base64
import json
import uuid
from datetime import datetime
from pathlib import Path
from typing import Literal, Optional

from .base import Notifier

GmailMode = Literal["draft", "send"]


class GmailNotifier(Notifier):
    def __init__(self, *,
                  credentials_path: Optional[Path] = None,
                  from_address: str = "ops@example.com",
                  mode: GmailMode = "draft",
                  dry_run: bool = True,
                  log_dir: Optional[Path] = None):
        self.credentials_path = Path(credentials_path) if credentials_path else None
        self.from_address = from_address
        self.mode = mode
        self.dry_run = dry_run
        self.log_dir = Path(log_dir) if log_dir else None
        if self.log_dir:
            self.log_dir.mkdir(parents=True, exist_ok=True)
        self._service = None  # lazy

    def notify(self, *, to_email: str, subject: str, body: str,
                tags: Optional[dict[str, str]] = None) -> str:
        message_id = f"gmail_{uuid.uuid4().hex[:8]}"
        raw = self._build_raw_message(to_email, subject, body)

        if self.dry_run:
            self._log(message_id, to_email, subject, body, tags, raw)
            print(f"[GMAIL dry-run]    -> {self.mode} to {to_email}  ({subject})")
            return message_id

        service = self._gmail_service()
        body_payload = {"message": {"raw": raw}}
        if self.mode == "draft":
            resp = service.users().drafts().create(
                userId="me", body=body_payload).execute()
            return resp["id"]
        else:
            resp = service.users().messages().send(
                userId="me", body={"raw": raw}).execute()
            return resp["id"]

    def _build_raw_message(self, to: str, subject: str, body: str) -> str:
        msg = (
            f"From: {self.from_address}\r\n"
            f"To: {to}\r\n"
            f"Subject: {subject}\r\n"
            f"Content-Type: text/plain; charset=utf-8\r\n\r\n"
            f"{body}"
        )
        return base64.urlsafe_b64encode(msg.encode("utf-8")).decode("ascii")

    def _gmail_service(self):  # pragma: no cover — requires creds
        if self._service is not None:
            return self._service
        try:
            from google.oauth2.credentials import Credentials  # type: ignore
            from googleapiclient.discovery import build  # type: ignore
        except ImportError as e:
            raise RuntimeError(
                "google-api-python-client and google-auth required for live "
                "Gmail; install with `pip install google-api-python-client "
                "google-auth-oauthlib`"
            ) from e
        if not self.credentials_path or not self.credentials_path.exists():
            raise RuntimeError("GmailNotifier needs credentials_path when not in dry_run")
        creds = Credentials.from_authorized_user_file(str(self.credentials_path))
        self._service = build("gmail", "v1", credentials=creds)
        return self._service

    def _log(self, message_id, to_email, subject, body, tags, raw):
        if not self.log_dir:
            return
        record = {
            "message_id": message_id,
            "created_at": datetime.now().isoformat() + "Z",
            "mode": self.mode,
            "from": self.from_address,
            "to": to_email,
            "subject": subject,
            "body": body,
            "tags": tags or {},
            "raw_b64": raw,
        }
        path = self.log_dir / f"{message_id}.json"
        path.write_text(json.dumps(record, indent=2), encoding="utf-8")
