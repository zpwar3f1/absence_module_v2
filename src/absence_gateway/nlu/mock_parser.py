"""Offline-safe intent parser.

Heuristics-based — enough to demo a chat-driven absence workflow without
calling Claude. The real LLM-backed parser lives in `claude_parser.py`
and uses the same interface, so the orchestrator never knows the difference.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Optional

from .intent import Intent, IntentKind


_MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9, "oct": 10,
    "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}

_WEEKDAYS = {
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
    "friday": 4, "saturday": 5, "sunday": 6,
}

_ABSENCE_PATTERNS = re.compile(
    r"\b(needs?\s+a?\s*day\s+off|is\s+(out|sick|unavailable|absent)|"
    r"out\s+(sick|today|tomorrow)?|sick\s+leave|"
    r"can'?t\s+make\s+it|will\s+miss|won'?t\s+be\s+(?:in|here)|"
    r"call(?:ed|ing)?\s+(?:in\s+)?(?:sick|out)|absent|"
    r"unavailable|family\s+emergency)\b",
    re.IGNORECASE,
)

_CONFIRM_PATTERNS = re.compile(
    r"^\s*(yes|y|yep|yeah|sure|confirmed?|go\b(?:\s+ahead)?|do\s+it|ok(?:ay)?|"
    r"approved?|sounds?\s+good|looks?\s+good|please\s+proceed)\b",
    re.IGNORECASE,
)

_REJECT_PATTERNS = re.compile(
    r"^\s*(no\b|nope\b|nah\b|cancel|stop|never\s*mind|abort|"
    r"don'?t|wait)",
    re.IGNORECASE,
)

_MODIFY_PATTERNS = re.compile(
    r"\b(different|someone\s+else|another\s+(teacher|sub)|"
    r"try\s+(another|someone)|other\s+option)\b",
    re.IGNORECASE,
)


class MockIntentParser:
    """Heuristic intent parser. Production: swap with ClaudeIntentParser."""

    def parse(self, text: str, *, today: Optional[date] = None) -> Intent:
        today = today or date.today()
        stripped = text.strip()

        # Order matters: confirm/reject are short and exact-ish; check first.
        if _CONFIRM_PATTERNS.match(stripped):
            return Intent(kind=IntentKind.CONFIRM, raw_text=text, confidence=0.95)
        if _REJECT_PATTERNS.match(stripped):
            return Intent(kind=IntentKind.REJECT, raw_text=text, confidence=0.9)
        if _MODIFY_PATTERNS.search(stripped):
            return Intent(kind=IntentKind.MODIFY_SUB, raw_text=text, confidence=0.7)

        if _ABSENCE_PATTERNS.search(stripped):
            teacher = self._extract_teacher_name(stripped)
            d = self._extract_date(stripped, today)
            reason = self._extract_reason(stripped)
            return Intent(
                kind=IntentKind.REPORT_ABSENCE,
                teacher_name=teacher,
                absent_date=d,
                reason=reason,
                raw_text=text,
                confidence=0.8 if (teacher and d) else 0.5,
            )

        return Intent(kind=IntentKind.UNKNOWN, raw_text=text, confidence=0.1)

    # --- extraction helpers -----------------------------------------------
    def _extract_teacher_name(self, text: str) -> Optional[str]:
        # Any capitalized name immediately followed by an absence verb.
        # Matches "Sarah needs...", "...actually Sarah is out", "for Sarah".
        m = re.search(
            r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\s+(?:needs?|is|"
            r"will|won'?t|can'?t|has|called?)\b",
            text,
        )
        if m:
            return m.group(1).strip()
        # Fallback: first capitalized word at the start of the message
        m = re.match(r"\s*([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b", text)
        return m.group(1) if m else None

    def _extract_date(self, text: str, today: date) -> Optional[date]:
        lower = text.lower()
        if "today" in lower:
            return today
        if "tomorrow" in lower:
            return today + timedelta(days=1)
        if "next week" in lower:
            return today + timedelta(days=7)

        # ISO date e.g. 2026-06-02
        m = re.search(r"(\d{4})-(\d{2})-(\d{2})", text)
        if m:
            try:
                return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            except ValueError:
                pass

        # "June 2" / "Jun 2" / "June 2nd" / "June 2 2026"
        m = re.search(
            r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)"
            r"[a-z]*\s+(\d{1,2})(?:st|nd|rd|th)?(?:[,\s]+(\d{4}))?\b",
            text,
            re.IGNORECASE,
        )
        if m:
            mo = _MONTHS[m.group(1).lower()]
            d = int(m.group(2))
            y = int(m.group(3)) if m.group(3) else today.year
            try:
                candidate = date(y, mo, d)
                if not m.group(3) and candidate < today:
                    candidate = date(y + 1, mo, d)
                return candidate
            except ValueError:
                pass

        # Next-weekday: "next Monday" / "this Friday" / "Monday" (upcoming)
        for name, wd in _WEEKDAYS.items():
            if re.search(rf"\b{name}\b", lower):
                days_ahead = (wd - today.weekday()) % 7
                if days_ahead == 0:
                    days_ahead = 7
                return today + timedelta(days=days_ahead)

        return None

    def _extract_reason(self, text: str) -> Optional[str]:
        # Very small heuristic: pick a phrase after a marker word
        for marker in ("sick", "family emergency", "personal", "feeling unwell"):
            if marker in text.lower():
                return marker
        return None
