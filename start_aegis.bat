@echo off
echo Starting Aegis Engine...
start "Aegis Backend" cmd /k "cd /d %~dp0backend && .\venv\Scripts\activate && uvicorn app.main:app --reload --port 8000"
start "Aegis Frontend" cmd /k "cd /d %~dp0frontend && npm run dev"
echo Both servers launched! Open http://localhost:5173 in your browser.
