"""End-to-end demo: report an absence, run G1-G5 matching, assign, notify.

Run after `python scripts/seed_data.py`.

No HTTP server needed — exercises the engine + connectors directly.
This is exactly the path the FastAPI endpoints take internally.
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from absence_gateway.connectors.csv_datastore import CSVDataStore  # noqa: E402
from absence_gateway.connectors.console_notifier import ConsoleNotifier  # noqa: E402
from absence_gateway.engine.workflow import AbsenceWorkflow  # noqa: E402


SEED_DIR = ROOT / "data" / "seed"
RUNTIME_DIR = ROOT / "data" / "runtime"


def _fresh_runtime() -> None:
    if RUNTIME_DIR.exists():
        shutil.rmtree(RUNTIME_DIR)
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)


def banner(title: str) -> None:
    print()
    print("=" * 70)
    print(f"  {title}")
    print("=" * 70)


def main() -> None:
    _fresh_runtime()

    store = CSVDataStore(seed_dir=SEED_DIR, runtime_dir=RUNTIME_DIR)
    notifier = ConsoleNotifier()
    wf = AbsenceWorkflow(store=store, notifier=notifier)

    # Pick the first upcoming math class session — Alice Wong's.
    sessions = sorted(store.list_sessions(), key=lambda s: s.starts_at)
    target_session = next(s for s in sessions if s.teacher_id == "t1")
    cls = store.get_class(target_session.class_id)

    banner("1. Report absence")
    print(f"Session:       {target_session.id}  ({cls.name})")
    print(f"Original tch:  t1 (Alice Wong)")
    print(f"Window:        {target_session.starts_at}  ->  {target_session.ends_at}")

    absence = wf.report_absence(
        session_id=target_session.id,
        original_teacher_id="t1",
        reason="Family emergency",
    )
    print(f"Absence saved: {absence.id}  status={absence.status.value}")

    banner("2. Match (run G1 -> G5 until one returns)")
    proposal = wf.match(absence.id)
    print(f"Strategy:      {proposal.strategy.value}")
    print(f"Candidate:     {proposal.candidate_teacher_id}")
    if proposal.reschedule_to:
        print(f"Reschedule to: {proposal.reschedule_to}")
    print(f"Rationale:     {proposal.rationale}")

    banner("3. Assign")
    assigned = wf.assign(absence.id, proposal)
    print(f"Absence id:    {assigned.id}")
    print(f"Status:        {assigned.status.value}")
    if assigned.assigned_substitute_id:
        sub = store.get_teacher(assigned.assigned_substitute_id)
        print(f"Substitute:    {sub.name} ({sub.id})")
    if assigned.rescheduled_to:
        print(f"New window:    {assigned.rescheduled_to}")

    banner("4. Notify enrolled students / parents")
    ids = wf.notify_students(absence.id)
    print(f"Sent / drafted {len(ids)} notification(s): {ids}")

    banner("5. Audit trail")
    attempts = store.list_attempts_for_absence(absence.id)
    print(f"Substitute attempts logged for {absence.id}: {len(attempts)}")
    for a in attempts:
        print(f"  - {a.strategy.value}  candidate={a.candidate_teacher_id}  at {a.invited_at}")

    print()
    print(f"Runtime state written to: {RUNTIME_DIR}")
    print("  absences.jsonl  substitute_attempts.jsonl  (sessions_overrides.csv if assigned)")


if __name__ == "__main__":
    main()
