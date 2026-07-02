@echo off
title ESP32 Agent v1.0 [DEV MODE]
set ROOT=%~dp0
set VENV_DIR=%ROOT%.venv
set PYTHON=%VENV_DIR%\Scripts\python.exe

echo ============================================
echo   ESP32 Agent v1.0  [DEV MODE]
echo   --dev flag enabled
echo ============================================

:: Create venv if needed
if not exist "%VENV_DIR%" (
    echo [1/3] Creating virtual environment...
    python -m venv %VENV_DIR%
)

:: Install deps
echo [2/3] Installing dependencies...
"%PYTHON%" -m pip install -r "%ROOT%requirements.txt" --exists-action w
if %errorlevel% neq 0 (
    echo [!] pip install failed. Check network or run manually.
    echo     pip install -r "%ROOT%requirements.txt"
)

:: Start server in NEW window with --dev flag
echo [3/3] Starting server (DEV MODE)...
start "ESP32 Agent Server [DEV]" "%PYTHON%" "%ROOT%esp32_agent.py" --no-browser --dev
timeout /t 3 /nobreak >nul

:: Open browser
start http://localhost:8080

echo.
echo ============================================
echo   DEV MODE server started in a separate window.
echo   Close that window to stop the server.
echo   You can close this window now.
echo ============================================
timeout /t 5 /nobreak >nul
