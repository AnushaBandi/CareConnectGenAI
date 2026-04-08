@echo off
set GCLOUD="C:\Users\prudh\AppData\Local\Google\Cloud SDK\google-cloud-sdk\bin\gcloud.cmd"
set PROJECT_ID=careconnectgenai

echo Creating AlloyDB password secret...
set /p DB_PASSWORD="Enter AlloyDB password: "
echo %DB_PASSWORD% > temp_password.txt
%GCLOUD% secrets create ALLOYDB_DB_PASSWORD --data-file=temp_password.txt --project=%PROJECT_ID% --replication-policy=automatic
del temp_password.txt

echo.
echo Secret created successfully!
pause
