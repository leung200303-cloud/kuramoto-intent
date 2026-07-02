@echo off
chcp 65001 >nul
title ESP32 Agent v1.0

:: ═══════════════════════════════════════════
:: ESP32 Agent v1.0 — 一鍵啟動
:: 雙擊即開，自動安裝依賴、啟動服務、開網頁
:: ═══════════════════════════════════════════

setlocal enabledelayedexpansion

:: ── 路徑設定 ──
set ROOT=%~dp0
set VENV_DIR=%ROOT%.venv
set PYTHON=%VENV_DIR%\Scripts\python.exe
set PIP=%VENV_DIR%\Scripts\pip.exe

echo ╔══════════════════════════════════════════╗
echo ║     ⚡ ESP32 Agent v1.0                 ║
echo ║     實時可視化電腦操控                   ║
echo ║     雙擊開工 · 零配置                    ║
echo ╚══════════════════════════════════════════╝
echo.

:: ── Step 1: 檢查/建立 venv ──
if not exist "%VENV_DIR%\Scripts\python.exe" (
    echo [1/4] 🔧 首次執行，建立虛擬環境...
    python -m venv %VENV_DIR%
    if !errorlevel! neq 0 (
        echo ❌ 建立虛擬環境失敗！請確認已安裝 Python 3.10+
        pause
        exit /b 1
    )
    echo ✓ 虛擬環境建立完成
) else (
    echo [1/4] ✓ 虛擬環境就緒
)

:: ── Step 2: 安裝/更新依賴 ──
echo [2/4] 📦 檢查依賴...
%PIP% install -q -r %ROOT%requirements.txt --exists-action w
if !errorlevel! neq 0 (
    echo ⚠️  部分依賴安裝失敗，嘗試重新安裝...
    %PIP% install -r %ROOT%requirements.txt
)
echo ✓ 依賴就緒

:: ── Step 3: 啟動 ESP32 Agent ──
echo [3/4] 🚀 啟動 ESP32 Agent 服務...
choice /C TN /N /M "[3/4] T:托盤模式(背景) / N:普通模式(有視窗)? " /T 5 /D N 2>nul
if errorlevel 2 set TRAY=--tray
if errorlevel 1 set TRAY=--tray
if "%TRAY%"=="--tray" (
    start "ESP32 Agent" /B "%PYTHON%" "%ROOT%tray.py"
    echo   托盤模式已啟動 (右下角系統匣)
) else (
    start "ESP32 Agent" /B "%PYTHON%" "%ROOT%esp32_agent.py" --no-browser
)
if !errorlevel! neq 0 (
    echo ❌ 啟動失敗！
    pause
    exit /b 1
)

:: 等服務 ready
echo   等待服務啟動...
timeout /t 3 /nobreak >nul

:: ── Step 4: 開瀏覽器 ──
echo [4/4] 🌐 開啟控制面板...
start http://localhost:8080

echo.
echo ╔══════════════════════════════════════════╗
echo ║  ✅ ESP32 Agent 已啟動！                ║
echo ║  📍 控制面板：http://localhost:8080      ║
echo ║  📱 手機版：  http://localhost:8080/mobile.html ║
echo ║  🛑 關閉：   關閉此視窗即可              ║
echo ╚══════════════════════════════════════════╝
echo.
echo 按任意鍵隱藏此視窗（Agent 繼續背景運行）...
pause >nul
exit
