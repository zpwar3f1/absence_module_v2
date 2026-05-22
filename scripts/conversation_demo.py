"""End-to-end conversational demo — three scenarios.

Simulates a real Telegram conversation between the ops user and the
absence engine. Three scenarios run back-to-back against a shared data
store (separate chat threads keep the conversation state isolated):

  A. Happy path        — Sarah out Tuesday Jun 2 -> Daniel Kim subs, confirmed.
  B. Rejection         — Sarah out Thursday Jun 4 -> bot proposes, user cancels.
  C. Reschedule (G4)   — Henry out Wednesday May 27 -> no qualified sub free;
                          engine proposes a reschedule to Henry's next window.

Every external action runs in DRY_RUN mode — no HTTP calls. Each
connector logs the payload it *would* have sent.
"""
from __future__ import annotations

import csv
import json
import shutil
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from absence_gateway.connectors.csv_datastore import CSVDataStore  # noqa: E402
from absence_gateway.connectors.gmail_notifier import GmailNotifier  # noqa: E402
from absence_gateway.connectors.slack_notifier import SlackNotifier  # noqa: E402
from absence_gateway.connectors.telegram_chat import TelegramChatSurface  # noqa: E402
from absence_gateway.engine.workflow import AbsenceWorkflow  # noqa: E402
from absence_gateway.nlu.mock_parser import MockIntentParser  # noqa: E402
from absence_gateway.orchestrator import (  # noqa: E402
    ConversationStore,
    Orchestrator,
)


SEED_DIR = ROOT / "data" / "seed"
RUNTIME_DIR = ROOT / "data" / "runtime"


# --- Pretty output helpers ------------------------------------------------
def banner(text: str, char: str = "=", w: int = 72) -> None:
    print()
    print(char * w)
    print(f"  {text}")
    print(char * w)


def turn(label: str) -> None:
    print()
    print("-" * 72)
    print(f"  {label}")
    print("-" * 72)


def show_user(text: str) -> None:
    print("[USER -> BOT]")
    print(f"  \"{text}\"")
    print()


def show_intent_debug(parser: MockIntentParser, text: str, today: date) -> None:
    intent = parser.parse(text, today=today)
    parts = [f"intent={intent.kind.value}"]
    if intent.teacher_name:
        parts.append(f"teacher='{intent.teacher_name}'")
    if intent.absent_date:
        parts.append(f"date={intent.absent_date}")
    if intent.reason:
        parts.append(f"reason='{intent.reason}'")
    parts.append(f"confidence={intent.confidence}")
    print(f"[BOT (NLU)]  {'  '.join(parts)}")
    print()


# --- Demo -----------------------------------------------------------------
def main() -> None:
    # Fresh runtime so the demo is reproducible.
    if RUNTIME_DIR.exists():
        shutil.rmtree(RUNTIME_DIR)
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)

    # All connectors share the same data store + notifiers.
    store = CSVDataStore(seed_dir=SEED_DIR, runtime_dir=RUNTIME_DIR)
    gmail = GmailNotifier(mode="draft", dry_run=True,
                            log_dir=RUNTIME_DIR / "gmail",
                            from_address="ops@school.example.com")
    slack = SlackNotifier(dry_run=True, log_dir=RUNTIME_DIR / "slack")
    chat = TelegramChatSurface(bot_token="DEMO_NO_TOKEN", dry_run=True,
                                 log_dir=RUNTIME_DIR / "telegram")
    parser = MockIntentParser()
    workflow = AbsenceWorkflow(store=store, notifier=gmail,
                                 instructor_notifier=slack)
    convo_store = ConversationStore(RUNTIME_DIR / "conversations.json")
    orch = Orchestrator(chat=chat, parser=parser, workflow=workflow,
                         state_store=convo_store, today=date(2026, 5, 22))

    banner("EduSchedule conversational demo (Telegram dry-run)")
    print("Today (simulated):  2026-05-22 (Friday)")
    print("Connectors:         Telegram, Slack, Gmail, Sheets — all DRY_RUN")
    print("Three scenarios:    A) happy path  B) rejection  C) unknown teacher")

    _scenario_a(orch, parser)
    _scenario_b(orch, parser)
    _scenario_c(orch, parser)
    _audit(store)


# --- Scenario A: happy path -----------------------------------------------
def _scenario_a(orch: Orchestrator, parser: MockIntentParser) -> None:
    banner("Scenario A — happy path (G1 substitute assignment)", char="#")
    print("Sarah Chen reports out for Tuesday Jun 2. Engine finds Daniel Kim")
    print("free at that time; user confirms; engine executes.")

    cid = "ops-chat-001"

    turn("A.1 - user reports the absence")
    msg = "Sarah needs a day off on June 2 -- feeling unwell"
    show_user(msg)
    show_intent_debug(parser, msg, today=orch.today)
    orch.chat.inject(conversation_id=cid, text=msg)
    orch.step()

    turn("A.2 - user confirms")
    msg = "yes"
    show_user(msg)
    show_intent_debug(parser, msg, today=orch.today)
    orch.chat.inject(conversation_id=cid, text=msg)
    orch.step()


# --- Scenario B: rejection ------------------------------------------------
def _scenario_b(orch: Orchestrator, parser: MockIntentParser) -> None:
    banner("Scenario B — user rejects the proposal", char="#")
    print("Sarah reports out for Thursday Jun 4. Engine proposes Daniel Kim.")
    print("User changes their mind and rejects — no changes get written.")

    cid = "ops-chat-002"

    turn("B.1 - user reports the absence")
    msg = "actually Sarah is out on June 4 too"
    show_user(msg)
    show_intent_debug(parser, msg, today=orch.today)
    orch.chat.inject(conversation_id=cid, text=msg)
    orch.step()

    turn("B.2 - user rejects")
    msg = "no, never mind"
    show_user(msg)
    show_intent_debug(parser, msg, today=orch.today)
    orch.chat.inject(conversation_id=cid, text=msg)
    orch.step()


# --- Scenario C: unknown teacher -----------------------------------------
def _scenario_c(orch: Orchestrator, parser: MockIntentParser) -> None:
    banner("Scenario C — bot handles an unknown teacher name gracefully", char="#")
    print("User types a name that isn't on the roster. The engine never")
    print("creates phantom records — it just asks the user to clarify.")

    cid = "ops-chat-003"

    turn("C.1 - user reports absence for an unknown teacher")
    msg = "Mike is out tomorrow"
    show_user(msg)
    show_intent_debug(parser, msg, today=orch.today)
    orch.chat.inject(conversation_id=cid, text=msg)
    orch.step()


# --- Final audit ---------------------------------------------------------
def _audit(store: CSVDataStore) -> None:
    banner("Audit trail (all runtime artifacts)", char="=")

    absences = store.list_absences()
    print(f"Absences logged:       {len(absences)}")
    for a in absences:
        sub = store.get_teacher(a.assigned_substitute_id) if a.assigned_substitute_id else None
        sub_name = sub.name if sub else "-"
        resched = a.rescheduled_to.isoformat(timespec="minutes") if a.rescheduled_to else "-"
        print(f"  {a.id}  session={a.session_id}  status={a.status.value}  "
              f"strategy={a.resolution_strategy.value if a.resolution_strategy else '-'}  "
              f"sub={sub_name}  resched_to={resched}")

    attempts = []
    for a in absences:
        attempts.extend(store.list_attempts_for_absence(a.id))
    print(f"Substitute attempts:   {len(attempts)}")
    for at in attempts:
        cand = store.get_teacher(at.candidate_teacher_id)
        print(f"  {at.id}  absence={at.absence_id}  {at.strategy.value}  "
              f"candidate={cand.name if cand else at.candidate_teacher_id}")

    slack_files = sorted((RUNTIME_DIR / "slack").glob("*.json")) if (RUNTIME_DIR / "slack").exists() else []
    print(f"Slack DMs logged:      {len(slack_files)}")
    for p in slack_files:
        rec = json.loads(p.read_text(encoding="utf-8"))
        print(f"  {p.name}  -> {rec['payload']['channel']}")

    gmail_files = sorted((RUNTIME_DIR / "gmail").glob("*.json")) if (RUNTIME_DIR / "gmail").exists() else []
    print(f"Gmail drafts written:  {len(gmail_files)}")
    for p in gmail_files:
        rec = json.loads(p.read_text(encoding="utf-8"))
        print(f"  {p.name}  -> {rec['to']}  '{rec['subject']}'")

    overrides = RUNTIME_DIR / "sessions_overrides.csv"
    if overrides.exists():
        print(f"Sheet override file:   {overrides.relative_to(ROOT)}")
        with overrides.open(encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        with (SEED_DIR / "sessions.csv").open(encoding="utf-8") as f:
            seed = {r["id"]: r for r in csv.DictReader(f)}
        for r in rows:
            seed_row = seed.get(r["id"], {})
            changes = []
            if seed_row.get("teacher_id") != r["teacher_id"]:
                changes.append(f"teacher {seed_row.get('teacher_id')} -> {r['teacher_id']}")
            if seed_row.get("starts_at") != r["starts_at"]:
                changes.append(f"starts_at {seed_row.get('starts_at')} -> {r['starts_at']}")
            if changes:
                print(f"  session {r['id']}: " + "; ".join(changes))

    banner("Inspecting one Slack DM and one Gmail draft", char="=")
    if slack_files:
        print("\n--- Slack DM ---")
        print(slack_files[0].read_text(encoding="utf-8"))
    if gmail_files:
        print("\n--- Gmail draft ---")
        print(gmail_files[0].read_text(encoding="utf-8"))

    print()
    print("Demo complete. All artifacts under data/runtime/.")


if __name__ == "__main__":
    main()
