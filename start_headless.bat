@echo off
chcp 65001 >nul
title ESP32 Agent v1.0 [背景模式]

:: ═══════════════════════════════════════════
:: ESP32 Agent v1.0 — 背景啟動（無控制台視窗）
:: 用於開機自啟 / 偷偷背景運行
:: ═══════════════════════════════════════════

set ROOT=%~dp0
set VENV_DIR=%ROOT%.venv
set PYTHON=%VENV_DIR%\Scripts\python.exe

:: 確保 venv 存在
if not exist "%VENV_DIR%\Scripts\python.exe" (
    python -m venv %VENV_DIR%
    %VENV_DIR%\Scripts\pip.exe install -q -r %ROOT%requirements.txt
)

:: 背景啟動（無控制台）
start /B "" "%PYTHON%" "%ROOT%esp32_agent.py" --no-browser

:: 等 3 秒然後開瀏覽器
timeout /t 3 /nobreak >nul
start http://localhost:8080
exit
