"""Conversation orchestrator.

Ties together:
  - a `ChatSurface` (Telegram / Slack / in-memory)
  - an `IntentParser` (Claude / mock)
  - the `AbsenceWorkflow` (engine)

Maintains per-conversation state so a "yes" message can be matched against
the prior proposal that the bot sent in the same chat.

State machine:

    IDLE
      |  (user reports an absence)
      v
    PROPOSING -----------> CANCELLED
      |  (user confirms)        ^
      v                         |
    EXECUTING                   |
      |                         |
      v                         |
    DONE ------- IDLE  <--------+
"""
from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from pathlib import Path
from typing import Optional

from .connectors.base import ChatSurface, Notifier
from .engine.workflow import AbsenceWorkflow
from .models import (
    AbsenceStatus,
    MatchProposal,
    MatchStrategy,
)
from .nlu.base import IntentParser
from .nlu.intent import Intent, IntentKind


# --- State -----------------------------------------------------------------
class ConversationState(str, Enum):
    IDLE = "idle"
    PROPOSING = "proposing"
    EXECUTING = "executing"
    DONE = "done"


@dataclass
class PendingPlan:
    """A plan the bot has proposed to the user, awaiting confirmation."""
    plan_id: str
    teacher_id: str
    teacher_name: str
    absent_date: str  # ISO
    items: list[dict] = field(default_factory=list)
    # Each item: { "session_id", "class_name", "starts_at", "proposal": MatchProposal-as-dict }


@dataclass
class ConvoRecord:
    conversation_id: str
    state: ConversationState = ConversationState.IDLE
    pending: Optional[PendingPlan] = None
    last_absence_ids: list[str] = field(default_factory=list)


# --- State store -----------------------------------------------------------
class ConversationStore:
    """JSON-file backed conversation state. One record per chat_id."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._records: dict[str, ConvoRecord] = self._load()

    def _load(self) -> dict[str, ConvoRecord]:
        if not self.path.exists():
            return {}
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        out: dict[str, ConvoRecord] = {}
        for cid, r in raw.items():
            pending_raw = r.get("pending")
            pending = PendingPlan(**pending_raw) if pending_raw else None
            out[cid] = ConvoRecord(
                conversation_id=cid,
                state=ConversationState(r.get("state", "idle")),
                pending=pending,
                last_absence_ids=r.get("last_absence_ids", []),
            )
        return out

    def _save(self) -> None:
        raw = {}
        for cid, r in self._records.items():
            raw[cid] = {
                "state": r.state.value,
                "pending": (
                    {
                        "plan_id": r.pending.plan_id,
                        "teacher_id": r.pending.teacher_id,
                        "teacher_name": r.pending.teacher_name,
                        "absent_date": r.pending.absent_date,
                        "items": r.pending.items,
                    } if r.pending else None
                ),
                "last_absence_ids": r.last_absence_ids,
            }
        self.path.write_text(json.dumps(raw, indent=2), encoding="utf-8")

    def get(self, conversation_id: str) -> ConvoRecord:
        if conversation_id not in self._records:
            self._records[conversation_id] = ConvoRecord(conversation_id=conversation_id)
            self._save()
        return self._records[conversation_id]

    def update(self, record: ConvoRecord) -> None:
        self._records[record.conversation_id] = record
        self._save()


# --- Orchestrator ----------------------------------------------------------
class Orchestrator:
    def __init__(self, *,
                  chat: ChatSurface,
                  parser: IntentParser,
                  workflow: AbsenceWorkflow,
                  state_store: ConversationStore,
                  today: Optional[date] = None):
        self.chat = chat
        self.parser = parser
        self.workflow = workflow
        self.state = state_store
        self.today_override = today

    @property
    def today(self) -> date:
        return self.today_override or date.today()

    # --- Top-level event loop step ----------------------------------------
    def step(self) -> int:
        """Pull pending messages and process each. Returns the count handled."""
        messages = self.chat.receive()
        for msg in messages:
            self.handle_message(msg["conversation_id"], msg["text"])
        return len(messages)

    def handle_message(self, conversation_id: str, text: str) -> None:
        record = self.state.get(conversation_id)
        intent = self.parser.parse(text, today=self.today)

        if intent.kind == IntentKind.REPORT_ABSENCE:
            self._handle_report(record, intent)
        elif intent.kind == IntentKind.CONFIRM:
            self._handle_confirm(record)
        elif intent.kind in (IntentKind.REJECT, IntentKind.CANCEL):
            self._handle_reject(record)
        elif intent.kind == IntentKind.MODIFY_SUB:
            self._reply(conversation_id,
                         "Got it — handing back to the proposal screen. (Alternative-sub "
                         "picking is roadmapped: for now, say `no` and re-report the "
                         "absence with more detail.)")
        else:
            self._handle_unknown(record, intent)

        self.state.update(record)

    # --- Handlers ----------------------------------------------------------
    def _handle_report(self, record: ConvoRecord, intent: Intent) -> None:
        cid = record.conversation_id
        if not intent.teacher_name:
            self._reply(cid, "I caught an absence but couldn't find a teacher name. "
                              "Try: `Sarah needs a day off June 2`.")
            return
        if not intent.absent_date:
            self._reply(cid, f"Got it — {intent.teacher_name} is out. Which day? "
                              "e.g. `June 2` / `next Tuesday`.")
            return

        # Resolve teacher.
        candidates = self.workflow.find_teacher_by_name_hint(intent.teacher_name)
        if not candidates:
            self._reply(cid, f"I don't have a teacher matching '{intent.teacher_name}' on the roster.")
            return
        if len(candidates) > 1:
            names = ", ".join(
                self.workflow.store.get_teacher(tid).name for tid in candidates)  # type: ignore[union-attr]
            self._reply(cid, f"Multiple teachers match '{intent.teacher_name}': {names}. "
                              "Send a more specific name.")
            return

        teacher_id = candidates[0]
        teacher = self.workflow.store.get_teacher(teacher_id)
        assert teacher is not None

        # Find sessions that day.
        sessions = self.workflow.find_sessions_for_teacher_on(teacher_id, intent.absent_date)
        if not sessions:
            self._reply(cid, f"{teacher.name} has no sessions on "
                              f"{intent.absent_date:%A, %b %d}. Nothing to do.")
            return

        # Build proposals per session.
        items = []
        for session in sessions:
            cls = self.workflow.store.get_class(session.class_id)
            proposal = self._propose_for_session(session, teacher_id)
            items.append({
                "session_id": session.id,
                "class_name": cls.name if cls else session.class_id,
                "starts_at": session.starts_at.isoformat(),
                "ends_at": session.ends_at.isoformat(),
                "n_students": len(self.workflow.store.list_students_in_class(cls.id)) if cls else 0,
                "proposal": proposal.model_dump(mode="json"),
            })

        plan = PendingPlan(
            plan_id=f"plan_{uuid.uuid4().hex[:8]}",
            teacher_id=teacher_id,
            teacher_name=teacher.name,
            absent_date=intent.absent_date.isoformat(),
            items=items,
        )
        record.state = ConversationState.PROPOSING
        record.pending = plan

        self._reply(cid, self._render_proposal(plan, teacher.name, intent.absent_date,
                                                  intent.reason))

    def _propose_for_session(self, session, absent_teacher_id: str) -> MatchProposal:
        # Save -> match -> hold the proposal without persisting an Absence yet.
        # The Absence is created in `_handle_confirm` on user approval.
        from .engine import matching as _m
        cls = self.workflow.store.get_class(session.class_id)
        if cls is None:
            return _m.g5_escalate(session)
        return _m.propose_match(self.workflow.store, session, absent_teacher_id)

    def _handle_confirm(self, record: ConvoRecord) -> None:
        cid = record.conversation_id
        plan = record.pending
        if plan is None or record.state != ConversationState.PROPOSING:
            self._reply(cid, "No pending proposal to confirm. Report an absence first.")
            return

        self._reply(cid, "Confirmed. Executing now...")
        record.state = ConversationState.EXECUTING
        self.state.update(record)

        report_lines = [f"Plan {plan.plan_id} executed for {plan.teacher_name} on {plan.absent_date}:"]
        absence_ids: list[str] = []
        for item in plan.items:
            session_id = item["session_id"]
            class_name = item["class_name"]

            # 1. Create the Absence
            absence = self.workflow.report_absence(
                session_id=session_id,
                original_teacher_id=plan.teacher_id,
                reason=None,
            )

            # 2. Re-match at execute time — this re-derives against current
            #    state (so multi-session days don't double-book a candidate)
            #    AND writes the SubstituteAttempt to the audit trail.
            fresh_proposal = self.workflow.match(absence.id)
            self.workflow.assign(absence.id, fresh_proposal)

            # 3. Notify substitute (Slack) if we got one
            slack_id = self.workflow.notify_substitute(absence.id)

            # 4. Notify enrolled students / parents (Gmail)
            gmail_ids = self.workflow.notify_students(absence.id)

            absence_ids.append(absence.id)
            updated = self.workflow.store.get_absence(absence.id)
            assert updated is not None

            sub = (self.workflow.store.get_teacher(updated.assigned_substitute_id)
                    if updated.assigned_substitute_id else None)
            outcome = updated.status.value
            sub_label = sub.name if sub else (
                f"reschedule -> {updated.rescheduled_to:%a %b %d %I:%M %p}"
                if updated.rescheduled_to else "ops escalation")

            report_lines.append(
                f"  * {class_name} ({datetime.fromisoformat(item['starts_at']):%a %b %d %H:%M}): "
                f"{fresh_proposal.strategy.value} -> {sub_label}  "
                f"[absence={absence.id} status={outcome}]"
            )
            report_lines.append(
                f"      slack DM:  {slack_id or '(not sent - no substitute)'}"
            )
            report_lines.append(
                f"      gmail:     {len(gmail_ids)} draft(s) -> {item['n_students']} student(s)"
            )

        record.state = ConversationState.DONE
        record.pending = None
        record.last_absence_ids = absence_ids
        self._reply(cid, "\n".join(report_lines))
        # Reset back to idle for the next absence.
        record.state = ConversationState.IDLE

    def _handle_reject(self, record: ConvoRecord) -> None:
        cid = record.conversation_id
        if record.state != ConversationState.PROPOSING:
            self._reply(cid, "Nothing pending to cancel.")
            return
        record.state = ConversationState.IDLE
        record.pending = None
        self._reply(cid, "Cancelled. No changes made.")

    def _handle_unknown(self, record: ConvoRecord, intent: Intent) -> None:
        cid = record.conversation_id
        if record.state == ConversationState.PROPOSING:
            self._reply(cid, "I'm waiting on a yes/no for the previous proposal. "
                              "Say `yes` to execute or `no` to cancel.")
        else:
            self._reply(cid, "I didn't catch that. Try `Sarah needs a day off June 2` "
                              "or `list teachers`.")

    # --- Rendering ---------------------------------------------------------
    def _render_proposal(self, plan: PendingPlan, teacher_name: str,
                           absent_date: date, reason: Optional[str]) -> str:
        lines = [
            f"{teacher_name} is reported absent on {absent_date:%A, %b %d}"
            + (f" (reason: {reason})." if reason else "."),
            f"{len(plan.items)} session(s) affected:",
        ]
        for i, item in enumerate(plan.items, 1):
            starts = datetime.fromisoformat(item["starts_at"])
            proposal = item["proposal"]
            strategy = proposal["strategy"]
            cand = proposal.get("candidate_teacher_id")
            cand_name = ""
            if cand:
                t = self.workflow.store.get_teacher(cand)
                cand_name = t.name if t else cand
            lines.append(
                f"  {i}. {item['class_name']} @ {starts:%I:%M %p}  "
                f"({item['n_students']} student(s))"
            )
            if strategy.startswith("G1") or strategy.startswith("G2") or strategy.startswith("G3"):
                lines.append(f"     -> {strategy}: substitute = {cand_name}")
            elif strategy == "G4_reschedule":
                resched = proposal.get("reschedule_to")
                lines.append(f"     -> {strategy}: move session to {resched}")
            else:
                lines.append(f"     -> {strategy}: escalate to ops (cancel + credit)")
        lines += [
            "",
            "Reply `yes` to execute, `no` to cancel.",
        ]
        return "\n".join(lines)

    # --- IO ---------------------------------------------------------------
    def _reply(self, conversation_id: str, text: str) -> None:
        self.chat.reply(conversation_id=conversation_id, text=text)
