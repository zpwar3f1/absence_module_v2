"""Live Telegram bot runner.

Runs the orchestrator against the real Telegram API while keeping
Slack / Gmail / Sheets in DRY_RUN mode. You message the bot from
Telegram and get real replies; Slack DMs and Gmail drafts are written
to disk under data/runtime/ so you can inspect what would have been sent.

Setup (one-time, ~2 minutes):

  1. In Telegram, search for `@BotFather`, send `/newbot`. Follow the
     prompts; it gives you a bot token like `1234567890:AAEx...`.
  2. Set the token as an environment variable:
        PowerShell:  $env:TELEGRAM_BOT_TOKEN = "1234567890:AAEx..."
        cmd:         set TELEGRAM_BOT_TOKEN=1234567890:AAEx...
        bash:        export TELEGRAM_BOT_TOKEN="1234567890:AAEx..."
  3. Search for your new bot in Telegram, hit Start, send any message.

Then run this script:

    python scripts/run_bot.py

Press Ctrl+C to stop.
"""
from __future__ import annotations

import os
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


def main() -> int:
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        print("ERROR: TELEGRAM_BOT_TOKEN is not set.")
        print()
        print("Set it first:")
        print("  PowerShell:  $env:TELEGRAM_BOT_TOKEN = \"<your-token>\"")
        print("  cmd:         set TELEGRAM_BOT_TOKEN=<your-token>")
        print("  bash:        export TELEGRAM_BOT_TOKEN=<your-token>")
        print()
        print("Get a token from @BotFather in Telegram (/newbot).")
        return 1

    if not (SEED_DIR / "teachers.csv").exists():
        print("Seed data missing. Run `python scripts/seed_data.py` first.")
        return 1

    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)

    store = CSVDataStore(seed_dir=SEED_DIR, runtime_dir=RUNTIME_DIR)
    gmail = GmailNotifier(
        mode="draft",
        dry_run=True,                     # not wired live yet
        log_dir=RUNTIME_DIR / "gmail",
        from_address="ops@school.example.com",
    )
    slack = SlackNotifier(
        dry_run=True,                     # not wired live yet
        log_dir=RUNTIME_DIR / "slack",
    )
    telegram = TelegramChatSurface(
        bot_token=token,
        dry_run=False,                    # LIVE — actually hits Telegram API
        log_dir=RUNTIME_DIR / "telegram",
    )
    parser = MockIntentParser()
    workflow = AbsenceWorkflow(
        store=store,
        notifier=gmail,
        instructor_notifier=slack,
    )
    convo_store = ConversationStore(RUNTIME_DIR / "conversations.json")
    orchestrator = Orchestrator(
        chat=telegram,
        parser=parser,
        workflow=workflow,
        state_store=convo_store,
        today=date.today(),
    )

    teacher_names = [t.name for t in store.list_teachers()]
    print("=" * 60)
    print("EduSchedule bot — live on Telegram")
    print("=" * 60)
    print(f"Bot token:          {token[:8]}...{token[-4:]}")
    print(f"Today:              {date.today():%A, %b %d %Y}")
    print(f"Teachers on roster: {', '.join(teacher_names)}")
    print()
    print("Try messages like:")
    print(f"  '{teacher_names[2]} needs a day off on Tuesday'")
    print(f"  '{teacher_names[0]} is sick tomorrow'")
    print("  'yes' / 'no' to confirm or cancel a proposal")
    print()
    print("Slack DMs and Gmail drafts are logged to data/runtime/ (dry-run).")
    print("Sheet updates write to data/runtime/sessions_overrides.csv.")
    print()
    print("Press Ctrl+C to stop.")
    print("-" * 60)

    try:
        while True:
            n = orchestrator.step()  # blocks up to 30s on Telegram long-poll
            if n:
                print(f"[runner] handled {n} message(s)")
    except KeyboardInterrupt:
        print("\nStopped.")
        return 0


if __name__ == "__main__":
    sys.exit(main())
