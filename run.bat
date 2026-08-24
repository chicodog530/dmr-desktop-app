@echo off
cd /d "%~dp0"
:: Kill any background orphaned instances before starting
taskkill /f /im pythonw.exe >nul 2>&1
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" app.py
) else (
    start "" pythonw app.py
)
