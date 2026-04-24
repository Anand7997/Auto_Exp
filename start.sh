#!/bin/bash
# Usage:
#   ./start.sh               - Start frontend + backend
#   ./start.sh --with-allure - Start frontend + backend + Allure server on port 8888

echo "QA-talyst Automation Platform"
echo "=============================="
echo ""
echo "  Frontend  : http://localhost:8081"
echo "  Backend   : http://localhost:5000"
echo ""

# Check prerequisites
if ! command -v node &> /dev/null; then
    echo "ERROR: Node.js is not installed. Please install Node.js first."
    exit 1
fi

if ! command -v python &> /dev/null && ! command -v python3 &> /dev/null; then
    echo "ERROR: Python is not installed. Please install Python first."
    exit 1
fi

# Install frontend dependencies if missing
if [ ! -d "node_modules" ]; then
    echo "Installing frontend dependencies..."
    npm run setup
fi

# Start Allure server if requested
if [ "$1" = "--with-allure" ]; then
    echo "Starting Allure server on port 8888..."
    if [ ! -d "allure-results-new" ]; then
        echo "WARNING: allure-results-new directory not found. Run a test first."
    else
        allure serve allure-results-new --port 8888 --host 127.0.0.1 &
        echo "  Allure     : http://127.0.0.1:8888"
    fi
    echo ""
fi

echo "Starting..."
npm start
