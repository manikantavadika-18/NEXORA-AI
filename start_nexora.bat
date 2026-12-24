@echo off
title NEXORA AI - Your Intelligent AI Companion
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Virtual environment not found at .venv\Scripts\python.exe
    echo Create it first: python -m venv .venv --system-site-packages
    echo Then install packages: .venv\Scripts\pip install -r requirements.txt
    pause
    exit /b 1
)

if not exist ".env" (
    echo [SETUP] .env file not found. Copying .env.example to .env...
    copy ".env.example" ".env" >nul
    echo Please add your GEMINI_API_KEY inside .env and re-run start_nexora.bat
    notepad ".env"
    exit /b 1
)

echo ==================================================
echo   NEXORA AI - Your Intelligent AI Companion
echo   THINK * LEARN * AUTOMATE
echo   URL: http://127.0.0.1:8000
echo ==================================================
echo Press Ctrl+C in this window to stop cleanly.
echo.
".venv\Scripts\python.exe" main.py --ui
