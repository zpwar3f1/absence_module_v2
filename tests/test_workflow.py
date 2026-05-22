"""Smoke tests for AbsenceWorkflow end-to-end."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from absence_gateway.connectors.csv_datastore import CSVDataStore
from absence_gateway.connectors.console_notifier import ConsoleNotifier
from absence_gateway.engine.workflow import AbsenceWorkflow
from absence_gateway.models import AbsenceStatus


SEED = ROOT / "data" / "seed"


@pytest.fixture
def wf(tmp_path):
    rt = tmp_path / "runtime"
    rt.mkdir()
    store = CSVDataStore(seed_dir=SEED, runtime_dir=rt)
    return AbsenceWorkflow(store=store, notifier=ConsoleNotifier())


def test_full_lifecycle(wf, capsys):
    sessions = sorted(wf.store.list_sessions(), key=lambda s: s.starts_at)
    session = next(s for s in sessions if s.teacher_id == "t1")

    # Report
    absence = wf.report_absence(
        session_id=session.id,
        original_teacher_id="t1",
        reason="test",
    )
    assert absence.status == AbsenceStatus.REPORTED

    # Match
    proposal = wf.match(absence.id)
    assert proposal.strategy is not None

    # Assign
    assigned = wf.assign(absence.id, proposal)
    assert assigned.status in (
        AbsenceStatus.ASSIGNED,
        AbsenceStatus.RESCHEDULED,
        AbsenceStatus.CANCELLED,
    )

    # Notify
    notif_ids = wf.notify_students(absence.id)
    assert isinstance(notif_ids, list)


def test_report_rejects_wrong_teacher(wf):
    sessions = sorted(wf.store.list_sessions(), key=lambda s: s.starts_at)
    session = next(s for s in sessions if s.teacher_id == "t1")
    with pytest.raises(ValueError):
        wf.report_absence(session_id=session.id, original_teacher_id="t2")
