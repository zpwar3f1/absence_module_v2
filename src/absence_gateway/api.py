"""FastAPI gateway — HTTP entry points over the workflow.

The HTTP layer is intentionally thin. All business logic lives in
`engine/`; routes just deserialize requests, call the workflow, and
serialize results.
"""
from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from .connectors.csv_datastore import CSVDataStore
from .connectors.draft_notifier import DraftOnlyNotifier
from .engine.workflow import AbsenceWorkflow
from .models import Absence, MatchProposal, Teacher


# --- Config ----------------------------------------------------------------
DATA_DIR = Path(os.environ.get(
    "ABSENCE_DATA_DIR",
    Path(__file__).resolve().parents[2] / "data",
))
SEED_DIR = DATA_DIR / "seed"
RUNTIME_DIR = DATA_DIR / "runtime"


# --- App + DI --------------------------------------------------------------
app = FastAPI(
    title="Absence Module v2 Gateway",
    description=(
        "Connector-first teacher-absence engine. Same gateway runs against "
        "mock CSV data, real Google Sheets, or any future DataStore impl "
        "without changes to this layer."
    ),
    version="0.1.0",
)


def _workflow() -> AbsenceWorkflow:
    store = CSVDataStore(seed_dir=SEED_DIR, runtime_dir=RUNTIME_DIR)
    notifier = DraftOnlyNotifier(drafts_dir=RUNTIME_DIR / "drafts")
    return AbsenceWorkflow(store=store, notifier=notifier)


# --- Schemas ---------------------------------------------------------------
class ReportAbsenceRequest(BaseModel):
    session_id: str
    original_teacher_id: str
    reason: Optional[str] = None


class AssignRequest(BaseModel):
    proposal: MatchProposal


class NotifyResponse(BaseModel):
    absence_id: str
    notification_ids: list[str]


# --- Routes ----------------------------------------------------------------
@app.get("/health")
def health() -> dict:
    return {"status": "ok", "service": "absence-gateway", "version": app.version}


@app.get("/teachers", response_model=list[Teacher])
def list_teachers() -> list[Teacher]:
    return _workflow().store.list_teachers()


@app.get("/teachers/eligible")
def teachers_eligible(session_id: str) -> dict:
    """List teachers eligible for a given session (used by chat surfaces)."""
    wf = _workflow()
    session = wf.store.get_session(session_id)
    if session is None:
        raise HTTPException(404, "session not found")
    cls = wf.store.get_class(session.class_id)
    if cls is None:
        raise HTTPException(404, "class not found")
    # Naive: anyone qualified for the subject.
    eligible = [
        t for t in wf.store.list_teachers()
        if cls.subject in t.qualified_subjects
        and t.id != session.teacher_id
    ]
    return {"session_id": session_id, "subject": cls.subject.value,
             "eligible_teachers": eligible}


@app.post("/absences", response_model=Absence)
def report_absence(req: ReportAbsenceRequest) -> Absence:
    wf = _workflow()
    try:
        return wf.report_absence(
            session_id=req.session_id,
            original_teacher_id=req.original_teacher_id,
            reason=req.reason,
        )
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/absences/{absence_id}")
def get_absence(absence_id: str) -> dict:
    wf = _workflow()
    absence = wf.store.get_absence(absence_id)
    if absence is None:
        raise HTTPException(404, "absence not found")
    attempts = wf.store.list_attempts_for_absence(absence_id)
    return {"absence": absence, "attempts": attempts}


@app.post("/absences/{absence_id}/match", response_model=MatchProposal)
def match_absence(absence_id: str) -> MatchProposal:
    wf = _workflow()
    try:
        return wf.match(absence_id)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/absences/{absence_id}/assign", response_model=Absence)
def assign_absence(absence_id: str, req: AssignRequest) -> Absence:
    wf = _workflow()
    try:
        return wf.assign(absence_id, req.proposal)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/absences/{absence_id}/notify", response_model=NotifyResponse)
def notify_absence(absence_id: str) -> NotifyResponse:
    wf = _workflow()
    try:
        ids = wf.notify_students(absence_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return NotifyResponse(absence_id=absence_id, notification_ids=ids)
