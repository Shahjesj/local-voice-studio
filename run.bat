@echo off
REM Local Voice Studio — one-command launcher (Windows)
cd /d %~dp0
if not exist .venv (
  python -m venv .venv
)
.venv\Scripts\pip install -q -r requirements.txt
.venv\Scripts\python -m voice_studio %*
