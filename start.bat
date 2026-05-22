@echo off
setlocal
cd /d "%~dp0"

echo ============================================================
echo  EduSchedule - one-click demo
echo ============================================================

REM 1. Check Python is installed and on PATH
where python >nul 2>nul
if errorlevel 1 (
    echo.
    echo Python is not installed or not on PATH.
    echo.
    echo Install Python 3.10+ from https://www.python.org/downloads/
    echo During install: CHECK "Add Python to PATH".
    echo Then close this window and double-click start.bat again.
    echo.
    pause
    exit /b 1
)

REM 2. Create venv if missing
if not exist .venv (
    echo.
    echo Creating virtual environment in .venv ...
    python -m venv .venv
    if errorlevel 1 (
        echo Failed to create venv. Check Python install.
        pause
        exit /b 1
    )
)

REM 3. Activate venv
call ".venv\Scripts\activate.bat"

REM 4. Install dependencies (quiet — only prints on error)
echo.
echo Installing dependencies (first run only) ...
python -m pip install --quiet --upgrade pip
python -m pip install --quiet -r requirements.txt
if errorlevel 1 (
    echo pip install failed. Re-run for details.
    pause
    exit /b 1
)

REM 5. Generate mock data
echo.
echo Generating mock dataset ...
python scripts\seed_data.py

REM 6. Run the demo
echo.
echo ============================================================
echo  Running conversation demo (3 scenarios)
echo ============================================================
python scripts\conversation_demo.py

echo.
echo ============================================================
echo  Demo finished. Artifacts under data\runtime\
echo ============================================================
pause
