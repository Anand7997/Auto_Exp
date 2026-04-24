@echo off
REM Usage:
REM   start.bat               - Start frontend + backend
REM   start.bat --with-allure - Start frontend + backend + Allure server on port 8888

echo QA-talyst Automation Platform
echo ==============================
echo.
echo   Frontend  : http://localhost:8081
echo   Backend   : http://localhost:5000
echo.

REM Check prerequisites
node --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Node.js is not installed. Please install Node.js first.
    pause
    exit /b 1
)

python --version >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python is not installed. Please install Python first.
    pause
    exit /b 1
)

REM Install frontend dependencies if missing
if not exist "node_modules" (
    echo Installing frontend dependencies...
    npm run setup
)

REM Start Allure server if requested
if /i "%1"=="--with-allure" (
    echo Starting Allure server on port 8888...
    if not exist "allure-results-new" (
        echo WARNING: allure-results-new directory not found. Run a test first.
    ) else (
        start "Allure Server" cmd /c "allure serve allure-results-new --port 8888 --host 127.0.0.1"
        echo   Allure     : http://127.0.0.1:8888
    )
    echo.
)

echo Starting...
npm start

pause
