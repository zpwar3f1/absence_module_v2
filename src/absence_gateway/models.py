"""Domain models for the teacher absence engine.

These are platform-agnostic. A `Teacher` is a Teacher whether the data
came from Google Sheets, Airtable, or a CSV file — the engine only
sees these Pydantic models.
"""
from __future__ import annotations

from datetime import datetime, time
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class Subject(str, Enum):
    MATH = "math"
    ENGLISH = "english"
    SCIENCE = "science"
    CHINESE = "chinese"
    CODING = "coding"


class AbsenceStatus(str, Enum):
    REPORTED = "reported"
    MATCHING = "matching"
    PROPOSED = "proposed"
    ASSIGNED = "assigned"
    RESCHEDULED = "rescheduled"
    CANCELLED = "cancelled"


class MatchStrategy(str, Enum):
    G1_DIRECT = "G1_direct"
    G2_CROSS_QUALIFIED = "G2_cross_qualified"
    G3_SWAP = "G3_swap"
    G4_RESCHEDULE = "G4_reschedule"
    G5_ESCALATE = "G5_escalate"


class Teacher(BaseModel):
    id: str
    name: str
    email: str
    slack_handle: Optional[str] = None
    primary_subjects: list[Subject]
    qualified_subjects: list[Subject] = Field(
        default_factory=list,
        description="Subjects this teacher has taught (superset of primary).",
    )
    # Weekly availability pattern: list of (weekday 0-6, start, end) windows.
    availability: list[tuple[int, time, time]] = Field(default_factory=list)


class Student(BaseModel):
    id: str
    name: str
    email: str
    parent_email: Optional[str] = None
    enrolled_class_ids: list[str] = Field(default_factory=list)


class ClassDef(BaseModel):
    """A class is a recurring offering (e.g. 'Intermediate Math, Mondays 4pm')."""
    id: str
    name: str
    subject: Subject
    primary_teacher_id: str
    enrolled_student_ids: list[str] = Field(default_factory=list)


class Session(BaseModel):
    """A single scheduled instance of a class on a specific date/time."""
    id: str
    class_id: str
    starts_at: datetime
    ends_at: datetime
    teacher_id: str  # may differ from class.primary_teacher_id after a sub assignment


class Absence(BaseModel):
    id: str
    session_id: str
    original_teacher_id: str
    original_starts_at: datetime  # captured at report time so reschedule msgs keep both endpoints
    reason: Optional[str] = None
    reported_at: datetime
    status: AbsenceStatus = AbsenceStatus.REPORTED
    resolution_strategy: Optional[MatchStrategy] = None
    assigned_substitute_id: Optional[str] = None
    rescheduled_to: Optional[datetime] = None


class SubstituteAttempt(BaseModel):
    id: str
    absence_id: str
    candidate_teacher_id: str
    strategy: MatchStrategy
    invited_at: datetime
    accepted: Optional[bool] = None
    decided_at: Optional[datetime] = None


class MatchProposal(BaseModel):
    """A proposed resolution. Includes the strategy used and the candidate(s)."""
    strategy: MatchStrategy
    candidate_teacher_id: Optional[str] = None
    reschedule_to: Optional[datetime] = None
    rationale: str
