# Starts the accelerator in dev mode on Windows (PowerShell).
# Backend: http://localhost:8000  |  UI: http://localhost:5173
$root = Split-Path -Parent $MyInvocation.MyCommand.Path

Push-Location "$root\backend"
if (-not (Test-Path ".venv")) { python -m venv .venv }
& .\.venv\Scripts\python.exe -m pip install -q -r requirements-dev.txt
Start-Process -FilePath ".\.venv\Scripts\python.exe" -ArgumentList "-m uvicorn app.main:app --reload --port 8000" -WorkingDirectory "$root\backend"
Pop-Location

Push-Location "$root\frontend"
if (-not (Test-Path "node_modules")) { npm install }
npm run dev
Pop-Location
