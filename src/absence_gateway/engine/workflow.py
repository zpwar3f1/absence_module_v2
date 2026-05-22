"""End-to-end absence workflow orchestration.

The workflow doesn't talk to platforms directly — it composes:
- a `DataStore` for reads/writes,
- a `Notifier` for outbound messages,
- the `matching` module for substitute proposals.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from typing import Optional


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)

from ..connectors.base import DataStore, Notifier
from ..models import (
    Absence,
    AbsenceStatus,
    MatchProposal,
    MatchStrategy,
    Session,
    SubstituteAttempt,
)
from . import matching


class AbsenceWorkflow:
    """Engine workflow.

    `notifier` is used for student / parent emails. `instructor_notifier`
    (typically a Slack notifier) is used for substitute-teacher DMs so the
    two audiences get different channels. Defaults to `notifier` if omitted.
    """

    def __init__(self, store: DataStore, notifier: Notifier,
                  instructor_notifier: Optional[Notifier] = None):
        self.store = store
        self.notifier = notifier
        self.instructor_notifier = instructor_notifier or notifier

    # --- 1. Report --------------------------------------------------------
    def report_absence(self, *, session_id: str, original_teacher_id: str,
                        reason: Optional[str] = None) -> Absence:
        session = self.store.get_session(session_id)
        if session is None:
            raise ValueError(f"Unknown session: {session_id}")
        if session.teacher_id != original_teacher_id:
            raise ValueError(
                f"Session {session_id} is not currently assigned to "
                f"teacher {original_teacher_id}"
            )
        absence = Absence(
            id=f"abs_{uuid.uuid4().hex[:10]}",
            session_id=session_id,
            original_teacher_id=original_teacher_id,
            original_starts_at=session.starts_at,
            reason=reason,
            reported_at=_now(),
            status=AbsenceStatus.REPORTED,
        )
        return self.store.save_absence(absence)

    # --- 2. Match ---------------------------------------------------------
    def match(self, absence_id: str) -> MatchProposal:
        absence = self.store.get_absence(absence_id)
        if absence is None:
            raise ValueError(f"Unknown absence: {absence_id}")
        session = self.store.get_session(absence.session_id)
        if session is None:
            raise ValueError(f"Session {absence.session_id} no longer exists")

        self.store.update_absence_status(absence_id, AbsenceStatus.MATCHING)
        proposal = matching.propose_match(
            self.store, session, absence.original_teacher_id
        )

        # Log the attempt for auditability.
        if proposal.strategy != MatchStrategy.G5_ESCALATE and proposal.candidate_teacher_id:
            self.store.save_attempt(SubstituteAttempt(
                id=f"att_{uuid.uuid4().hex[:10]}",
                absence_id=absence_id,
                candidate_teacher_id=proposal.candidate_teacher_id,
                strategy=proposal.strategy,
                invited_at=_now(),
            ))

        absence.resolution_strategy = proposal.strategy
        self.store.save_absence(absence)
        self.store.update_absence_status(absence_id, AbsenceStatus.PROPOSED)
        return proposal

    # --- 3. Assign --------------------------------------------------------
    def assign(self, absence_id: str, proposal: MatchProposal) -> Absence:
        absence = self.store.get_absence(absence_id)
        if absence is None:
            raise ValueError(f"Unknown absence: {absence_id}")
        session = self.store.get_session(absence.session_id)
        if session is None:
            raise ValueError(f"Session {absence.session_id} not found")

        if proposal.strategy in (MatchStrategy.G1_DIRECT, MatchStrategy.G2_CROSS_QUALIFIED,
                                  MatchStrategy.G3_SWAP):
            if not proposal.candidate_teacher_id:
                raise ValueError("Proposal missing candidate_teacher_id for assignment")
            self.store.reassign_session_teacher(session.id, proposal.candidate_teacher_id)
            absence.assigned_substitute_id = proposal.candidate_teacher_id
            absence.status = AbsenceStatus.ASSIGNED

        elif proposal.strategy == MatchStrategy.G4_RESCHEDULE:
            if not proposal.reschedule_to:
                raise ValueError("Reschedule proposal missing reschedule_to")
            self.store.reschedule_session(session.id, proposal.reschedule_to)
            absence.rescheduled_to = proposal.reschedule_to
            absence.status = AbsenceStatus.RESCHEDULED

        elif proposal.strategy == MatchStrategy.G5_ESCALATE:
            absence.status = AbsenceStatus.CANCELLED

        absence.resolution_strategy = proposal.strategy
        return self.store.save_absence(absence)

    # --- Helpers for chat-driven flows ------------------------------------
    def find_sessions_for_teacher_on(self, teacher_id: str, on: date
                                       ) -> list[Session]:
        """All sessions a teacher leads on a given calendar date."""
        out = []
        for s in self.store.list_sessions():
            if s.teacher_id == teacher_id and s.starts_at.date() == on:
                out.append(s)
        return sorted(out, key=lambda s: s.starts_at)

    def find_teacher_by_name_hint(self, hint: str) -> list[str]:
        """Return teacher IDs whose name contains the hint (case-insensitive)."""
        h = hint.strip().lower()
        if not h:
            return []
        out = []
        for t in self.store.list_teachers():
            if h in t.name.lower():
                out.append(t.id)
        return out

    # --- 4a. Notify students / parents ------------------------------------
    def notify_students(self, absence_id: str) -> list[str]:
        absence = self.store.get_absence(absence_id)
        if absence is None:
            raise ValueError(f"Unknown absence: {absence_id}")
        session = self.store.get_session(absence.session_id)
        if session is None:
            raise ValueError(f"Session {absence.session_id} not found")
        cls = self.store.get_class(session.class_id)
        if cls is None:
            raise ValueError(f"Class {session.class_id} not found")
        students = self.store.list_students_in_class(cls.id)

        subject, body = self._compose_message(absence, session, cls.name)
        notification_ids: list[str] = []
        for student in students:
            to = student.parent_email or student.email
            nid = self.notifier.notify(
                to_email=to,
                subject=subject,
                body=body.replace("{recipient_name}", student.name),
                tags={"absence_id": absence_id, "class_id": cls.id,
                       "student_id": student.id},
            )
            notification_ids.append(nid)
        return notification_ids

    # --- 4b. Notify the substitute teacher --------------------------------
    def notify_substitute(self, absence_id: str) -> Optional[str]:
        """DM the assigned substitute on Slack. Returns notification id, or
        None if the absence doesn't have a substitute (e.g. G4 reschedule)."""
        absence = self.store.get_absence(absence_id)
        if absence is None:
            raise ValueError(f"Unknown absence: {absence_id}")
        if not absence.assigned_substitute_id:
            return None
        sub = self.store.get_teacher(absence.assigned_substitute_id)
        if sub is None:
            raise ValueError(f"Substitute teacher {absence.assigned_substitute_id} not found")
        session = self.store.get_session(absence.session_id)
        if session is None:
            raise ValueError(f"Session {absence.session_id} not found")
        cls = self.store.get_class(session.class_id)
        original_teacher = self.store.get_teacher(absence.original_teacher_id)
        original_name = original_teacher.name if original_teacher else absence.original_teacher_id
        students = self.store.list_students_in_class(cls.id) if cls else []

        subject = f"Substitute assignment: {cls.name if cls else session.class_id}"
        body = (
            f"Hi {sub.name},\n\n"
            f"You've been assigned to cover {cls.name if cls else 'a class'} "
            f"on {absence.original_starts_at:%A, %b %d at %I:%M %p}, "
            f"originally led by {original_name}.\n\n"
            f"Students enrolled: {len(students)}\n"
            f"Reason: {absence.reason or 'not specified'}\n\n"
            f"Reply here if there's a conflict — otherwise you're set."
        )
        recipient = sub.slack_handle or sub.email
        return self.instructor_notifier.notify(
            to_email=recipient,  # SlackNotifier reads this as the handle
            subject=subject,
            body=body,
            tags={
                "absence_id": absence_id,
                "session_id": session.id,
                "substitute_id": sub.id,
                "channel": "instructor",
            },
        )

    def _compose_message(self, absence: Absence, session, class_name: str
                          ) -> tuple[str, str]:
        original = absence.original_starts_at

        if absence.status == AbsenceStatus.ASSIGNED:
            sub = self.store.get_teacher(absence.assigned_substitute_id)  # type: ignore[arg-type]
            sub_name = sub.name if sub else "a substitute teacher"
            subj = f"Update: {class_name} on {original:%b %d}"
            body = (
                "Hi {recipient_name},\n\n"
                f"Your regular teacher for {class_name} on "
                f"{original:%A, %b %d at %I:%M %p} is unavailable. "
                f"{sub_name} will lead the session instead at the same time.\n\n"
                "No action needed - see you in class.\n\n- Operations"
            )
            return subj, body

        if absence.status == AbsenceStatus.RESCHEDULED:
            subj = f"Rescheduled: {class_name}"
            new = absence.rescheduled_to
            body = (
                "Hi {recipient_name},\n\n"
                f"Your {class_name} session originally on "
                f"{original:%A, %b %d at %I:%M %p} has been moved to "
                f"{new:%A, %b %d at %I:%M %p}.\n\n"
                "Please update your calendar.\n\n- Operations"
            )
            return subj, body

        # Cancelled / escalated
        subj = f"Cancelled: {class_name} on {original:%b %d}"
        body = (
            "Hi {recipient_name},\n\n"
            f"Today's {class_name} session "
            f"({original:%A, %b %d at %I:%M %p}) is cancelled "
            "due to teacher unavailability. A credit has been added to your account "
            "and we'll be in touch to reschedule.\n\nWe're sorry for the inconvenience.\n\n"
            "- Operations"
        )
        return subj, body
