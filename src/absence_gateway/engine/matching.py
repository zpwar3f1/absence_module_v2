"""G1-G5 substitute matching.

Strategies run in order until one returns a non-empty proposal. Each
strategy is a small pure-ish function over the `DataStore` and the
target `Session`. Calling sites can also run a single strategy in
isolation (useful for tests and for the gateway's `/match?strategy=Gx`).

TODO: align with the authoritative HANDOFF.md spec. The current logic
is a reasonable interpretation, marked with `# spec:` where the user's
spec should override.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional

from ..connectors.base import DataStore
from ..models import MatchProposal, MatchStrategy, Session, Subject, Teacher


# --- helpers ---------------------------------------------------------------
def _teacher_free_in(teacher: Teacher, session: Session, store: DataStore) -> bool:
    """A teacher is free if they don't already teach a session overlapping this one."""
    overlap = store.sessions_overlapping(session.starts_at, session.ends_at)
    return not any(s.teacher_id == teacher.id and s.id != session.id for s in overlap)


def _availability_covers(teacher: Teacher, session: Session) -> bool:
    """Does the teacher's weekly availability cover the session window?"""
    if not teacher.availability:
        return True  # Treat empty availability as "no constraint declared".
    weekday = session.starts_at.weekday()
    s_t = session.starts_at.time()
    e_t = session.ends_at.time()
    for d, start, end in teacher.availability:
        if d == weekday and start <= s_t and end >= e_t:
            return True
    return False


def _candidates_with(store: DataStore, *, having_subject: Subject,
                      qualified_only: bool, session: Session,
                      exclude_teacher_id: str) -> list[Teacher]:
    out = []
    for t in store.list_teachers():
        if t.id == exclude_teacher_id:
            continue
        if qualified_only:
            if having_subject not in t.qualified_subjects:
                continue
        else:
            if having_subject not in t.primary_subjects:
                continue
        if not _availability_covers(t, session):
            continue
        if not _teacher_free_in(t, session, store):
            continue
        out.append(t)
    return out


# --- strategies ------------------------------------------------------------
def g1_direct(store: DataStore, session: Session, absent_teacher_id: str,
               class_subject: Subject) -> Optional[MatchProposal]:
    """G1: someone whose primary subject matches and is free this session."""
    cands = _candidates_with(
        store,
        having_subject=class_subject,
        qualified_only=False,
        session=session,
        exclude_teacher_id=absent_teacher_id,
    )
    if not cands:
        return None
    # spec: tiebreak rule (load? seniority?) — TODO from HANDOFF.md
    chosen = cands[0]
    return MatchProposal(
        strategy=MatchStrategy.G1_DIRECT,
        candidate_teacher_id=chosen.id,
        rationale=(f"G1: {chosen.name} teaches {class_subject.value} as a primary "
                    f"subject and is free in this session window."),
    )


def g2_cross_qualified(store: DataStore, session: Session, absent_teacher_id: str,
                        class_subject: Subject) -> Optional[MatchProposal]:
    """G2: teacher has taught this subject before (qualified, not primary) and is free."""
    cands = _candidates_with(
        store,
        having_subject=class_subject,
        qualified_only=True,
        session=session,
        exclude_teacher_id=absent_teacher_id,
    )
    # Exclude anyone G1 would've picked (primary): we want qualified-not-primary here.
    cands = [t for t in cands if class_subject not in t.primary_subjects]
    if not cands:
        return None
    chosen = cands[0]
    return MatchProposal(
        strategy=MatchStrategy.G2_CROSS_QUALIFIED,
        candidate_teacher_id=chosen.id,
        rationale=(f"G2: {chosen.name} has taught {class_subject.value} previously "
                    f"and is free in this window."),
    )


def g3_swap(store: DataStore, session: Session, absent_teacher_id: str,
             class_subject: Subject) -> Optional[MatchProposal]:
    """G3: a primary-subject teacher who is busy now but could be swapped.

    Stub logic: look for a teacher whose only conflicting session also has
    an obvious swap candidate. A real implementation would build a
    swap-feasibility graph. For the portfolio demo we just identify a
    plausible swap pair and emit a proposal pointing at the principal
    candidate; the actual swap orchestration is left to ops sign-off.
    """
    overlap = store.sessions_overlapping(session.starts_at, session.ends_at)
    busy_teacher_ids = {s.teacher_id for s in overlap if s.id != session.id}
    for t in store.list_teachers():
        if t.id == absent_teacher_id:
            continue
        if class_subject not in t.primary_subjects:
            continue
        if t.id in busy_teacher_ids:
            # spec: confirm swap pair feasibility — TODO from HANDOFF.md
            return MatchProposal(
                strategy=MatchStrategy.G3_SWAP,
                candidate_teacher_id=t.id,
                rationale=(f"G3: {t.name} is qualified but currently teaching another "
                            f"session — propose swap (requires ops confirmation)."),
            )
    return None


def g4_reschedule(store: DataStore, session: Session, absent_teacher_id: str
                    ) -> Optional[MatchProposal]:
    """G4: reschedule to the original teacher's next available window (within 7 days)."""
    teacher = store.get_teacher(absent_teacher_id)
    if not teacher:
        return None
    duration = session.ends_at - session.starts_at
    # spec: search horizon (7d?) and step size — TODO from HANDOFF.md
    for day_offset in range(1, 8):
        candidate_start = session.starts_at + timedelta(days=day_offset)
        candidate_end = candidate_start + duration
        if not _availability_covers(teacher, Session(
            id=session.id,
            class_id=session.class_id,
            starts_at=candidate_start,
            ends_at=candidate_end,
            teacher_id=teacher.id,
        )):
            continue
        # Check the teacher isn't already booked then.
        overlap = store.sessions_overlapping(candidate_start, candidate_end)
        if any(s.teacher_id == teacher.id and s.id != session.id for s in overlap):
            continue
        return MatchProposal(
            strategy=MatchStrategy.G4_RESCHEDULE,
            candidate_teacher_id=teacher.id,
            reschedule_to=candidate_start,
            rationale=(f"G4: reschedule to {candidate_start.isoformat()} "
                        f"(original teacher's next free window)."),
        )
    return None


def g5_escalate(session: Session) -> MatchProposal:
    """G5: nothing worked — escalate to ops, cancel + credit."""
    return MatchProposal(
        strategy=MatchStrategy.G5_ESCALATE,
        candidate_teacher_id=None,
        rationale=("G5: no substitute and no reschedule window found within "
                    "the search horizon. Escalating to ops for manual handling; "
                    "students should be notified of cancellation + credit."),
    )


# --- orchestrator ----------------------------------------------------------
def propose_match(store: DataStore, session: Session, absent_teacher_id: str
                    ) -> MatchProposal:
    """Run G1 → G5 in order; return the first non-empty proposal."""
    cls = store.get_class(session.class_id)
    if cls is None:
        # Without a class we can't determine subject — go straight to escalate.
        return g5_escalate(session)
    subject = cls.subject

    for strategy_fn in (
        lambda: g1_direct(store, session, absent_teacher_id, subject),
        lambda: g2_cross_qualified(store, session, absent_teacher_id, subject),
        lambda: g3_swap(store, session, absent_teacher_id, subject),
        lambda: g4_reschedule(store, session, absent_teacher_id),
    ):
        result = strategy_fn()
        if result is not None:
            return result

    return g5_escalate(session)
