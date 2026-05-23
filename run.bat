@echo off
cd /d "%~dp0"

:: Check if dependencies are already installed globally
python -c "import pynput, pystray, PIL" >nul 2>&1
if %errorlevel% neq 0 (
    echo [AutoRunner] Missing dependencies. Installing globally via pip...
    python -m pip install -r requirements.txt
    if %errorlevel% neq 0 (
        echo [AutoRunner] Error installing dependencies! Please run command prompt as Administrator.
        pause
        exit /b
    )
)

:: Launch the application
start "" python "%~dp0autorunner.py"
echo [AutoRunner] Launched successfully!
echo Check your system tray (bottom-right of your screen) for the AutoRunner icon.
echo This window will close automatically in 5 seconds...
timeout /t 5 >nul
