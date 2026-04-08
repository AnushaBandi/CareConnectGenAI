$PROJECT_ID = "careconnectgenai"
$REGION = "us-central1"

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "Checking CareConnect Cloud Services" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""

# Check Backend
Write-Host "1. Backend WebSocket Service:" -ForegroundColor Yellow
$BACKEND_URL = gcloud run services describe careconnect-backend --region=$REGION --project=$PROJECT_ID --format="value(status.url)" 2>$null
if ($BACKEND_URL) {
    Write-Host "   URL: $BACKEND_URL" -ForegroundColor Green
    Write-Host "   WebSocket: $($BACKEND_URL -replace 'https://','wss://')" -ForegroundColor Green
} else {
    Write-Host "   Not deployed" -ForegroundColor Red
}
Write-Host ""

# Check MCP Server
Write-Host "2. MCP Server:" -ForegroundColor Yellow
$MCP_URL = gcloud run services describe careconnect-mcp-server --region=$REGION --project=$PROJECT_ID --format="value(status.url)" 2>$null
if ($MCP_URL) {
    Write-Host "   URL: $MCP_URL/mcp" -ForegroundColor Green
} else {
    Write-Host "   Not deployed" -ForegroundColor Red
}
Write-Host ""

# Check ADK UI
Write-Host "3. ADK UI:" -ForegroundColor Yellow
$ADK_URL = gcloud run services describe careconnect-adk-ui --region=$REGION --project=$PROJECT_ID --format="value(status.url)" 2>$null
if ($ADK_URL) {
    Write-Host "   URL: $ADK_URL" -ForegroundColor Green
    Write-Host "   Dev UI: $ADK_URL/dev-ui/" -ForegroundColor Green
} else {
    Write-Host "   Not deployed" -ForegroundColor Red
}
Write-Host ""

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "Summary" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
Write-Host "Backend (WebSocket): $($BACKEND_URL -replace 'https://','wss://')" -ForegroundColor White
Write-Host "MCP Server: $MCP_URL/mcp" -ForegroundColor White
Write-Host "ADK UI: $ADK_URL" -ForegroundColor White
Write-Host ""
Write-Host "Use this for Flutter app:" -ForegroundColor Yellow
Write-Host "flutter run -d RZCW7044REB --dart-define=CARECONNECT_WS_BASE=$($BACKEND_URL -replace 'https://','wss://')" -ForegroundColor Cyan
