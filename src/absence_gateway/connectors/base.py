"""Connector Protocols.

Engine code depends only on these interfaces. To support a new platform
(Google Sheets, Airtable, Telegram, Gmail), write a new module implementing
the relevant Protocol; nothing in `engine/` needs to change.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional, Protocol, runtime_checkable

from ..models import (
    Absence,
    AbsenceStatus,
    ClassDef,
    Session,
    Student,
    SubstituteAttempt,
    Teacher,
)


@runtime_checkable
class DataStore(Protocol):
    """Read/write the absence-engine state."""

    # --- Read --------------------------------------------------------------
    def list_teachers(self) -> list[Teacher]: ...
    def get_teacher(self, teacher_id: str) -> Optional[Teacher]: ...

    def list_classes(self) -> list[ClassDef]: ...
    def get_class(self, class_id: str) -> Optional[ClassDef]: ...

    def list_students_in_class(self, class_id: str) -> list[Student]: ...

    def list_sessions(self) -> list[Session]: ...
    def get_session(self, session_id: str) -> Optional[Session]: ...
    def sessions_overlapping(
        self, starts_at: datetime, ends_at: datetime
    ) -> list[Session]: ...

    def list_absences(self) -> list[Absence]: ...
    def get_absence(self, absence_id: str) -> Optional[Absence]: ...

    def list_attempts_for_absence(
        self, absence_id: str
    ) -> list[SubstituteAttempt]: ...

    # --- Write -------------------------------------------------------------
    def save_absence(self, absence: Absence) -> Absence: ...
    def update_absence_status(
        self, absence_id: str, status: AbsenceStatus
    ) -> None: ...
    def save_attempt(self, attempt: SubstituteAttempt) -> SubstituteAttempt: ...
    def reassign_session_teacher(
        self, session_id: str, new_teacher_id: str
    ) -> None: ...
    def reschedule_session(self, session_id: str, new_start: datetime) -> None: ...


@runtime_checkable
class Notifier(Protocol):
    """Draft and (optionally) send notifications to students, parents, or staff.

    Implementations may choose to only draft (e.g. write to Gmail Drafts)
    rather than send directly — this is the safe default for a portfolio demo.
    """

    def notify(
        self,
        *,
        to_email: str,
        subject: str,
        body: str,
        tags: Optional[dict[str, str]] = None,
    ) -> str:
        """Return a notification id (or draft id)."""
        ...


@runtime_checkable
class ChatSurface(Protocol):
    """Inbound ops commands; outbound replies.

    A real implementation might be Telegram long-poll, Slack RTM, etc.
    The engine doesn't know which — it just calls `receive` to pull
    commands and `reply` to respond.
    """

    def receive(self) -> list[dict]: ...
    def reply(self, *, conversation_id: str, text: str) -> None: ...
