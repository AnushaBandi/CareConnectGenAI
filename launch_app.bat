@echo off
echo ========================================
echo Launching CareConnect App
echo Backend: wss://careconnect-backend-f56xt22nua-uc.a.run.app
echo ========================================
echo.
cd /d "%~dp0careconnect_app"
flutter run -d RZCW7044REB --dart-define=CARECONNECT_WS_BASE=wss://careconnect-backend-f56xt22nua-uc.a.run.app
