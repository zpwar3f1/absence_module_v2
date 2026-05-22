"""Structured intent shape that NLU parsers emit."""
from __future__ import annotations

from datetime import date
from enum import Enum
from typing import Optional

from pydantic import BaseModel


class IntentKind(str, Enum):
    REPORT_ABSENCE = "report_absence"
    CONFIRM = "confirm"
    REJECT = "reject"
    MODIFY_SUB = "modify_sub"          # "use someone else"
    CANCEL = "cancel"                   # "never mind"
    SMALLTALK = "smalltalk"
    UNKNOWN = "unknown"


class Intent(BaseModel):
    kind: IntentKind
    teacher_name: Optional[str] = None   # raw substring, e.g. "Sarah"
    absent_date: Optional[date] = None
    reason: Optional[str] = None
    raw_text: str
    confidence: float = 0.0
