#!/usr/bin/env bash
set -e

cd "$(dirname "$0")"

echo "============================================================"
echo " EduSchedule - one-click demo"
echo "============================================================"

# 1. Check Python
if ! command -v python3 >/dev/null 2>&1; then
    echo
    echo "Python 3 is not installed."
    echo "  macOS:  brew install python3"
    echo "  Ubuntu: sudo apt install python3 python3-venv python3-pip"
    echo "  Or:     https://www.python.org/downloads/"
    exit 1
fi

# 2. Create venv if missing
if [ ! -d .venv ]; then
    echo
    echo "Creating virtual environment in .venv ..."
    python3 -m venv .venv
fi

# 3. Activate
# shellcheck disable=SC1091
source .venv/bin/activate

# 4. Install deps
echo
echo "Installing dependencies (first run only) ..."
python -m pip install --quiet --upgrade pip
python -m pip install --quiet -r requirements.txt

# 5. Seed data
echo
echo "Generating mock dataset ..."
python scripts/seed_data.py

# 6. Run demo
echo
echo "============================================================"
echo " Running conversation demo (3 scenarios)"
echo "============================================================"
python scripts/conversation_demo.py

echo
echo "============================================================"
echo " Demo finished. Artifacts under data/runtime/"
echo "============================================================"
