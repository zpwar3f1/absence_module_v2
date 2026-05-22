# Absence Module v2 — Conversational Gateway

Phase 1 of the teacher-absence engine. **Apps Script is abandoned.** This module is a pure-Python service that handles teacher-absence events from a free-form chat message all the way through to substitute assignment, sheet updates, instructor DMs, and parent emails — with a human approval gate.

## What it does

You message the bot on Telegram:

> *Sarah needs a day off on June 2 — feeling unwell*

The bot:

1. Parses your message into a structured intent (teacher, date, reason).
2. Finds every session that teacher leads on that day.
3. Runs G1–G5 substitute matching against the roster.
4. Proposes a plan and waits for your `yes`.

You confirm:

> *yes*

The bot then, in one pass:

- Reassigns the affected session(s) in the data layer (Sheets in production; CSV in the demo).
- Sends a Slack DM to the substitute instructor with the assignment details.
- Drafts personalized emails to every enrolled student / parent through Gmail.
- Logs an audit trail (absence record + substitute attempts).
- Reports back in Telegram with the full execution summary.

If you say `no`, nothing is written.

## Architecture

The engine never talks to a platform directly. Three connector Protocols are the only contact surface:

| Connector | Engine asks for | Mock impl (ships) | Production impl (ships) |
| --- | --- | --- | --- |
| `DataStore` | teachers, classes, sessions, absences | `CSVDataStore` | `SheetsDataStore` (stub, see file) |
| `Notifier` (students) | "draft an email" | `DraftOnlyNotifier`, `ConsoleNotifier` | `GmailNotifier` (live + dry-run modes) |
| `Notifier` (instructors) | "DM the substitute" | (same Console) | `SlackNotifier` (live + dry-run modes) |
| `ChatSurface` | inbound ops msgs / outbound replies | `InMemoryChatSurface` | `TelegramChatSurface` (live + dry-run modes) |

Above the connectors:

- `nlu/` — intent parser. `MockIntentParser` is offline-safe (regex-based). `ClaudeIntentParser` calls the Anthropic SDK with a structured-output prompt. Same interface — flip one line to swap.
- `engine/matching.py` — G1–G5 substitute strategies.
- `engine/workflow.py` — orchestrates report → match → assign → notify.
- `orchestrator.py` — conversation state machine. Routes messages by intent and remembers pending proposals per chat thread.
- `api.py` — FastAPI HTTP gateway over the workflow.

## Layout

```
src/absence_gateway/
  models.py              # Teacher, Student, Class, Session, Absence, ...
  connectors/
    base.py              # Protocols: DataStore, Notifier, ChatSurface
    csv_datastore.py     # CSV-backed DataStore (mock data)
    sheets_datastore.py  # Google Sheets stub (production wiring)
    console_notifier.py  # Stdout Notifier (tests + demo console)
    draft_notifier.py    # On-disk JSON drafts
    gmail_notifier.py    # Gmail Drafts / send (real + dry-run)
    slack_notifier.py    # Slack DMs (real + dry-run)
    memory_chat.py       # In-memory ChatSurface (tests)
    telegram_chat.py     # Telegram long-poll (real + dry-run)
  nlu/
    intent.py            # Intent, IntentKind
    base.py              # IntentParser Protocol
    mock_parser.py       # Offline heuristic parser
    claude_parser.py     # Claude API parser (drop-in swap)
  engine/
    matching.py          # G1-G5 strategies + orchestrator
    workflow.py          # report / match / assign / notify
  orchestrator.py        # Conversation state machine
  api.py                 # FastAPI HTTP surface

scripts/
  seed_data.py           # Build the 48-row roster (+ 32 derived sessions)
  demo.py                # End-to-end engine demo (no chat surface)
  http_smoke.py          # In-process HTTP test through FastAPI
  conversation_demo.py   # Full chat-driven demo: 3 scenarios (HEADLINE DEMO)

data/
  seed/                  # Read-only roster CSVs
  runtime/               # Mutable state — absences.jsonl, drafts, etc.

tests/
  test_matching.py       # G1-G5 unit checks
  test_workflow.py       # Engine lifecycle
  test_nlu.py            # Intent parsing
  test_orchestrator.py   # Conversation flow
```

## Quick start (one click)

- **Windows**: double-click `start.bat`
- **Mac / Linux**: `chmod +x start.sh && ./start.sh`

The script creates a virtual env, installs deps, generates mock data, and runs the conversation demo end-to-end. First run takes ~30s; subsequent runs are instant.

## Manual run

```powershell
python -m pip install -r requirements.txt
python scripts\seed_data.py
python scripts\conversation_demo.py     # the headline demo
python scripts\demo.py                  # engine-only demo
python scripts\http_smoke.py            # HTTP gateway smoke test
python -m pytest tests -q               # 17 tests
uvicorn absence_gateway.api:app --reload # live HTTP server
```

## Going live

Every connector has live wiring already shaped. Flip three switches:

1. **Telegram** — replace `dry_run=True` with `dry_run=False`, set `bot_token` from `@BotFather`. `receive()` then long-polls Telegram; `reply()` posts via `sendMessage`.
2. **Slack** — set `dry_run=False`, provide a Slack bot token with `chat:write` and `im:write` scopes. `notify()` posts via `chat.postMessage`.
3. **Gmail** — set `dry_run=False`, provide a Google OAuth credentials path. `mode="draft"` (recommended) writes drafts; `mode="send"` sends directly.
4. **Sheets** — swap `CSVDataStore` for `SheetsDataStore(spreadsheet_id=..., credentials_path=...)`. The interface is identical; the engine doesn't change.
5. **NLU** — swap `MockIntentParser` for `ClaudeIntentParser(api_key=..., model="claude-sonnet-4-6")`.

The engine, the orchestrator, and the HTTP layer don't see any of this.

## G1–G5 substitute matching

Strategies run in order until one returns a proposal:

| | Strategy | When it fires |
| --- | --- | --- |
| **G1** | Direct match | A teacher with the class's subject as a *primary* is free in the window. |
| **G2** | Cross-qualified | A teacher who has *taught* the subject (not primary) is free. |
| **G3** | Swap | A primary-subject teacher is busy then but could be swapped — propose pair, require ops confirmation. |
| **G4** | Reschedule | Move the session to the original teacher's next available window within 7 days. |
| **G5** | Escalate | Cancel + credit, notify ops manually. |

> Current logic in `engine/matching.py` is a reasonable interpretation marked with `# spec:` and `# TODO: align with HANDOFF.md` — slot in the authoritative spec when ready.

## Status

- Engine + connector Protocols + 7 connector impls: built
- Conversation orchestrator with persistent state: built
- Telegram-shaped NLU (mock + Claude variants): built
- FastAPI HTTP surface: built
- 48-row mock dataset + 32 derived sessions: built
- 17 tests passing
- Three-scenario conversation demo (happy path, rejection, unknown teacher): runs end-to-end

What's not yet built — and is the obvious next set of work:

- Live `SheetsDataStore` (gspread wiring)
- Live `GmailNotifier` OAuth setup
- Production Telegram deployment (long-poll loop in a process or webhook handler)
- "Modify substitute" interactive flow ("use someone else" mid-proposal)
- Real G1–G5 spec from HANDOFF.md replacing the placeholder logic
