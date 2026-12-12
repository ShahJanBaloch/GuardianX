@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo ERROR: Virtual environment not found. Run the installation steps in docs\STARTUP_GUIDE.md.
    pause
    exit /b 1
)
if not exist ".env" (
    echo ERROR: .env not found. Copy .env.example to .env and configure it locally.
    pause
    exit /b 1
)

echo Starting GUARDIAN-X on the configured loopback address...
echo Dashboard: open the loopback address printed in the backend window.
echo Close this window only after using STOP_GUARDIAN_X.bat.
start "GUARDIAN-X Backend" cmd /k ""%~dp0.venv\Scripts\python.exe" "%~dp0scripts\run_server.py""
exit /b 0
