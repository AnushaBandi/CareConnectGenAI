@echo off
echo ========================================
echo Launching CareConnect App
echo Backend: wss://careconnect-backend-914880672983.us-central1.run.app
echo ========================================
echo.
cd /d "%~dp0careconnect_app"
flutter run -d RZCW7044REB --dart-define=CARECONNECT_WS_BASE=wss://careconnect-backend-914880672983.us-central1.run.app
