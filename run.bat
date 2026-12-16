@echo off
setlocal
cd /d "%~dp0"

if not exist ".env" (
    copy /Y ".env.example" ".env" >nul
    echo Created .env from .env.example. Add your GEMINI_API_KEY in Settings or .env.
)

set "PY_EXE=python"
if exist ".venv\Scripts\python.exe" (
    set "PY_EXE=.venv\Scripts\python.exe"
)

if not exist "frontend\dist\index.html" (
    echo frontend\dist not found. Building frontend UI...
    pushd frontend
    call npm install && call npm run build
    popd
)

echo Starting UCC Drawing Intelligence at http://127.0.0.1:8000 ...
start "" http://127.0.0.1:8000
"%PY_EXE%" -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
