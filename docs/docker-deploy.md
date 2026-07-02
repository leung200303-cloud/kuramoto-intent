# ESP32 Agent — Docker 一鍵部署指南 (Docker Deployment Guide)

> **雙語 (Bilingual) · 中文 / English**

---

## 📦 目錄 (Table of Contents)

- [中文部分](#-中文)
  - [1. 前置條件](#1-前置條件)
  - [2. 檔案結構](#2-檔案結構)
  - [3. Windows 一鍵部署](#3-windows-一鍵部署)
  - [4. Linux / macOS 手動部署](#4-linux--macos-手動部署)
  - [5. 串口設定](#5-串口設定)
  - [6. Docker Compose 常用指令](#6-docker-compose-常用指令)
  - [7. 疑難排解](#7-疑難排解)
  - [8. 自訂配置](#8-自訂配置)
- [English Part](#-english)
  - [1. Prerequisites](#1-prerequisites)
  - [2. File Structure](#2-file-structure)
  - [3. Windows One-Click Deploy](#3-windows-one-click-deploy)
  - [4. Linux / macOS Manual Deploy](#4-linux--macos-manual-deploy)
  - [5. Serial Port Configuration](#5-serial-port-configuration)
  - [6. Docker Compose Common Commands](#6-docker-compose-common-commands)
  - [7. Troubleshooting](#7-troubleshooting)
  - [8. Custom Configuration](#8-custom-configuration)

---

## 🇨🇳 中文

### 1. 前置條件

| 元件 | 版本要求 | 說明 |
|------|---------|------|
| **Docker Desktop** | ≥ 4.x | [下載 Windows 版](https://docs.docker.com/desktop/setup/install/windows-install/) |
| **Docker Compose** | 內建於 Docker Desktop | 無需單獨安裝 |
| **Git Bash** (可選) | — | Windows 下建議用 Git Bash 執行 Linux 命令 |
| **ESP32** | 任意型號 | 透過 USB-UART 連接電腦 |

> ⚠️ **Windows 用戶注意**：Docker Desktop 使用 WSL 2 或 Hyper-V 後端。建議使用 **WSL 2** 模式以獲得較佳串口支援。

### 2. 檔案結構

```
E:/hermes-visual-demo/
├── Dockerfile              # Docker 映像定義
├── docker-compose.yml      # 多容器服務編排
├── docker_build.bat        # Windows 一鍵打包腳本
├── docs/
│   └── docker-deploy.md    # 本文件
├── esp32_agent.py          # 主程式入口 (port 8080)
├── app-shell.html          # 網頁前端
├── requirements.txt        # Python 依賴
├── crash_reporter.py       # 崩潰報告
└── tray.py                 # 系統托盤
```

### 3. Windows 一鍵部署

**最簡單的方式** — 雙擊執行：

```
E:/hermes-visual-demo/docker_build.bat
```

腳本會自動完成以下步驟：

1. ✅ 檢查 Docker Desktop 是否安裝
2. ✅ 檢查 Docker daemon 是否運行
3. ✅ 構建 Docker 映像 (`docker compose build`)
4. ✅ 啟動容器 (`docker compose up -d`)
5. ✅ 自動打開瀏覽器 → http://localhost:8080

### 4. Linux / macOS 手動部署

#### 4.1 進入專案目錄

```bash
cd /path/to/hermes-visual-demo
```

#### 4.2 構建映像

```bash
docker compose build
```

#### 4.3 啟動服務

```bash
# 背景啟動
docker compose up -d

# 或前台啟動（查看即時日誌）
docker compose up
```

#### 4.4 驗證

```bash
curl http://localhost:8080
```

或打開瀏覽器訪問 [http://localhost:8080](http://localhost:8080)。

### 5. 串口設定

#### 🔹 Linux（/dev/ttyUSB0 或 /dev/ttyACM0）

編輯 `docker-compose.yml`，取消註解 devices 區塊：

```yaml
devices:
  - "/dev/ttyUSB0:/dev/ttyUSB0"
```

若權限不足，可同時取消註解 `privileged: true`（不建議生產環境使用）。

#### 🔹 Windows（COM 埠）

Docker Desktop 對 Windows COM 埠的支援有限。兩種方案：

**方案 A：使用 WSL 2 串口轉接 (推薦)**

1. 在 WSL 2 Linux 中安裝 `usbipd-win`，將 COM 埠綁定到 WSL
2. 在 WSL 中執行 `docker compose up -d`
3. 參考：[WSL 連接 USB 設備](https://learn.microsoft.com/zh-cn/windows/wsl/connect-usb)

**方案 B：使用 `--device` 映射**

編輯 `docker-compose.yml`，在 volumes 區塊新增：

```yaml
volumes:
  - "\\\\.\\COM3:/dev/ttyS3"
```

> ⚠️ 此方法依賴 Docker Desktop 對 COM 埠的支援，部分環境可能無效。

### 6. Docker Compose 常用指令

| 指令 | 說明 |
|------|------|
| `docker compose up -d` | 背景啟動容器 |
| `docker compose down` | 停止並刪除容器 |
| `docker compose logs -f` | 查看即時日誌 |
| `docker compose restart` | 重啟容器 |
| `docker compose build` | 重新構建映像 |
| `docker compose ps` | 查看容器狀態 |
| `docker compose exec esp32-agent bash` | 進入容器 Shell |

### 7. 疑難排解

#### ❌ 錯誤：`docker: command not found`

**原因**：Docker Desktop 未安裝或未添加到 PATH。

**解決**：重新安裝 Docker Desktop，並確保「Add to PATH」選項已勾選。

#### ❌ 錯誤：`Cannot connect to the Docker daemon`

**原因**：Docker Desktop 未啟動。

**解決**：從開始選單啟動 Docker Desktop，等待右下角托盤圖標變為綠色。

#### ❌ 錯誤：`The requested image's platform (linux/amd64) does not match the host`

**原因**：ARM 架構設備（如 Apple Silicon Mac）運行 x86 映像。

**解決**：在 `docker-compose.yml` 中新增：

```yaml
services:
  esp32-agent:
    platform: linux/amd64
```

或改用 `--platform linux/amd64` 參數。

#### ❌ 錯誤：`could not open port /dev/ttyUSB0: Permission denied`

**原因**：容器內部無權訪問串口設備。

**解決**：
```bash
# 主機上將當前用戶加入 dialout 組
sudo usermod -a -G dialout $USER
# 重新登入後再啟動容器
```

#### ❌ 錯誤：`OpenCV: Can't open camera`

**原因**：容器無法訪問攝影鏡頭。

**解決**：若需使用鏡頭，需在 `docker-compose.yml` 新增：

```yaml
devices:
  - "/dev/video0:/dev/video0"
```

### 8. 自訂配置

#### 更換 Port

若 8080 已被佔用，修改 `docker-compose.yml`：

```yaml
ports:
  - "9090:8080"   # 主機 9090 → 容器 8080
```

#### 設定時區

修改 `docker-compose.yml` 中的 `TZ` 環境變數：

```yaml
environment:
  - TZ=Asia/Taipei
```

#### 資源限制

取消註解 `docker-compose.yml` 中的 deploy 區塊：

```yaml
deploy:
  resources:
    limits:
      cpus: "2"
      memory: "1G"
```

---

---

## 🇬🇧 English

### 1. Prerequisites

| Component | Version | Notes |
|----------|---------|-------|
| **Docker Desktop** | ≥ 4.x | [Download for Windows](https://docs.docker.com/desktop/setup/install/windows-install/) |
| **Docker Compose** | Built into Docker Desktop | No separate install needed |
| **Git Bash** (optional) | — | Recommended on Windows for Linux commands |
| **ESP32** | Any model | Connected via USB-UART |

> ⚠️ **Windows Users**: Docker Desktop uses WSL 2 or Hyper-V backend. **WSL 2** mode is recommended for better serial port support.

### 2. File Structure

```
E:/hermes-visual-demo/
├── Dockerfile              # Docker image definition
├── docker-compose.yml      # Multi-container orchestration
├── docker_build.bat        # Windows one-click build script
├── docs/
│   └── docker-deploy.md    # This file
├── esp32_agent.py          # Main entry point (port 8080)
├── app-shell.html          # Web frontend
├── requirements.txt        # Python dependencies
├── crash_reporter.py       # Crash reporter
└── tray.py                 # System tray
```

### 3. Windows One-Click Deploy

**Simplest method** — double-click:

```
E:/hermes-visual-demo/docker_build.bat
```

The script automatically:

1. ✅ Checks Docker Desktop installation
2. ✅ Checks Docker daemon is running
3. ✅ Builds the Docker image (`docker compose build`)
4. ✅ Starts the container (`docker compose up -d`)
5. ✅ Opens browser → http://localhost:8080

### 4. Linux / macOS Manual Deploy

#### 4.1 Enter project directory

```bash
cd /path/to/hermes-visual-demo
```

#### 4.2 Build image

```bash
docker compose build
```

#### 4.3 Start service

```bash
# Background mode
docker compose up -d

# Foreground mode (live logs)
docker compose up
```

#### 4.4 Verify

```bash
curl http://localhost:8080
```

Or open [http://localhost:8080](http://localhost:8080) in your browser.

### 5. Serial Port Configuration

#### 🔹 Linux (/dev/ttyUSB0 or /dev/ttyACM0)

Edit `docker-compose.yml`, uncomment the devices section:

```yaml
devices:
  - "/dev/ttyUSB0:/dev/ttyUSB0"
```

If you encounter permission issues, also uncomment `privileged: true` (not recommended for production).

#### 🔹 Windows (COM ports)

Docker Desktop has limited support for Windows COM ports. Two options:

**Option A: WSL 2 serial passthrough (recommended)**

1. Install `usbipd-win` in WSL 2, bind the COM port to WSL
2. Run `docker compose up -d` from within WSL
3. Reference: [Connect USB devices to WSL](https://learn.microsoft.com/en-us/windows/wsl/connect-usb)

**Option B: Use `--device` mapping**

In `docker-compose.yml`, add to volumes:

```yaml
volumes:
  - "\\\\.\\COM3:/dev/ttyS3"
```

> ⚠️ This depends on Docker Desktop's COM port support and may not work in all environments.

### 6. Docker Compose Common Commands

| Command | Description |
|---------|-------------|
| `docker compose up -d` | Start containers in background |
| `docker compose down` | Stop and remove containers |
| `docker compose logs -f` | Follow live logs |
| `docker compose restart` | Restart containers |
| `docker compose build` | Rebuild images |
| `docker compose ps` | List container status |
| `docker compose exec esp32-agent bash` | Enter container shell |

### 7. Troubleshooting

#### ❌ Error: `docker: command not found`

**Cause**: Docker Desktop not installed or not in PATH.

**Fix**: Reinstall Docker Desktop with "Add to PATH" option checked.

#### ❌ Error: `Cannot connect to the Docker daemon`

**Cause**: Docker Desktop is not running.

**Fix**: Start Docker Desktop from the Start Menu and wait for the tray icon to turn green.

#### ❌ Error: `The requested image's platform (linux/amd64) does not match the host`

**Cause**: ARM device (e.g., Apple Silicon Mac) running x86 image.

**Fix**: Add to `docker-compose.yml`:

```yaml
services:
  esp32-agent:
    platform: linux/amd64
```

#### ❌ Error: `could not open port /dev/ttyUSB0: Permission denied`

**Cause**: Container lacks permission to access serial device.

**Fix**:
```bash
# Add current user to dialout group on host
sudo usermod -a -G dialout $USER
# Log out and back in, then restart container
```

#### ❌ Error: `OpenCV: Can't open camera`

**Cause**: Container cannot access camera device.

**Fix**: If camera is needed, add to `docker-compose.yml`:

```yaml
devices:
  - "/dev/video0:/dev/video0"
```

### 8. Custom Configuration

#### Change Port

If port 8080 is occupied, modify `docker-compose.yml`:

```yaml
ports:
  - "9090:8080"   # Host 9090 → Container 8080
```

#### Set Timezone

Modify the `TZ` environment variable in `docker-compose.yml`:

```yaml
environment:
  - TZ=America/New_York
```

#### Resource Limits

Uncomment the deploy block in `docker-compose.yml`:

```yaml
deploy:
  resources:
    limits:
      cpus: "2"
      memory: "1G"
```

---

> 💡 **Need help?** Open an issue on the project repository or contact the development team.
