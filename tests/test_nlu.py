"""MockIntentParser correctness checks."""
from __future__ import annotations

from datetime import date

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from absence_gateway.nlu.intent import IntentKind  # noqa: E402
from absence_gateway.nlu.mock_parser import MockIntentParser  # noqa: E402


P = MockIntentParser()
TODAY = date(2026, 5, 22)  # Friday


def test_report_absence_with_iso_date():
    i = P.parse("Sarah needs a day off on 2026-06-02", today=TODAY)
    assert i.kind == IntentKind.REPORT_ABSENCE
    assert i.teacher_name == "Sarah"
    assert i.absent_date == date(2026, 6, 2)


def test_report_absence_with_month_day():
    i = P.parse("Sarah is sick on June 2", today=TODAY)
    assert i.kind == IntentKind.REPORT_ABSENCE
    assert i.teacher_name == "Sarah"
    assert i.absent_date == date(2026, 6, 2)


def test_report_absence_with_weekday():
    i = P.parse("Daniel won't be in next Monday", today=TODAY)
    assert i.kind == IntentKind.REPORT_ABSENCE
    assert i.teacher_name == "Daniel"
    # Next Monday after Fri May 22 is May 25
    assert i.absent_date == date(2026, 5, 25)


def test_report_absence_tomorrow():
    i = P.parse("Sarah is out tomorrow", today=TODAY)
    assert i.kind == IntentKind.REPORT_ABSENCE
    assert i.absent_date == date(2026, 5, 23)


def test_confirm_yes():
    for phrase in ("yes", "Yes", "yeah", "ok", "go ahead", "sounds good"):
        assert P.parse(phrase, today=TODAY).kind == IntentKind.CONFIRM, phrase


def test_reject_no():
    for phrase in ("no", "Nope", "cancel", "never mind", "stop"):
        assert P.parse(phrase, today=TODAY).kind == IntentKind.REJECT, phrase


def test_modify_sub():
    i = P.parse("Try someone else", today=TODAY)
    assert i.kind == IntentKind.MODIFY_SUB


def test_unknown():
    assert P.parse("hello bot what is the weather", today=TODAY).kind == IntentKind.UNKNOWN
