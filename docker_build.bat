@echo off
chcp 65001 >nul
title ESP32 Agent — Docker 一鍵打包

:: ═══════════════════════════════════════════════════════════
:: ESP32 Agent — Windows 一鍵 Docker 打包腳本
:: 用法：雙擊執行，或在 cmd 中執行 docker_build.bat
:: ═══════════════════════════════════════════════════════════

echo.
echo ╔══════════════════════════════════════════════╗
echo ║     ESP32 Agent  Docker 一鍵部署          ║
echo ╚══════════════════════════════════════════════╝
echo.

:: ── 檢查 Docker 是否已安裝 ──────────────────────────
echo [1/4] 檢查 Docker Desktop...
where docker >nul 2>&1
if %ERRORLEVEL% neq 0 (
    echo [錯誤] 找不到 Docker！請先安裝 Docker Desktop：
    echo         https://docs.docker.com/desktop/setup/install/windows-install/
    echo.
    pause
    exit /b 1
)
echo       ✓ Docker 已安裝
echo.

:: ── 檢查 Docker daemon 是否運行 ────────────────────
echo [2/4] 檢查 Docker daemon...
docker info >nul 2>&1
if %ERRORLEVEL% neq 0 (
    echo [錯誤] Docker Desktop 未運行！請先啟動 Docker Desktop。
    echo.
    pause
    exit /b 1
)
echo       ✓ Docker daemon 運行中
echo.

:: ── 構建 Docker 映像 ───────────────────────────────
echo [3/4] 構建 Docker 映像（esp32-agent:latest）...
docker compose build
if %ERRORLEVEL% neq 0 (
    echo [錯誤] Docker 構建失敗！請檢查 Dockerfile 和網路連線。
    echo.
    pause
    exit /b 1
)
echo       ✓ 映像構建成功
echo.

:: ── 啟動容器 ───────────────────────────────────────
echo [4/4] 啟動容器...
echo.
echo   ※ 提示：若需要使用 ESP32 串口，請在 docker-compose.yml 中
echo     取消註解對應的 COM 埠 /dev/ttyUSB0 設定
echo.
echo   ※ 訪問網址：http://localhost:8080
echo.
docker compose up -d
if %ERRORLEVEL% neq 0 (
    echo [錯誤] 容器啟動失敗！
    pause
    exit /b 1
)

echo.
echo ╔══════════════════════════════════════════════╗
echo ║   ✓ 部署完成！                              ║
echo ║   打開瀏覽器: http://localhost:8080          ║
echo ║   查看日誌:   docker compose logs -f        ║
echo ║   停止服務:   docker compose down           ║
echo ╚══════════════════════════════════════════════╝
echo.

:: ── 自動打開瀏覽器 ─────────────────────────────
echo 正在打開瀏覽器...
start http://localhost:8080

pause
