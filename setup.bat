@echo off
setlocal
cd /d "%~dp0"

echo === UCC Drawing Intelligence - First Time Setup (Windows) ===

where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python 3.11+ not found on PATH. Install Python from https://www.python.org/
    pause
    exit /b 1
)

where node >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Node.js 18+ not found on PATH. Install Node.js from https://nodejs.org/
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo Creating Python virtual environment in .venv ...
    python -m venv .venv
    if errorlevel 1 exit /b 1
)

echo Upgrading pip and installing Python dependencies ...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 exit /b 1

echo Installing frontend npm dependencies and building UI bundle ...
pushd frontend
call npm install
if errorlevel 1 (
    popd
    exit /b 1
)
call npm run build
if errorlevel 1 (
    popd
    exit /b 1
)
popd

if not exist ".env" (
    copy /Y ".env.example" ".env" >nul
    echo Created .env from .env.example.
    echo IMPORTANT: Add your GEMINI_API_KEY in .env ^(or inside the Settings page after launch^).
)

echo.
echo Setup complete! Run "run.bat" to start the application.
pause
