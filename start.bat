@echo off
cd /d "%~dp0"
echo Starting PDF RAG & Extractor (Local Offline Mode)...
start "" "http://127.0.0.1:8000"
.venv\Scripts\uvicorn.exe app:app --host 127.0.0.1 --port 8000
