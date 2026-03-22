if (Test-Path ".env") {
    Write-Host ".env already exists" -ForegroundColor Yellow
} else {
    Write-Host "Create .env in the project root and edit it directly." -ForegroundColor Yellow
}

Write-Host "Edit .env directly for DB and AI settings, then run 'npm run start'." -ForegroundColor Cyan
