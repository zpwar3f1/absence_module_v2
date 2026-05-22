"""End-to-end orchestrator tests against in-memory connectors."""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from absence_gateway.connectors.csv_datastore import CSVDataStore  # noqa: E402
from absence_gateway.connectors.gmail_notifier import GmailNotifier  # noqa: E402
from absence_gateway.connectors.slack_notifier import SlackNotifier  # noqa: E402
from absence_gateway.connectors.telegram_chat import TelegramChatSurface  # noqa: E402
from absence_gateway.engine.workflow import AbsenceWorkflow  # noqa: E402
from absence_gateway.nlu.mock_parser import MockIntentParser  # noqa: E402
from absence_gateway.orchestrator import (  # noqa: E402
    ConversationState,
    ConversationStore,
    Orchestrator,
)


SEED = ROOT / "data" / "seed"
TODAY = date(2026, 5, 22)


def _make_orchestrator(tmp_path):
    rt = tmp_path / "runtime"
    rt.mkdir()
    store = CSVDataStore(seed_dir=SEED, runtime_dir=rt)
    gmail = GmailNotifier(mode="draft", dry_run=True, log_dir=rt / "gmail")
    slack = SlackNotifier(dry_run=True, log_dir=rt / "slack")
    chat = TelegramChatSurface(bot_token="TEST", dry_run=True,
                                 log_dir=rt / "tg")
    wf = AbsenceWorkflow(store=store, notifier=gmail, instructor_notifier=slack)
    convo_store = ConversationStore(rt / "conversations.json")
    return Orchestrator(chat=chat, parser=MockIntentParser(),
                         workflow=wf, state_store=convo_store, today=TODAY)


def test_happy_path_report_then_confirm(tmp_path):
    orch = _make_orchestrator(tmp_path)
    chat = orch.chat

    chat.inject(conversation_id="c1", text="Sarah needs a day off on June 2")
    orch.step()
    assert orch.state.get("c1").state == ConversationState.PROPOSING

    chat.inject(conversation_id="c1", text="yes")
    orch.step()
    # After execution we reset to IDLE.
    assert orch.state.get("c1").state == ConversationState.IDLE

    # An absence should now exist for c11-w2 (Sarah's Tuesday session).
    assert any(a.session_id == "c11-w2"
                for a in orch.workflow.store.list_absences())


def test_rejection_cancels_pending_proposal(tmp_path):
    orch = _make_orchestrator(tmp_path)
    chat = orch.chat

    chat.inject(conversation_id="c1", text="Sarah needs a day off on June 2")
    orch.step()
    assert orch.state.get("c1").state == ConversationState.PROPOSING

    chat.inject(conversation_id="c1", text="no")
    orch.step()
    record = orch.state.get("c1")
    assert record.state == ConversationState.IDLE
    assert record.pending is None
    # No absence created
    assert orch.workflow.store.list_absences() == []


def test_unknown_teacher_does_not_create_absence(tmp_path):
    orch = _make_orchestrator(tmp_path)
    orch.chat.inject(conversation_id="c1", text="Zarphlex needs a day off on June 2")
    orch.step()
    assert orch.state.get("c1").state == ConversationState.IDLE
    assert orch.workflow.store.list_absences() == []


def test_no_sessions_that_day_does_nothing(tmp_path):
    orch = _make_orchestrator(tmp_path)
    # Sarah has no sessions on Monday June 1 — only Tue/Thu in this seed.
    orch.chat.inject(conversation_id="c1", text="Sarah needs a day off on June 1")
    orch.step()
    assert orch.state.get("c1").state == ConversationState.IDLE
    assert orch.workflow.store.list_absences() == []
