"""Generate the 48-row mock dataset.

Layout:
- teachers.csv (8 rows)
- students.csv (24 rows)
- classes.csv  (16 rows)
- sessions.csv (the next two weeks of class sessions, derived from classes)

Together that is the same 48-row shape used for Phase 0.
"""
from __future__ import annotations

import csv
import sys
from datetime import datetime, time, timedelta
from pathlib import Path

# Allow running this script directly from the project root.
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from absence_gateway.models import Subject  # noqa: E402

SEED_DIR = ROOT / "data" / "seed"
SEED_DIR.mkdir(parents=True, exist_ok=True)


# --- Teachers (8) ---------------------------------------------------------
#       id     name              email                   slack       primary    qualified           availability
TEACHERS = [
    ("t1", "Alice Wong",     "alice@example.com",   "@alice.wong",   "math",     "math|coding",     "1:09:00-17:00;3:09:00-17:00"),
    ("t2", "Brian Patel",    "brian@example.com",   "@brian.patel",  "math",     "math|science",    "1:09:00-17:00;2:09:00-17:00;4:09:00-17:00"),
    ("t3", "Sarah Chen",     "sarah@example.com",   "@sarah.chen",   "english",  "english|chinese", "1:09:00-13:00;3:09:00-17:00"),
    ("t4", "Daniel Kim",     "daniel@example.com",  "@daniel.kim",   "english",  "english",         "1:09:00-13:00;3:14:00-20:00;5:14:00-20:00"),
    ("t5", "Esme Roberts",   "esme@example.com",    "@esme.roberts", "science",  "science|math",    "2:09:00-17:00;4:14:00-20:00"),
    ("t6", "Faisal Ahmed",   "faisal@example.com",  "@faisal.ahmed", "science",  "science|coding",  "1:09:00-17:00;5:09:00-17:00"),
    ("t7", "Grace Chen",     "grace@example.com",   "@grace.chen",   "chinese",  "chinese|english", "2:14:00-20:00;4:14:00-20:00"),
    ("t8", "Henry Singh",    "henry@example.com",   "@henry.singh",  "coding",   "coding|math",     "3:09:00-17:00;5:14:00-20:00"),
]


# --- Students (24) --------------------------------------------------------
def _gen_students() -> list[tuple]:
    rows = []
    for i in range(1, 25):
        sid = f"s{i}"
        rows.append((
            sid,
            f"Student {i:02d}",
            f"student{i:02d}@example.com",
            f"parent{i:02d}@example.com",
            "",  # enrolled_class_ids filled in after classes are generated
        ))
    return rows

STUDENTS = _gen_students()


# --- Classes (16) ---------------------------------------------------------
# (id, name, subject, primary_teacher_id)
CLASS_DEFS = [
    ("c01", "Math Beginners",      "math",     "t1"),
    ("c02", "Math Intermediate",   "math",     "t2"),
    ("c03", "English Reading",     "english",  "t3"),
    ("c04", "English Writing",     "english",  "t4"),
    ("c05", "Science Basics",      "science",  "t5"),
    ("c06", "Science Advanced",    "science",  "t6"),
    ("c07", "Chinese Beginners",   "chinese",  "t7"),
    ("c08", "Coding 101",          "coding",   "t8"),
    ("c09", "Math Olympiad Prep",  "math",     "t1"),
    ("c10", "Algebra II",          "math",     "t2"),
    ("c11", "Creative Writing",    "english",  "t3"),
    ("c12", "Speech & Debate",     "english",  "t4"),
    ("c13", "Biology Foundations", "science",  "t5"),
    ("c14", "Physics Foundations", "science",  "t6"),
    ("c15", "Chinese Conversation","chinese",  "t7"),
    ("c16", "Python for Kids",     "coding",   "t8"),
]


def _assign_students_to_classes() -> dict[str, list[str]]:
    """Each student enrolls in ~2 classes; each class gets 3 students."""
    mapping: dict[str, list[str]] = {cid: [] for cid, *_ in CLASS_DEFS}
    student_ids = [s[0] for s in STUDENTS]
    for idx, sid in enumerate(student_ids):
        # Pick two classes deterministically by index.
        c1 = CLASS_DEFS[idx % len(CLASS_DEFS)][0]
        c2 = CLASS_DEFS[(idx + 5) % len(CLASS_DEFS)][0]
        if sid not in mapping[c1]:
            mapping[c1].append(sid)
        if sid not in mapping[c2]:
            mapping[c2].append(sid)
    return mapping


# --- Sessions: derive the next 2 weeks of class instances -----------------
def _next_weekday(start: datetime, target_weekday: int) -> datetime:
    days_ahead = (target_weekday - start.weekday()) % 7
    if days_ahead == 0:
        days_ahead = 7
    return start + timedelta(days=days_ahead)


def _class_session_pattern(class_idx: int) -> tuple[int, time]:
    """Deterministic weekday + start-time per class index."""
    weekdays = [1, 2, 3, 4, 5]  # Tue-Sat
    starts = [time(9, 0), time(10, 30), time(14, 0), time(15, 30), time(17, 0)]
    return weekdays[class_idx % len(weekdays)], starts[class_idx % len(starts)]


def _gen_sessions() -> list[tuple]:
    rows = []
    today = datetime(2026, 5, 22, 0, 0)  # fixed seed date for reproducibility
    for cls_idx, (cid, _name, _subject, tid) in enumerate(CLASS_DEFS):
        weekday, start_t = _class_session_pattern(cls_idx)
        first = _next_weekday(today, weekday)
        first_start = first.replace(hour=start_t.hour, minute=start_t.minute)
        # Two upcoming sessions per class.
        for occ in range(2):
            session_start = first_start + timedelta(days=7 * occ)
            session_end = session_start + timedelta(minutes=60)
            sid = f"{cid}-w{occ+1}"
            rows.append((
                sid,
                cid,
                session_start.isoformat(),
                session_end.isoformat(),
                tid,
            ))
    return rows


# --- Write CSVs -----------------------------------------------------------
def _write_csv(path: Path, header: list[str], rows: list[tuple]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        for row in rows:
            w.writerow(row)


def main() -> None:
    # Teachers
    _write_csv(
        SEED_DIR / "teachers.csv",
        ["id", "name", "email", "slack_handle", "primary_subjects", "qualified_subjects", "availability"],
        TEACHERS,
    )

    # Classes — enrollment populated from student assignment
    enrollment = _assign_students_to_classes()
    class_rows = []
    for cid, name, subject, tid in CLASS_DEFS:
        class_rows.append((cid, name, subject, tid, "|".join(enrollment[cid])))
    _write_csv(
        SEED_DIR / "classes.csv",
        ["id", "name", "subject", "primary_teacher_id", "enrolled_student_ids"],
        class_rows,
    )

    # Students — enrolled_class_ids populated
    student_classes: dict[str, list[str]] = {s[0]: [] for s in STUDENTS}
    for cid, sids in enrollment.items():
        for sid in sids:
            student_classes[sid].append(cid)
    student_rows = []
    for sid, name, email, parent, _ in STUDENTS:
        student_rows.append((sid, name, email, parent, "|".join(student_classes[sid])))
    _write_csv(
        SEED_DIR / "students.csv",
        ["id", "name", "email", "parent_email", "enrolled_class_ids"],
        student_rows,
    )

    # Sessions
    sessions = _gen_sessions()
    _write_csv(
        SEED_DIR / "sessions.csv",
        ["id", "class_id", "starts_at", "ends_at", "teacher_id"],
        sessions,
    )

    print(f"Wrote seed dataset to {SEED_DIR}")
    print(f"  teachers.csv  {len(TEACHERS)}")
    print(f"  students.csv  {len(STUDENTS)}")
    print(f"  classes.csv   {len(CLASS_DEFS)}")
    print(f"  sessions.csv  {len(sessions)}")
    print(f"Total rows: {len(TEACHERS) + len(STUDENTS) + len(CLASS_DEFS) + len(sessions)}")


if __name__ == "__main__":
    main()
