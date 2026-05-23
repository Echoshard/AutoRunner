@echo off
cd /d "%~dp0"
echo ===================================================
echo           AUTORUNNER COMPILER SCRIPT
echo ===================================================
echo.

echo [1/4] Preparing Python environment...
if exist .venv goto :venv_exists

echo [1/4] Virtual environment (.venv) not found. Creating a new one...
python -m venv .venv
if errorlevel 1 goto :venv_fail

echo [1/4] Upgrading pip inside virtual environment...
.venv\Scripts\python.exe -m pip install --upgrade pip
if errorlevel 1 goto :venv_fail

:venv_exists
echo [1/4] Installing project requirements in .venv...
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto :prepare_fail
echo SUCCESS: Python environment ready.
echo.

:: Step 2: Generate dynamic brand icon file (autorunner.ico) using Pillow in .venv
echo [2/4] Generating Windows application icon file (autorunner.ico)...
.venv\Scripts\python.exe -c "from PIL import Image; from autorunner import AutoRunnerApp; app = AutoRunnerApp(); app.idle_image.save('autorunner.ico', format='ICO', sizes=[(16, 16), (32, 32), (48, 48), (64, 64)])"
if errorlevel 1 goto :icon_fail
echo SUCCESS: Saved application icon asset as autorunner.ico
echo.

:: Step 3: Install PyInstaller inside the virtual environment
echo [3/4] Checking and installing PyInstaller in .venv...
.venv\Scripts\python.exe -m pip install pyinstaller
if errorlevel 1 goto :pyinst_fail
echo SUCCESS: PyInstaller ready.
echo.

:: Step 4: Compile autorunner.py to a single windowless executable using PyInstaller
echo [4/4] Compiling autorunner.py to a standalone windowless executable...
.venv\Scripts\pyinstaller --onefile --noconsole --icon=autorunner.ico autorunner.py
if errorlevel 1 goto :compile_fail
echo.

:: Clean up temporary build artifacts and copy the EXE to root folder
echo [Post-Build] Cleaning up temporary build folders and files...
if exist dist\autorunner.exe (
    copy /y dist\autorunner.exe autorunner.exe >nul
    echo SUCCESS: Standalone executable created at: "%~dp0autorunner.exe"
)

:: Remove temporary PyInstaller build directories and files
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
if exist autorunner.spec del /q autorunner.spec

echo.
echo ===================================================
echo           BUILD COMPLETED SUCCESSFULLY!
echo ===================================================
echo You can now launch: "%~dp0autorunner.exe" directly!
echo.
pause
exit /b 0

:venv_fail
echo ERROR: Failed to create or prepare virtual environment! Make sure Python is in your PATH.
pause
exit /b 1

:prepare_fail
echo ERROR: Python environment preparation failed!
pause
exit /b 1

:icon_fail
echo ERROR: Dynamic icon generation failed!
pause
exit /b 1

:pyinst_fail
echo ERROR: PyInstaller installation failed!
pause
exit /b 1

:compile_fail
echo ERROR: PyInstaller compilation failed!
pause
exit /b 1
