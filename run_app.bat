@echo off
echo ========================================
echo CareConnect Flutter App Launcher
echo ========================================
echo.
echo Checking ADB connection...
adb devices -l
echo.
set /p DEVICE_ID="Enter your device ID (or press Enter for first device): "
if "%DEVICE_ID%"=="" (
    for /f "tokens=1" %%i in ('adb devices ^| findstr /v "List"') do (
        set DEVICE_ID=%%i
        goto :found
    )
)
:found
echo.
echo Using device: %DEVICE_ID%
echo Backend URL: ws://192.168.0.35:8081
echo.
cd /d "%~dp0careconnect_app"
flutter pub get
flutter run -d %DEVICE_ID% --dart-define=CARECONNECT_WS_BASE=ws://192.168.0.35:8081
