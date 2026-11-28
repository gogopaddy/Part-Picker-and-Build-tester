@echo off
cd /d "%~dp0"

if not exist "venv" (
    echo Setting up Python environment...
    python -m venv venv
    venv\Scripts\pip install --upgrade pip
    venv\Scripts\pip install -r requirements.txt
)

start "" venv\Scripts\pythonw.exe app.py
