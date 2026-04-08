@echo off
cd /d "%~dp0CareConnect-Backend"
if not exist "venv\Scripts\python.exe" (
    echo Creating virtual environment...
    python -m venv venv
)
echo Installing dependencies...
venv\Scripts\python.exe -m pip install --upgrade pip --quiet
venv\Scripts\python.exe -m pip install -r requirements.txt --quiet
echo.
echo ========================================
echo Starting CareConnect Backend on port 8081
echo Backend URL: ws://192.168.0.35:8081
echo ========================================
echo.
venv\Scripts\python.exe main.py
