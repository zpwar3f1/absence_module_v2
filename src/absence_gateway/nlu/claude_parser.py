"""Claude-backed intent parser.

Same interface as `MockIntentParser`. Uses the Anthropic SDK to extract
a structured intent from a free-form chat message. The portfolio demo
runs with the mock parser; flip the orchestrator's parser to this one
and supply an API key to go live.
"""
from __future__ import annotations

import json
from datetime import date
from typing import Optional

from .intent import Intent, IntentKind


SYSTEM_PROMPT = """You parse messages from a school operations team into
structured intents. Output ONLY valid JSON, no prose, matching this schema:

{
  "kind": "report_absence" | "confirm" | "reject" | "modify_sub" | "cancel" | "smalltalk" | "unknown",
  "teacher_name": string | null,
  "absent_date": "YYYY-MM-DD" | null,
  "reason": string | null,
  "confidence": number between 0 and 1
}

Rules:
- "report_absence" when the user is telling you a teacher won't be available.
- "confirm" when the user agrees to a proposal ("yes", "go ahead", "do it").
- "reject" when the user declines ("no", "stop", "wait").
- "modify_sub" when the user wants a different substitute ("someone else").
- "cancel" when the user wants to abandon the whole flow.
- Resolve relative dates ("today", "tomorrow", "next Monday") against today's date below.
- `teacher_name` is the raw human name as written (e.g. "Sarah" not "Sarah Chen").
"""


class ClaudeIntentParser:  # pragma: no cover — requires anthropic SDK + API key
    """Production intent parser using Claude.

    Drop-in replacement for `MockIntentParser`. Lazy-imports `anthropic`
    so the rest of the codebase remains import-clean without the SDK.
    """

    def __init__(self, *, api_key: Optional[str] = None,
                  model: str = "claude-sonnet-4-6"):
        self.api_key = api_key
        self.model = model
        self._client = None

    def _client_or_raise(self):
        if self._client is not None:
            return self._client
        try:
            import anthropic  # type: ignore
        except ImportError as e:
            raise RuntimeError(
                "Install anthropic to use ClaudeIntentParser: pip install anthropic"
            ) from e
        self._client = anthropic.Anthropic(api_key=self.api_key)
        return self._client

    def parse(self, text: str, *, today: Optional[date] = None) -> Intent:
        client = self._client_or_raise()
        today = today or date.today()
        user_msg = f"Today is {today.isoformat()}.\n\nMessage: {text}"

        resp = client.messages.create(
            model=self.model,
            max_tokens=400,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_msg}],
        )
        content = resp.content[0].text  # type: ignore[index]
        raw = json.loads(content)

        absent = raw.get("absent_date")
        absent_date = date.fromisoformat(absent) if absent else None

        return Intent(
            kind=IntentKind(raw["kind"]),
            teacher_name=raw.get("teacher_name"),
            absent_date=absent_date,
            reason=raw.get("reason"),
            raw_text=text,
            confidence=float(raw.get("confidence", 0.0)),
        )
