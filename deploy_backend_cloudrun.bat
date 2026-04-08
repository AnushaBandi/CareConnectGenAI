@echo off
echo ========================================
echo Deploying CareConnect WebSocket Backend to Cloud Run
echo ========================================
echo.

set GCLOUD="C:\Users\prudh\AppData\Local\Google\Cloud SDK\google-cloud-sdk\bin\gcloud.cmd"
set PROJECT_ID=careconnectgenai
set REGION=us-central1
set SERVICE_NAME=careconnect-backend
set IMAGE_NAME=gcr.io/%PROJECT_ID%/careconnect-backend

echo Step 1: Building and pushing Docker image...
cd /d "%~dp0CareConnect-Backend"
%GCLOUD% builds submit --tag %IMAGE_NAME% --project=%PROJECT_ID%

if %ERRORLEVEL% NEQ 0 (
    echo Build failed!
    pause
    exit /b 1
)

echo.
echo Step 2: Deploying to Cloud Run...
%GCLOUD% run deploy %SERVICE_NAME% ^
    --image %IMAGE_NAME% ^
    --platform managed ^
    --region %REGION% ^
    --allow-unauthenticated ^
    --set-env-vars GOOGLE_CLOUD_PROJECT=%PROJECT_ID%,GOOGLE_CLOUD_LOCATION=%REGION%,GOOGLE_GENAI_USE_VERTEXAI=true,SKIP_TOKEN_VERIFY=false,DATABASE_URL=,ALLOYDB_INSTANCE_URI=projects/careconnectgenai/locations/us-central1/clusters/careconnect-cluster/instances/careconnect-primary,ALLOYDB_DB_NAME=postgres,ALLOYDB_DB_USER=postgres,ALLOYDB_ENABLE_IAM_AUTH=false ^
    --set-secrets ALLOYDB_DB_PASSWORD=ALLOYDB_DB_PASSWORD:latest ^
    --project=%PROJECT_ID% ^
    --timeout=300 ^
    --memory=2Gi ^
    --cpu=2 ^
    --max-instances=10

if %ERRORLEVEL% NEQ 0 (
    echo Deployment failed!
    pause
    exit /b 1
)

echo.
echo ========================================
echo Deployment successful!
echo.
echo Getting service URL...
for /f "delims=" %%i in ('%GCLOUD% run services describe %SERVICE_NAME% --project=%PROJECT_ID% --region=%REGION% --format="value(status.url)"') do set SERVICE_URL=%%i

echo.
echo Backend URL: %SERVICE_URL%
echo WebSocket URL: %SERVICE_URL:https://=wss://}
echo.
echo Update your Flutter app with:
echo flutter run -d YOUR_DEVICE --dart-define=CARECONNECT_WS_BASE=%SERVICE_URL:https://=wss://}
echo ========================================
pause
