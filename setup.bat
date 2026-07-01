@echo off
chcp 65001 >nul
echo ============================================
echo   ESP32 Agent · 一鍵安裝
echo ============================================
echo.

REM Check Python
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo [錯誤] 未找到 Python！請先安裝 Python 3.10+
    echo 下載: https://www.python.org/downloads/
    pause
    exit /b 1
)
echo [OK] Python 已安裝

REM Install dependencies
echo [安裝] pyserial...
pip install pyserial -q
if %errorlevel% neq 0 (
    echo [警告] pyserial 安裝失敗，嘗試用 uv...
    uv pip install pyserial -q 2>nul
)

REM Create desktop shortcut
set "DESKTOP=%USERPROFILE%\Desktop"
set "TARGET=%~dp0esp32_agent.py"
set "SHORTCUT=%DESKTOP%\ESP32 Agent.lnk"

echo [建立] 桌面捷徑...
powershell -Command "$ws = New-Object -ComObject WScript.Shell; $s = $ws.CreateShortcut('%SHORTCUT%'); $s.TargetPath = 'pythonw'; $s.Arguments = '%TARGET%'; $s.WorkingDirectory = '%~dp0'; $s.IconLocation = 'shell32.dll,13'; $s.Description = 'ESP32 Agent - 可視化硬件自動化助手'; $s.Save()" 2>nul

if exist "%SHORTCUT%" (
    echo [OK] 桌面捷徑已建立: ESP32 Agent
) else (
    echo [略過] 桌面捷徑 (可手動建立)
)

echo.
echo ============================================
echo   安裝完成！
echo.
echo   啟動方式:
echo     1. 桌面雙 click "ESP32 Agent"
echo     2. 或執行: python launcher.py
echo.
echo   手機監控: http://你的IP:8080/mobile.html
echo ============================================
echo.
pause
