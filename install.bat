@echo off
setlocal enabledelayedexpansion

title DMR Transceiver - Windows Setup Installer
echo ============================================================
echo   DMR Transceiver Desktop App - Windows Setup Installer
echo ============================================================
echo.

:: 1. Check Python installation
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Python is not installed or not in PATH!
    echo Please install Python 3.9 or higher from https://www.python.org/
    echo Make sure to check "Add Python to PATH" during installation.
    echo.
    pause
    exit /b 1
)

echo [OK] Python detected:
python --version

:: 2. Create Python Virtual Environment (.venv)
echo.
echo [1/4] Creating Python Virtual Environment (.venv)...
if not exist ".venv" (
    python -m venv .venv
    echo [OK] Virtual environment created successfully.
) else (
    echo [OK] Existing virtual environment found.
)

:: 3. Upgrade pip and install dependencies
echo.
echo [2/4] Installing required Python dependencies...
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip --quiet
pip install -r requirements.txt --quiet
if %errorlevel% neq 0 (
    echo [ERROR] Failed to install Python dependencies. Please check your internet connection.
    pause
    exit /b 1
)
echo [OK] All dependencies installed successfully.

:: 4. Create run.bat Launcher
echo.
echo [3/4] Creating silent launcher (run.bat)...
(
    echo @echo off
    echo cd /d "%%~dp0"
    echo start "" ".venv\Scripts\pythonw.exe" app.py
) > run.bat
echo [OK] run.bat created.

:: 5. Create Desktop Shortcut Prompt
echo.
echo [4/4] Desktop Shortcut Option
set /p CREATE_SHORTCUT="Would you like to create a Desktop Shortcut? [Y/n]: "
if /i "%CREATE_SHORTCUT%"=="n" (
    echo [INFO] Skipped Desktop Shortcut creation.
) else (
    set "TARGET_PATH=%CD%\run.bat"
    set "SHORTCUT_PATH=%USERPROFILE%\Desktop\DMR Transceiver.lnk"
    
    :: VBScript to create shortcut with icon
    powershell -Command "$s=(New-Object -COM WScript.Shell).CreateShortcut('%SHORTCUT_PATH%'); $s.TargetPath='%CD%\run.bat'; $s.WorkingDirectory='%CD%'; $s.Description='DMR Desktop Transceiver'; $s.Save()" >nul 2>&1
    
    echo [OK] Desktop Shortcut "DMR Transceiver" created on your Windows Desktop!
)

echo.
echo ============================================================
echo   Installation Completed Successfully!
echo ============================================================
echo.
echo You can now launch the application by:
echo   1. Double-clicking the "DMR Transceiver" icon on your Desktop
echo   2. Or running "run.bat" in this folder
echo.
pause
