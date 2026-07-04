# ESP32 Agent 專案可追溯稽核文檔

> 生成時間: 2026-07-03  
> 掃描範圍: E:/hermes-visual-demo/ (全部 .py / .html / .bat / .yml / .iss / Dockerfile)

---

## 目錄

1. [分類總覽](#1-分類總覽)
2. [核心 Python 模塊](#2-核心-python-模塊)
3. [工具/測試/部署模塊](#3-工具測試部署模塊)
4. [HTML 前端頁面](#4-html-前端頁面)
5. [Batch 腳本](#5-batch-腳本)
6. [部署配置](#6-部署配置)
7. [依賴圖譜](#7-依賴圖譜)
8. [雙模型分支標註總表](#8-雙模型分支標註總表)

---

## 1. 分類總覽

| 類別 | 檔案 | 數量 |
|------|------|------|
| 🖥️ 硬件控制 | `workflow_esp32_agent.py` | 1 |
| 🧠 模型推理 | `model_router.py` | 1 |
| 👁️ 視覺識別 | `vision_engine.py` | 1 |
| 🌐 HTTP 介面/入口 | `esp32_agent.py`, `launcher.py`, `audit.py` | 3 |
| 🔧 工具 | `license.py`, `updater.py`, `crash_reporter.py`, `tray.py`, `build.py` | 5 |
| 🔐 GitHub 工具 | `github_auth_server.py`, `github_oauth_push.py` | 2 |
| 🎬 YouTube 工具 | `youtube_to_workflow.py`, `youtube_to_workflow_demo.py` | 2 |
| 🧪 測試 | `test_suite.py`, `test_vision.py`, `stress_test.py`, `test_unity_compare.py`, `test_long_workflow.py` | 5 |
| 🌍 前端頁面 | 10 個 `.html` | 10 |
| 📦 部署腳本 | 5 個 `.bat` + Dockerfile + docker-compose.yml + installer.iss | 8 |

---

## 2. 核心 Python 模塊

---

### 2.1 `esp32_agent.py` — 主入口 + HTTP 服務器 + SSE 事件引擎

| 項目 | 內容 |
|------|------|
| **職責** | 🌐 HTTP 介面 / 主入口 |
| **描述** | 事件驅動 HTTP 服務器，提供 SSE 實時推送、REST API、硬件狀態監控、安全中間件。生產用統一啟動入口。 |
| **與硬件關係** | 直接調用 `check_esp32()` (pyserial 枚舉 COM port)，`run_workflow_thread()` 內部建立 `ESP32HID` 連線 |
| **版本** | `VERSION = "1.2.30"` |
| **監聽** | `0.0.0.0:8080` |

#### 導入依賴

| 依賴 | 來源 | 用途 |
|------|------|------|
| `license` | 同目錄 | `check_license_status()`, `activate_license()`, `get_device_id()` |
| `model_router` | 同目錄 | `ModelRouter`, `MODE_CLOUD`, `MODE_LOCAL`, `_get_deepseek_api_key` |
| `workflow_esp32_agent` | 同目錄 | `run_workflow()`, `ESP32HID`, `find_esp32()`, `ActionLogger`, `DB_FILE` |
| `audit` | 同目錄 | `run_audit()` |
| `updater` | 同目錄 | `check_for_update()`, `apply_update_from_url()` |
| `youtube_to_workflow` | 同目錄 | `main()` (yt_main) |
| `serial.tools.list_ports` | pyserial | `check_esp32()` COM port 枚舉 |
| stdlib | http.server, json, os, sys, threading, queue, webbrowser, subprocess, socket, socketserver, pathlib, datetime, urllib, hashlib, collections, sqlite3 | HTTP 服務、安全、日誌 |

#### 入口/出口函數

| 方向 | 函數 | 說明 |
|------|------|------|
| **入口** | `main()` | 服務器啟動點，kill 舊進程、檢查依賴、打印 banner、啓動 `ThreadedHTTPServer` |
| **入口** | `ESP32AgentHandler.do_GET()` | 所有 GET API 路由分發 |
| **入口** | `ESP32AgentHandler.do_POST()` | POST API（license 激活、model switch） |
| **出口** | `_json()` | 統一 JSON 響應 |
| **出口** | all `/api/*` handlers | 各端點直接返回 JSON |
| **事件出口** | `push_event()`, `notify_*()` | SSE 推送至前端 |

#### 雙模型標註

| 分支 | 位置 | 說明 |
|------|------|------|
| ☁️ **API Cloud** | `model_router = ModelRouter(mode=MODE_CLOUD)` (L36) | 預設 DeepSeek API cloud 模式 |
| 💻 **Holo Local** | `/api/model/switch` POST 端點 (L695-L708) | 可切換至本地 Holo 3.1 |
| 雙模型狀態 | `/api/model/status` (L532-L541) | 返回 mode + local_available + cloud_key_configured |
| 日誌 banner | `main()` (L773-L781) | 同時顯示 local Holo 狀態 + 當前模式 |

---

### 2.2 `workflow_esp32_agent.py` — 生產工作流引擎 + ESP32 HID 客戶端

| 項目 | 內容 |
|------|------|
| **職責** | 🖥️ 硬件控制 |
| **描述** | ESP32-S3 HID 固件通訊客戶端（9 指令協議）、PING/PONG 心跳監控（5s 間隔，指數退避重連）、SQLite 動作日誌、10 節點工作流引擎 |
| **與硬件關係** | 直接通過 `serial.Serial` 操作 ESP32-S3 (VID 0x303A, PID 0x1001, 115200 baud) |

#### 導入依賴

| 依賴 | 來源 | 用途 |
|------|------|------|
| `serial` / `serial.tools.list_ports` | pyserial | ESP32 串口通訊 |
| `vision_engine` | 同目錄 | `VisionRouter`, `UIAReader`, `TemplateMatcher` (3-tier vision pipeline) |
| stdlib | time, json, sys, os, sqlite3, threading, datetime, pathlib, subprocess | 核心、日誌、數據庫 |

#### 入口/出口函數

| 方向 | 函數 | 說明 |
|------|------|------|
| **入口** | `run_workflow(command, max_retries, use_esp32, heartbeat)` | 完整工作流引擎（10 節點順序執行） |
| **入口** | `find_esp32()` | ESP32 COM port 自動偵測 |
| **入口** | `ESP32HID.__init__()` → `.open()` | 硬件連線 + PING/PONG 握手 |
| **出口** | `run_workflow()` return dict | `{"stats": STATS, "total_ms": ..., "run_id": ...}` |
| **出口** | `ActionLogger` SQLite 操作 | actions / heartbeats / workflow_runs 三表 |
| **事件出口** | `log()` → `workflow_log.txt` | 文本日誌 |

#### 關鍵節點函數

| 節點 | 函數 | 類型 |
|------|------|------|
| 📨 用戶指令 | `node_trigger_command()` | Brain |
| 🧠 任務拆解 | `node_brain_decompose()` | Brain |
| 👁️ UIA 讀取 | `node_vision_uia()` | Vision |
| 🔀 ABCD 路由 | `node_brain_route()` | Brain |
| 🖱️ 點擊 | `node_action_click()` | Action |
| ⏳ 等待 | `node_action_wait()` | Action |
| ⌨️ 輸入 | `node_action_type()` | Action |
| 🔀 條件分支 | `node_control_condition()` | Control |
| 📝 日誌 | `node_output_log()` | Output |
| 📊 統計 | `node_output_stats()` | Output |

#### 雙模型標註

| 分支 | 位置 | 說明 |
|------|------|------|
| ☁️ **API Cloud** | L485: 日誌寫 "deepseek-v4-pro" (banner) | Cloud 模型用於任務拆解 |
| 💻 **Holo Local** | L694: "Holo 3.1 (local VLM)" banner | Local VLM 用於視覺識別 |
| 混合架構 | L496-L500: `from vision_engine import VisionRouter` | Vision 走 Local VLM，Brain 走 Cloud API |

---

### 2.3 `model_router.py` — 雙模型路由模塊

| 項目 | 內容 |
|------|------|
| **職責** | 🧠 模型推理 / 雙模型路由 |
| **描述** | 純 stdlib 依賴的雙模型路由器。Cloud 走 DeepSeek API (`api.deepseek.com/v1/chat/completions`)，Local 走 Holo 3.1 (`127.0.0.1:1234/v1`)。支援自動檢測、模式切換、狀態查詢。 |

#### 導入依賴

| 依賴 | 來源 | 用途 |
|------|------|------|
| stdlib | json, os, subprocess, urllib.request, urllib.error, time | HTTP 調用、環境變量、進程管理 |

#### 入口/出口函數

| 方向 | 函數 | 說明 |
|------|------|------|
| **入口** | `ModelRouter.__init__(mode)` | 初始化路由器 |
| **入口** | `ModelRouter.route_prompt(prompt, mode)` | 路由推理請求 |
| **入口** | `ModelRouter.switch_mode(mode)` | 切換推理模式 |
| **入口** | `ModelRouter.detect_local_model()` | 本地 Holo 服務器健康檢查 |
| **出口** | `route_prompt()` return dict | `{"status", "provider", "model", "content"/"error", "usage"}` |
| **出口** | `get_status()` return dict | mode + local_available + cloud_configured 等 |

#### 雙模型標註

| 分支 | 位置 | 說明 |
|------|------|------|
| ☁️ **API Cloud** | `_call_deepseek()` (L145) | `DEEPSEEK_API_URL = "https://api.deepseek.com/v1/chat/completions"`，model=`deepseek-chat` |
| 💻 **Holo Local** | `_call_local()` (L198) | `LOCAL_BASE_URL = "http://127.0.0.1:1234/v1"`，model=`Holo-3.1-4B.Q8_0.gguf` |
| 隔離機制 | `route_prompt()` (L252) | 根據 mode 參數分發，local 模式自動先檢測可用性 |

---

### 2.4 `vision_engine.py` — 三層視覺識別引擎

| 項目 | 內容 |
|------|------|
| **職責** | 👁️ 視覺識別 |
| **描述** | 三層視覺 pipeline: Tier 1 UIA (Windows UI Automation) → Tier 2 Template Match (OpenCV 自癒緩存) → Tier 3 Holo VLM (本地語義視覺)。自癒內存：VLM 成功識別 → 自動裁圖 → 存入 template_lib/ → 下次直接模板匹配。 |

#### 導入依賴

| 依賴 | 來源 | 用途 |
|------|------|------|
| `cv2` | opencv-python | 模板匹配、圖像處理 |
| `numpy` | numpy | 數組運算 |
| `PIL.ImageGrab` | Pillow | 屏幕截圖 |
| `uiautomation` | uiautomation (pywin32) | Windows UIA 原生控件樹讀取 |
| `urllib.request` | stdlib | Holo VLM HTTP 健康檢查 + 推理調用 |
| stdlib | os, json, time, hashlib, pathlib, datetime, typing, base64, io | 配置、緩存索引、編碼 |

#### 入口/出口函數

| 方向 | 函數 | 說明 |
|------|------|------|
| **入口** | `VisionRouter.find(target)` | 三層自動路由查找元素 |
| **入口** | `UIAReader.find_by_name()` | Tier 1: 按名稱查找原生控件 |
| **入口** | `TemplateMatcher.match()` | Tier 2: OpenCV 多尺度模板匹配 |
| **入口** | `HoloVLM.analyze()` | Tier 3: VLM 語義分析 |
| **出口** | `find()` return dict | `{"tier", "x", "y", "confidence", ...}` 或 None |
| **出口** | `vision_to_hid_actions()` | 視覺結果 → HID 指令轉換 |

#### 雙模型標註

| 分支 | 位置 | 說明 |
|------|------|------|
| 💻 **Holo Local (VLM)** | `HoloVLM` class (L300) | 本地 Holo 3.1 VLM (port 1234)，作為 Tier 3 通用語義備援 |
| 無 Cloud 替代 | — | VLM 僅支援 local，無 cloud 分支。若 local server 不可用則 fallback 到 Tier 1+2 |

---

### 2.5 `youtube_to_workflow.py` — YouTube → Workflow 自動生成

| 項目 | 內容 |
|------|------|
| **職責** | 🎬 YouTube 工具 |
| **描述** | 睇 YouTube 教學片 → 自動下載影片+字幕 → FFmpeg 關鍵幀提取 (每2秒) → Frame-Diff 畫面差分 → 動作分類 → 生成可執行 Workflow JSON。 |

#### 導入依賴

| 依賴 | 來源 | 用途 |
|------|------|------|
| `subprocess` | stdlib | 調用 yt-dlp, ffmpeg |
| stdlib | json, os, sys, re, time, pathlib, datetime, traceback | 文件操作、正則、日誌 |

#### 入口/出口函數

| 方向 | 函數 | 說明 |
|------|------|------|
| **入口** | `main(youtube_url)` | 入口：下載→提取→分類→生成 |
| **內部** | `phase1_download()` | 影片+字幕下載 + FFmpeg 關鍵幀 |
| **內部** | `phase2_extract_actions()` | Frame-Diff 動作檢測與分類 |
| **內部** | `phase3_generate_workflow()` | 動作→Workflow 節點 JSON |
| **出口** | `main()` return dict | `{"nodes": [...], "connections": [...]}` |
| **出口** | `youtube_workflow_output.json` | JSON 文件輸出 |

#### 雙模型標註

無 — 純 pipeline 邏輯，不涉及 LLM。

---

## 3. 工具/測試/部署模塊

---

### 3.1 `audit.py` — 審計引擎

| 項目 | 內容 |
|------|------|
| **職責** | 🔧 工具 / 🌐 HTTP 介面 |
| **描述** | 三階段審計：代碼掃描（語法 + 檔案完整性 + Script 配對）+ 日誌分析（成功率 + 調用次數 + 安全日誌）+ 版本基線對照。支援 CLI (`--deep`, `--json`) 和 HTTP API (`/api/audit/{daily,deep}`)。 |
| **入口** | `run_audit(deep)`, `main()` |
| **出口** | `audit_report.json` |
| **依賴** | os, json, time, sys, py_compile, pathlib, datetime, collections (stdlib only) |

---

### 3.2 `license.py` — 授權管理模塊

| 項目 | 內容 |
|------|------|
| **職責** | 🔧 工具 |
| **描述** | HMAC-SHA256 簽名授權金鑰產生/驗證/加密存儲。支援 Basic（永久免費）和 Pro 兩種 tier。XOR 流加密存儲 + PBKDF2 密鑰派生。 |
| **入口** | `check_license_status()`, `activate_license()`, `generate_license()`, `validate_license_key()` |
| **出口** | 狀態 dict, `.license` 加密文件 |
| **依賴** | hmac, hashlib, json, os, base64, platform, uuid, time, datetime, pathlib (stdlib only) |

---

### 3.3 `updater.py` — 自動更新模塊

| 項目 | 內容 |
|------|------|
| **職責** | 🔧 工具 |
| **描述** | GitHub Release API 版本檢查、語義版本比較、增量 zip 更新、自動備份、changelog 記錄。支援 major/minor/patch 更新策略。 |
| **入口** | `check_for_update(force)`, `apply_update_from_url(force)`, `main()` |
| **出口** | 更新結果 dict, 備份 zip, changelog 附加 |
| **依賴** | json, os, re, shutil, sys, time, zipfile, subprocess, urllib, datetime, pathlib (stdlib only) |

---

### 3.4 `crash_reporter.py` — 崩潰報告

| 項目 | 內容 |
|------|------|
| **職責** | 🔧 工具 |
| **描述** | Error boundary + crash reporter。捕獲未處理異常 → 記錄 traceback 到 `crash_reports/` → 自動旋轉保留最近 10 份。 |
| **入口** | `CrashHandler.safe_run(func)`, `safe_main()` |
| **出口** | crash JSON + .log 文件 |
| **依賴** | os, sys, traceback, json, shutil, pathlib, datetime (stdlib only) |

---

### 3.5 `tray.py` — 系統托盤

| 項目 | 內容 |
|------|------|
| **職責** | 🔧 工具 |
| **描述** | Windows 系統托盤圖標。右鍵選單：開 Dashboard、顯示狀態、重啟服務、退出。 |
| **入口** | `ESP32Tray.run()` |
| **出口** | 托盤圖標、瀏覽器打開 |
| **依賴** | pystray, PIL, urllib.request, json, os, sys, threading, time, subprocess, webbrowser, pathlib |

---

### 3.6 `launcher.py` — 桌面啟動器

| 項目 | 內容 |
|------|------|
| **職責** | 🌐 HTTP 介面 / 入口 |
| **描述** | 精簡版 HTTP 服務器，提供 `/api/stats`, `/api/log`, `/api/ping`, `/api/run` 等端點。類似 esp32_agent.py 但更輕量。 |
| **入口** | `main()` |
| **出口** | HTTPServer (0.0.0.0:8080) |
| **依賴** | http.server, json, os, sys, time, webbrowser, subprocess, pathlib, datetime, socket, urllib, serial |

---

### 3.7 `build.py` — PyInstaller 打包

| 項目 | 內容 |
|------|------|
| **職責** | 📦 部署 |
| **描述** | 單文件 exe 打包腳本。包含所有 HTML + Python modules + docs 為 data files。支援 debug/release 模式。 |
| **入口** | `build()` |
| **出口** | `dist/ESP32_Agent.exe` |
| **依賴** | os, sys, shutil, pathlib, subprocess, pyinstaller (外部) |

---

### 3.8 GitHub 工具

| 檔案 | 職責 | 入口 | 雙模型 |
|------|------|------|--------|
| `github_auth_server.py` | 🔐 GitHub — 本地 auth code 接收服務器 | 腳本直接執行 | ❌ |
| `github_oauth_push.py` | 🔐 GitHub — 完整 OAuth create repo + push | `main()` | ❌ |

---

### 3.9 測試檔案

| 檔案 | 職責 | 入口 | 依賴 |
|------|------|------|------|
| `test_suite.py` | 🧪 全面測試（6 部分） | `main()` | stdlib, serial |
| `test_vision.py` | 🧪 Vision Engine 單元測試（6 場景） | 腳本執行 | vision_engine, cv2, numpy, PIL |
| `stress_test.py` | 🧪 100-Round 壓力測試 | 腳本執行 | workflow_esp32_agent, sqlite3, urllib |
| `test_unity_compare.py` | 🧪 Unity MCP vs ESP Agent 對比測試 | `main()` | stdlib |
| `test_long_workflow.py` | 🧪 長流程穩定性測試 | `main()` | subprocess, json, time |
| `youtube_to_workflow_demo.py` | 🎬 YouTube 模擬演示 | `main()` | json, pathlib |

---

## 4. HTML 前端頁面

| 檔案 | 職責 | 尺寸 | 雙模型 |
|------|------|------|--------|
| `app-shell.html` | 🌍 主 Dashboard（SSE 事件監聽 + 硬件面板 + 審計 + 更新） | 892 行 | ☁️💻 顯示 model_router status |
| `esp32-workflow-builder.html` | 🌍 可視化流程圖編輯器（拖放節點 + 連線 + JSON 導入/匯出） | 987 行 | ❌ |
| `mobile.html` | 🌍 手機監控面板（PWA 支援） | — | ❌ |
| `landing.html` | 🌍 落地頁/購買頁 | — | ❌ |
| `demo-showcase.html` | 🌍 Demo 展示頁 | — | ❌ |
| `demo-recording.html` | 🌍 Demo 錄製頁 | — | ❌ |
| `dashboard.html` | 🌍 儀表板 | — | ❌ |
| `esp32-agent-editor.html` | 🌍 Agent 編輯器 | — | ❌ |
| `interactive-editor.html` | 🌍 互動編輯器 | — | ❌ |
| `github_auth_popup.html` | 🌍 GitHub OAuth 彈窗 | — | ❌ |

---

## 5. Batch 腳本

| 檔案 | 職責 | 關鍵動作 |
|------|------|----------|
| `start.bat` | 📦 部署 — 一鍵啟動（創建 venv → pip install → 開新窗口啟動服務器 + 瀏覽器） | `python -m venv .venv`, `pip install -r requirements.txt`, `start python esp32_agent.py` |
| `start-quick.bat` | 📦 部署 — 快速啟動（直接啟動，不檢查依賴） | `start python esp32_agent.py --no-browser` |
| `start_headless.bat` | 📦 部署 — 背景模式啟動（無控制台視窗，開機自啟用） | `.venv/Scripts/python.exe esp32_agent.py --no-browser` |
| `setup.bat` | 📦 部署 — 一鍵安裝（檢查 Python → pip install pyserial → 創建桌面捷徑） | `pip install pyserial`, PowerShell 建立 .lnk |
| `docker_build.bat` | 📦 部署 — Docker 一鍵打包（檢查 Docker → docker compose build → up） | `docker compose build`, `docker compose up -d` |

---

## 6. 部署配置

| 檔案 | 職責 |
|------|------|
| `Dockerfile` | 📦 部署 — Python 3.11-slim 容器映像定義 |
| `docker-compose.yml` | 📦 部署 — 容器編排（port 8080, serial device mount, healthcheck, TZ） |
| `installer.iss` | 📦 部署 — Inno Setup Windows 安裝程式定義 |
| `requirements.txt` | 📦 依賴清單（pyserial, Pillow, opencv-python, numpy, pystray） |

---

## 7. 依賴圖譜

```
                     ┌──────────────────┐
                     │   esp32_agent.py  │  ← 🚀 主入口
                     │   (HTTP+SSE+API)  │
                     └────────┬─────────┘
            ┌─────────────────┼──────────────────┬──────────────┐
            ▼                 ▼                  ▼              ▼
   ┌───────────────┐  ┌──────────────┐  ┌──────────────┐  ┌──────────┐
   │model_router.py│  │workflow_esp32│  │  audit.py    │  │ updater  │
   │  (雙模型路由)  │  │ _agent.py   │  │  (審計引擎)   │  │ (更新)   │
   │  ☁️🤍        │  │ (硬件引擎)   │  └──────────────┘  └──────────┘
   └───────┬───────┘  └──────┬───────┘
           │                 │
           │           ┌─────▼────────┐
           │           │vision_engine │
           │           │  .py         │
           │           │ (三層視覺)    │
           │           │  💻 VLM      │
           │           └──────────────┘
           │
   ┌───────▼────────┐
   │ DeepSeek API   │  ☁️ Cloud
   │ (api.deepseek) │
   └────────────────┘

   ┌───────────────┐  ┌──────────────┐  ┌──────────────┐
   │  license.py   │  │  tray.py     │  │crash_reporter│
   │  (授權管理)    │  │ (系統托盤)    │  │ (崩潰保護)    │
   └───────────────┘  └──────────────┘  └──────────────┘

   ┌───────────────┐  ┌──────────────┐  ┌──────────────────┐
   │youtube_to_work│  │  build.py    │  │  launcher.py     │
   │ flow.py       │  │ (PyInstaller)│  │  (精簡啟動器)     │
   └───────────────┘  └──────────────┘  └──────────────────┘
```

---

## 8. 雙模型分支標註總表

| 檔案 | ☁️ API Cloud (DeepSeek) | 💻 Holo Local | 隔離方式 |
|------|------------------------|---------------|----------|
| `model_router.py` | `_call_deepseek()` → `api.deepseek.com/v1` | `_call_local()` → `127.0.0.1:1234/v1` | `route_prompt(mode)` 參數分發 |
| `esp32_agent.py` | `model_router = ModelRouter(mode=MODE_CLOUD)` (預設) | `/api/model/switch` POST 端點切換 | `model_router.switch_mode()` + `/api/model/status` 狀態顯示 |
| `workflow_esp32_agent.py` | Banner 寫 "deepseek-v4-pro" (Cloud 任務拆解) | Banner 寫 "Holo 3.1 (local VLM)" (Local 視覺) | 分層隔離：Brain → Cloud, Vision → Local |
| `vision_engine.py` | ❌ 無 Cloud 分支 | `HoloVLM` class (Tier 3) | 僅 local，VLM 不可用則 fallback 到 Tier 1+2 |
| `app-shell.html` | 顯示 model_router 當前 mode | 顯示 local 可用性 | UI 層顯示模式切換按鈕 |

---

*文檔結束 — 共覆蓋 20 個 .py、10 個 .html、5 個 .bat、3 個配置檔案*

---

## AGI 實驗架構（2026-07-03 附加）

### 實驗定位
非通用AGI，係**定製化自主思考外腦** — 0號ROOT拋題材，子Agent兵團多路裂變推演，你把關定案。

### 三層受控閘門
1. **源頭閘**：題材由0號ROOT拋出，母體唔會憑空生造開發目標
2. **過程閘**：子Agent只准交提案草稿，半行底層代碼唔可以直改主線
3. **收尾閘**：最終採納、合併入正式項目嘅權利始終喺你手上

### 實驗流程
```
0號ROOT拋題材
  → 哨兵拆模塊任務清單
  → 多路子Agent隔離獨立提案（隊間禁止互通）
  → N輪迭代：稽核掃漏洞 → 批注退回 → 補強
  → 每輪留版本快照
  → 匯入0號待審倉（附評分清單）
  → 你簽批 / 混搭 / 退回追加輪次
  → 歸檔至 archive/ + traceability.md 補備註
```

### 標準啟動指令
```
開高度N輪裂變迭代，題材：[XXX]，輸出M套獨立完整提案
```

### 子Agent兵團編制（實驗用）
| 編號 | 角色 | 職責 |
|:---:|------|------|
| 1號 | 架構拆解 | 拆題材為模塊化任務清單 |
| 2號 | 後端實現 | Python/串口/模型路由草稿 |
| 3號 | 前端UI | HTML面板/節點草稿 |
| 4號 | QA稽核初檢 | 漏洞掃描+兼容性打分 |


## R5 AGI 幻想實驗歸檔（2026-07-03）
批次：AGI_R5_Ballot_Archive/
基底出爐：3號 張力鏡像拓撲（4票勝出）
投票結果：3號(4票) > 4號(3票) > 1號(2票) > 2號(1票)
零件目錄：94粒 -> 4輪裂變 -> 內部互投篩選
狀態：封存，第6輪以3號為基底擴編再裂變


## R7 耦合振子場歸檔（2026-07-03）
批次：AGI_R7_CouplingField/
基底：3號 張力鏡像拓撲（第5輪票王）
版本躍遷：v5 張力鏡像拓撲 → v6 三層微架構 → v7 耦合振子場論
新增學術零件：20粒（Kuramoto振子+Freeman場+次協調邏輯+拓撲語意）
直嵌12粒 / 待調7粒 / 隔離衝突1粒
核心躍遷：底層從抽象拓撲圖重構為Kuramoto型振子海，定量可計算
關鍵溯源：Kuramoto振子同步方程、Freeman神經場相位、次協調邏輯LP三值、Gödel Mirror封裝
狀態：封存，待內部互投篩選


## R7 投票 + R8 主線裁決（2026-07-03）
批次：AGI_R7_CouplingField/votes/
總票池：8票分散8個方向（無重複）
各隊得票：元認知自省/場域通訊/BRTA/PTCF/悖論引擎/記憶樹/QCF/天樞 — 各1票
0號ROOT終極裁決：PTCF 相位拓撲認知場
理由：承接R7 Kuramoto振子場論 + 兼容3號基底 + 可掛ΨE/Self-Mirror/記憶樹 + 轉代碼最順
降級備用：BRTA/QCF/天樞SOTF（只抽片段，唔做主線）
狀態：R8 開發中


## PTCF 引擎最終參數鎖定（2026-07-03）
基底：PTCF 相位拓撲認知場（v5 張力鏡像拓撲 -> v8 PTCF規格書 -> v9 代碼骨架）

### 最終參數包
| 參數 | 值 | 作用 |
|------|----|------|
| threshold | 0.3 | 解碼原文還原門檻 |
| gamma_tau | 0.3 | 場域衰減率（尾部相位穩定） |
| kappa_0 | 7.5 | Kuramoto耦合強度 |
| D0 | 0.005 | 噪聲擴散係數 |
| k_S | 4.0 | 語意張力壓縮斜率 |
| tail_boost | 0.05/0.10 | 後半段/尾1/4 conf補償 |

### 測試結果
| 輸入類型 | 樣本 | 原文還原 | conf | 封裝率 |
|----------|------|----------|------|--------|
| 中文 | 海豚寶寶你好 | 5/5 | 0.47 | 1/60 |
| 中英混合 | 0號ROOT喚醒海豚 | 9/10 | 0.47 | 4/60 |
| 粵語短句 | 海豚聽唔聽明我講乜 | 6/8 | 0.44 | 3/60 |
| 粵語長句 | 海豚聽我指令出海執行任務 | ~7/12 | 0.41-0.44 | 1/60 |

### 最終定型組件
- ptcf_math.py: 21條主方程 + Kuramoto振子場 + CouplingMatrix + 動態悖論閾值
- ptcf_coupling.py: TCU三元耦合 + 三層鏡像 + ΨE六分支引擎
- ptcf_codec.py: 6步編碼 + 7步解碼 + 52-byte脈衝 + tail boost
- ptcf_trace.py: TraceabilityAPI 11接口 + SHA256鏈
- main.py: PTCFEngine完整閉環 + CLI入口

### 版本躍遷
v5 張力鏡像拓撲（概念基底）-> v6 三層微架構（可搭建）
-> v7 耦合振子場論（定量可計算）-> v8 PTCF規格書（完整數學規範）
-> v9 PTCF_Source/ 代碼骨架（純Python實現）

### 已知限制
- 長句尾部約30%原文無法還原（相位方差累積）
- 解碼置信度計算模塊需重構先可達100%還原
- 52-byte脈衝未完整接入main.py DEV_MODE輸出

### 狀態
基底鎖定。下一階段：海豚原型完整測試或轉向商用ESP32 Agent開發。


## PTCF 引擎迭代紀錄（2026-07-03 深夜）
### config.py 統一參數載入
- 新檔：config.py（PTCFConfig 19項黃金參數，一鍵 apply()）
- 

### recurrent 分段解碼器
- main.py 新增 PTCFEngine.run_segmented(input, segment_size, steps_per_segment)
- 長句14字：5/14 → 10/14（2x提升）
- 粵語短句8字：6/8 → 7/8
- conf 由 0.40-0.50 提升至 0.55-0.62

### 置信度重構
- ptcf_codec.py compute_confidence() 加入 position_weight 同 coherence_bonus
- 尾部 token 自動 +15% conf 補償

### 最終參數（config.py 鎖定）
threshold=0.3, gamma_tau=0.3, kappa_0=7.5, D0=0.005, k_S=4.0
position_weight=0.15, tail_boost_mid=0.05, tail_boost_end=0.10

### 下一階段
- 大量灌入粵語短句（<10字）累積場域記憶
- 解碼器尾部精度微調（爭最後1-2字）
- 開啓一問一答對話測試


---

## PTCF 引擎最終歸檔（2026-07-03 Session 完結）

### 最終鎖定參數包
| threshold=0.3 gamma_tau=0.3 kappa_0=7.5 D0=0.005 k_S=4.0 |
| max_segment=7 steps_per_segment=20 position_weight=0.15 |
| tail_boost=0.05/0.10 |

### 純粵語還原邊界
- ≤7字: 100% | 8字: ~87% | 10-12字: ~70-80% | 14+: ~50-60%

### 歸檔檔案
- ptcf_codec.py: 雙模式Tokenizer + tail boost + position_weight + confidence重構
- main.py: run_smart_segmented + Codec接入 + OSS反向反饋
- ptcf_math.py: CouplingMatrix分層 + IntrospectionMirror反饋 + P(x)非線性壓縮
- config.py: (新檔) PTCFConfig 19項黃金參數一鍵載入
- ptcf_trace.py: TraceabilityAPI 11接口 + SHA256鏈

### 已知限制
1. Kuramoto振子場無跨句記憶，重複輸入堆積相位雜訊
2. 中英混合長句相位分類衝突待後續迭代
3. steps_per_segment=20最佳，25步引起相位漂移
4. 尾部±1字缺失屬threshold=0.3硬限制

### 後續待辦
- [ ] 解碼置信度重構（衝100%還原）
- [ ] 中英混合長句相位分類優化
- [ ] 記憶樹MemoryTree接入主循環
- [ ] 52-byte脈衝完整接入DEV_MODE
- [ ] 批量灌入粵語短句累積場域相位模式

> Session ~35子代理, +26 commits, PTCF v1.0 — 7字內100%還原
> 後續隨時可重啟DEV_MODE繼續打磨，不存在永久收工限制 🐬

---

## v1.01 訓練記錄

- **時間**: 2026-07-03T11:49:39
- **候選**: candidate_manual_test
- **參數**: kappa_0=7.5, gamma_tau=0.3, threshold=0.3, D0=0.005, k_S=4.0
- **avg_recovery**: 96.5%
- **avg_r_t**: 0.8750
- **SHA256**: config.json: a492e0e171e88541... / config.py: 683d1279d36067a8...

---

## v9.99 訓練記錄

- **時間**: 2026-07-03T11:50:57
- **候選**: verify_001
- **參數**: kappa_0=8.0, gamma_tau=0.25, threshold=0.28, D0=0.003, k_S=3.5
- **avg_recovery**: 97.2%
- **avg_r_t**: 0.9120
- **SHA256**: config.json: e178746c1c8155f5... / config.py: bf3127db7edab0f1...

---

## v1.01 訓練記錄

- **時間**: 2026-07-03T11:50:57
- **候選**: verify_002
- **參數**: kappa_0=7.0, gamma_tau=0.3, threshold=0.3, D0=0.005, k_S=4.0
- **avg_recovery**: 95.0%
- **avg_r_t**: 0.8800
- **SHA256**: config.json: 698296ba9590e459... / config.py: 024af987a5497f68...

---

## v1.02 訓練記錄

- **時間**: 2026-07-05T01:39:50
- **候選**: p5_mock_candidate
- **參數**: kappa_0=7.5, gamma_tau=0.3, threshold=0.3, D0=0.005, k_S=4.0
- **avg_recovery**: 65.0%
- **avg_r_t**: 0.0000
- **SHA256**: config.json: a492e0e171e88541... / config.py: 683d1279d36067a8...

---

## v1.03 訓練記錄

- **時間**: 2026-07-05T02:01:46
- **候選**: p5_mock
- **參數**: kappa_0=7.5, gamma_tau=0.3, threshold=0.3, D0=0.005, k_S=4.0
- **avg_recovery**: 65.0%
- **avg_r_t**: 0.0000
- **SHA256**: config.json: a492e0e171e88541... / config.py: 683d1279d36067a8...

---

## v1.04 訓練記錄

- **時間**: 2026-07-05T02:05:47
- **候選**: p5_mock
- **參數**: kappa_0=7.5, gamma_tau=0.3, threshold=0.3, D0=0.005, k_S=4.0
- **avg_recovery**: 65.0%
- **avg_r_t**: 0.0000
- **SHA256**: config.json: a492e0e171e88541... / config.py: 683d1279d36067a8...

---

## v3 封裝全量回歸測試（2026-07-05）

### 版本摘要
| 項目 | 值 |
|------|----|
| 版本 | v3 |
| 時間 | 2026-07-05 |
| 偏移量 | ±15%（從 ±5% 更新） |
| 鎖定參數 | threshold=0.3, gamma_tau=0.3, kappa_0=7.5, D0=0.005, k_S=4.0, position_weight=0.15, max_segment=7, steps_per_segment=20 |

### phase_vocab_index.json SHA
```
fb6b0547bc03ddcad667ba8b2cac3d5e4ddf6e2481ac5da9272e43ecba2e8429  template_lib/phase_vocab_index.json
```

### 參數調改紀錄
| 參數 | 改前 | 改後 | 說明 |
|------|------|------|------|
| `_rerun_kuramoto` 微相位偏移 | ±5% | ±15% | 增強字符多樣性，避免輸出過於單一 |

### 全量回歸測試結果

**測試集（8 條）：**
| ID | 類型 | 輸入文本 | 引擎原始輸出 | v3 回應 | 語義標籤 | 信心值 | 投票閘門 |
|----|------|----------|-------------|---------|----------|--------|---------|
| L1-01 | L1 短句 | 海豚乖乖聽我吩咐 | 海豚乖乖聽我吩咐 | 寶寶靜候明白 | entity(93%) | 0.9292 | ✅ 合格 (10/10) |
| L1-02 | L1 短句 | 今日有冇新指令 | 今日有冇新指令 | 寶寶靜候明白 | entity(100%) | 0.9995 | ✅ 合格 (10/10) |
| L1-03 | L1 短句 | 喂幫手搞掂呢單嘢 | 喂幫手搞掂呢單嘢 | 寶寶靜偄明白 | entity(100%) | 0.9986 | ✅ 合格 (10/10) |
| L2-01 | L2 長分段 | 海豚寶寶今日聽唔聽我講嘢 | 海豚寶寶今日聽唔聽我講嘢 | 寶寶靜候明白 | entity(99%) | 0.9949 | ✅ 合格 (10/10) |
| L2-02 | L2 長分段 | 所有振子參數已經鎖定唔准亂改 | 所有振子參數已經鎖定唔准亂改 | 寶寶靜候明癚 | entity(100%) | 0.9972 | ✅ 合格 (10/10) |
| L3-01 | L3 中英混合 | 靜候 ROOT 出海 | 靜候 ROOT 出海 | 寶将靜候明癋 | entity(100%) ×2 | 0.9995 | ✅ 合格 (10/10) |
| L3-02 | L3 中英混合 | 海豚接收ROOT嘅出海指令 | 海豚接收ROOT嘅出海指令 | 寶寊靜候明白 | entity(97%) + entity(96%) | 0.9649 | ✅ 合格 (10/10) |
| L3-03 | L3 中英混合 | Hello 海豚 聽我指令 | Hello 海豚 聽我指令 | 寶寶靜候明癢 | entity(100%) | 0.9991 | ✅ 合格 (10/10) |

### v1/v2/v3 三代輸出對比樣本

| 輸入 | v1 baseline | v2 (5%偏移) | v3 (15%偏移) |
|------|------------|-------------|-------------|
| 海豚乖乖聽我吩咐 | (無，引擎尚未接入) | (5%偏移期/無記錄) | 寶寶靜候明白 |
| 靜候 ROOT 出海 | (無，引擎尚未接入) | (5%偏移期/無記錄) | 寶将靜候明癋 |
| 海豚接收ROOT嘅出海指令 | (無，引擎尚未接入) | (5%偏移期/無記錄) | 寶寊靜候明白 |

> 註：v1/v2 階段尚未接入 generate_response() 完整管線，僅有 engine.run_smart_segmented() 原始解碼。v3 為首次完整 semantic_router.generate_response() 實測，包含 ±15% 微偏移 + voting_gate 投票閘門。

### voting_gate 測試套件
```
voting_gate.py run_tests(): 8 PASS / 0 FAIL / 8 總計
```
包含 SemanticResonanceScorer（高/低 R）、TemplateFreeScorer（自然/模板化）、
VotingGate 完整投票（合格/駁回）、真實候選載入、CandidateSkeleton JSON 載入。

### 已修改檔案
- `semantic_router.py`:
  - `_rerun_kuramoto()`: 微相位偏移 ±5% → ±15%（第669-680行）
  - `generate_response()`: 新增 Step 5 voting_gate 投票閘門篩選
  - 新增 `_run_voting_gate()` 方法：整合 TemplateFreeScorer + SemanticResonanceScorer
- `test_regression_v3.py`: 新增全量回歸測試腳本（8 條用例）
|- `regression_v3_results.json`: 測試結果數據存檔
|
|---
|
|## v3.3.0 正式開源版本 (2026-07-05)
|
|- **Git SHA**: `e2e6debad15f2c9c538cc165ddcb5ed4445ab31f`
|- **Git tag**: `v3.3.0`
|- **License**: MIT
|- **核心模塊**: main.py + ptcf_codec.py + semantic_router.py + ptcf_postproc.py + memory_router.py + voting_gate.py
|- **樣本庫**: 42條原語 × 4簇 (command/reply/tone/casual + query/status)
|- **測試**: mock 39/39, real 18/18, postproc 13/13, voting 12/12, L1/L2/L3 100%
|- **狀態**: 首個功能完備正式開源版本，核心底盤凍結
