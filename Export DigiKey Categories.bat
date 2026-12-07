@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Project Python environment not found.
    echo This helper must be run from the project folder.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" "export_digikey_categories.py"
echo.
pause
