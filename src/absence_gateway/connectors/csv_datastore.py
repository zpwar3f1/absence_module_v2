"""CSV-backed `DataStore` implementation.

Reads the seed dataset on init, then mutates in-memory and persists
mutable state (absences, substitute attempts, session changes) back to
the runtime CSVs. Good enough for the portfolio demo and integration tests.
"""
from __future__ import annotations

import csv
import json
from datetime import datetime, time
from pathlib import Path
from typing import Optional

from ..models import (
    Absence,
    AbsenceStatus,
    ClassDef,
    Session,
    Student,
    Subject,
    SubstituteAttempt,
    Teacher,
)
from .base import DataStore


def _parse_availability(raw: str) -> list[tuple[int, time, time]]:
    if not raw:
        return []
    # Format: "1:09:00-12:00;3:14:00-17:00"
    out = []
    for slot in raw.split(";"):
        slot = slot.strip()
        if not slot:
            continue
        day, span = slot.split(":", 1)
        start_s, end_s = span.split("-")
        out.append((int(day), time.fromisoformat(start_s), time.fromisoformat(end_s)))
    return out


def _format_availability(slots: list[tuple[int, time, time]]) -> str:
    return ";".join(f"{d}:{s.isoformat(timespec='minutes')}-{e.isoformat(timespec='minutes')}"
                     for d, s, e in slots)


class CSVDataStore(DataStore):
    def __init__(self, seed_dir: Path, runtime_dir: Path):
        self.seed_dir = Path(seed_dir)
        self.runtime_dir = Path(runtime_dir)
        self.runtime_dir.mkdir(parents=True, exist_ok=True)
        self._teachers = self._load_teachers()
        self._classes = self._load_classes()
        self._students = self._load_students()
        self._sessions = self._load_sessions()
        self._absences = self._load_absences()
        self._attempts = self._load_attempts()

    # --- loaders -----------------------------------------------------------
    def _load_teachers(self) -> dict[str, Teacher]:
        path = self.seed_dir / "teachers.csv"
        out: dict[str, Teacher] = {}
        with path.open(newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                out[row["id"]] = Teacher(
                    id=row["id"],
                    name=row["name"],
                    email=row["email"],
                    slack_handle=row.get("slack_handle") or None,
                    primary_subjects=[Subject(s) for s in row["primary_subjects"].split("|") if s],
                    qualified_subjects=[Subject(s) for s in row["qualified_subjects"].split("|") if s],
                    availability=_parse_availability(row["availability"]),
                )
        return out

    def _load_classes(self) -> dict[str, ClassDef]:
        path = self.seed_dir / "classes.csv"
        out: dict[str, ClassDef] = {}
        with path.open(newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                out[row["id"]] = ClassDef(
                    id=row["id"],
                    name=row["name"],
                    subject=Subject(row["subject"]),
                    primary_teacher_id=row["primary_teacher_id"],
                    enrolled_student_ids=row["enrolled_student_ids"].split("|") if row["enrolled_student_ids"] else [],
                )
        return out

    def _load_students(self) -> dict[str, Student]:
        path = self.seed_dir / "students.csv"
        out: dict[str, Student] = {}
        with path.open(newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                out[row["id"]] = Student(
                    id=row["id"],
                    name=row["name"],
                    email=row["email"],
                    parent_email=row.get("parent_email") or None,
                    enrolled_class_ids=row["enrolled_class_ids"].split("|") if row["enrolled_class_ids"] else [],
                )
        return out

    def _load_sessions(self) -> dict[str, Session]:
        # Seed file is read-only — but runtime overrides take precedence.
        merged: dict[str, Session] = {}
        for src in (self.seed_dir / "sessions.csv", self.runtime_dir / "sessions_overrides.csv"):
            if not src.exists():
                continue
            with src.open(newline="", encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    merged[row["id"]] = Session(
                        id=row["id"],
                        class_id=row["class_id"],
                        starts_at=datetime.fromisoformat(row["starts_at"]),
                        ends_at=datetime.fromisoformat(row["ends_at"]),
                        teacher_id=row["teacher_id"],
                    )
        return merged

    def _load_absences(self) -> dict[str, Absence]:
        path = self.runtime_dir / "absences.jsonl"
        out: dict[str, Absence] = {}
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    a = Absence.model_validate_json(line)
                    out[a.id] = a
        return out

    def _load_attempts(self) -> list[SubstituteAttempt]:
        path = self.runtime_dir / "substitute_attempts.jsonl"
        out: list[SubstituteAttempt] = []
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    out.append(SubstituteAttempt.model_validate_json(line))
        return out

    # --- persistence -------------------------------------------------------
    def _append_jsonl(self, filename: str, payload: str) -> None:
        path = self.runtime_dir / filename
        with path.open("a", encoding="utf-8") as f:
            f.write(payload + "\n")

    def _rewrite_absences(self) -> None:
        path = self.runtime_dir / "absences.jsonl"
        with path.open("w", encoding="utf-8") as f:
            for a in self._absences.values():
                f.write(a.model_dump_json() + "\n")

    def _write_session_override(self, session: Session) -> None:
        # Maintain a single overrides CSV; rewrite on each change.
        path = self.runtime_dir / "sessions_overrides.csv"
        # Only persist sessions whose teacher_id or schedule differs from seed.
        with path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["id", "class_id", "starts_at", "ends_at", "teacher_id"])
            for sid, sess in self._sessions.items():
                writer.writerow([
                    sess.id,
                    sess.class_id,
                    sess.starts_at.isoformat(),
                    sess.ends_at.isoformat(),
                    sess.teacher_id,
                ])

    # --- DataStore interface ----------------------------------------------
    def list_teachers(self) -> list[Teacher]:
        return list(self._teachers.values())

    def get_teacher(self, teacher_id: str) -> Optional[Teacher]:
        return self._teachers.get(teacher_id)

    def list_classes(self) -> list[ClassDef]:
        return list(self._classes.values())

    def get_class(self, class_id: str) -> Optional[ClassDef]:
        return self._classes.get(class_id)

    def list_students_in_class(self, class_id: str) -> list[Student]:
        cls = self._classes.get(class_id)
        if not cls:
            return []
        return [self._students[sid] for sid in cls.enrolled_student_ids if sid in self._students]

    def list_sessions(self) -> list[Session]:
        return list(self._sessions.values())

    def get_session(self, session_id: str) -> Optional[Session]:
        return self._sessions.get(session_id)

    def sessions_overlapping(self, starts_at, ends_at) -> list[Session]:
        return [s for s in self._sessions.values()
                if s.starts_at < ends_at and s.ends_at > starts_at]

    def list_absences(self) -> list[Absence]:
        return list(self._absences.values())

    def get_absence(self, absence_id: str) -> Optional[Absence]:
        return self._absences.get(absence_id)

    def list_attempts_for_absence(self, absence_id: str) -> list[SubstituteAttempt]:
        return [a for a in self._attempts if a.absence_id == absence_id]

    def save_absence(self, absence: Absence) -> Absence:
        self._absences[absence.id] = absence
        self._rewrite_absences()
        return absence

    def update_absence_status(self, absence_id: str, status: AbsenceStatus) -> None:
        a = self._absences[absence_id]
        a.status = status
        self._rewrite_absences()

    def save_attempt(self, attempt: SubstituteAttempt) -> SubstituteAttempt:
        self._attempts.append(attempt)
        self._append_jsonl("substitute_attempts.jsonl", attempt.model_dump_json())
        return attempt

    def reassign_session_teacher(self, session_id: str, new_teacher_id: str) -> None:
        s = self._sessions[session_id]
        s.teacher_id = new_teacher_id
        self._write_session_override(s)

    def reschedule_session(self, session_id: str, new_start: datetime) -> None:
        s = self._sessions[session_id]
        delta = s.ends_at - s.starts_at
        s.starts_at = new_start
        s.ends_at = new_start + delta
        self._write_session_override(s)
