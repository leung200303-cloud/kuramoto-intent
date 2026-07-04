# ESP32 Agent 修改日誌 (Change Log)

> 格式: `時間 | 檔案 | 改動摘要 | 影響範圍 | 測試項目`

---

## v1.0 — 初始建構至 24 次提交

| # | 時間 (UTC+8) | 檔案 | 改動摘要 | 影響範圍 | 測試項目 |
|---|-------------|------|----------|----------|----------|
| 1 | 2026-07-01 12:57 | esp32_agent.py, workflow_esp32_agent.py, vision_engine.py, app-shell.html, esp32-workflow-builder.html, mobile.html, requirements.txt | **ESP32 Agent v1.0** 初始交付 — Hardware HID Multi-Agent Automation + Physical USB HID + Local VLM + N8N Workflow + YouTube→Workflow | 全部核心檔案 | 硬件 HID E2E、VLM 視覺、工作流引擎 |
| 2 | 2026-07-02 13:10 | workflow_esp32_agent.py, app-shell.html | **Basic 全四階段完整交付** — 工作流引擎 + Dashboard | workflow engine, app-shell | 四階段 E2E |
| 3 | 2026-07-02 13:25 | workflow_esp32_agent.py | **Layer 2 heartbeat 強化** + 真機四層 E2E 驗證 — PING/PONG 心跳 5s、指數退避重連 | heartbeat monitor, ESP32HID | E2E 心跳驗證 |
| 4 | 2026-07-02 13:34 | workflow_esp32_agent.py | **Layer 2 斷線重連** 真機驗證通過 — `_attempt_reconnect()` | ESP32HID reconnect logic | 斷線重連 E2E |
| 5 | 2026-07-02 13:42 | vision_engine.py, test_vision.py | **Basic L3 三層視覺引擎** 真機全量驗證通過 — UIA + Template Match + Holo VLM | vision_engine.py 全部類 | 三層視覺 E2E |
| 6 | 2026-07-02 13:54 | esp32_agent.py, app-shell.html, mobile.html | **三大 Pro 功能強化** — HTTP API 增強 | HTTP endpoints, dashboard | API 功能驗證 |
| 7 | 2026-07-02 14:06 | stress_test.py | **100 輪壓測通過** — PING + HID + VLM健康檢查 + SQLite 吞量 | stress_test.py 新增 | 100-Round Stress Test |
| 8 | 2026-07-02 14:11 | test_suite.py | **Full Demo 六部分全線通過** — 基礎穩定性/視覺/場景/邊界/統計/壓力 | test_suite.py 新增 | 全面測試套件 |
| 9 | 2026-07-02 14:16 | — | **Audit 100% 通過** — audit.py 審計引擎驗證 | audit.py | 深度審計 |
| 10 | 2026-07-02 14:33 | youtube_to_workflow.py, youtube_to_workflow_demo.py, mobile.html | **YouTube→Workflow + PWA mobile** — 影片下載→關鍵幀→動作分類→Workflow JSON | youtube_to_workflow.py 新增, mobile.html 增強 | YouTube pipeline E2E |
| 11 | 2026-07-02 22:43 | launcher.py, start.bat | **Phase 1: 統一入口 + bat 啟動器** — launcher.py 精簡服務器 + start.bat 自動 venv | 入口層 | Launcher CLI |
| 12 | 2026-07-02 22:45 | audit.py, app-shell.html | **Phase 3: audit dashboard + version API + rebuild** — `/api/version`, `/api/audit/daily`, `/api/audit/deep` | audit.py, esp32_agent.py | Audit API + UI |
| 13 | 2026-07-02 23:02 | app-shell.html | **Audit dashboard 強化** — `run_audit()` JSON API + UI score/phase breakdown | app-shell.html | Audit UI |
| 14 | 2026-07-02 23:03 | esp32_agent.py | **p2: hardware monitor tab** + `/api/hardware` + cumulative action counters | esp32_agent.py | Hardware API |
| 15 | 2026-07-02 23:19 | tray.py, build.py, crash_reporter.py, update.py, installer.iss | **Shell: icon + installer + tray + sqlite stats + crash reporter** | 多檔案批量新增 | 打包/托盤/崩潰 |
| 16 | 2026-07-02 23:26 | esp32_agent.py | **youtube workflow: Dashboard input** + `/api/youtube` + `/api/youtube/status` | esp32_agent.py HTTP API | YouTube API |
| 17 | 2026-07-02 23:35 | license.py, updater.py, docker-compose.yml, docker_build.bat | **batch1+2: updater + docker + i18n + license** — 全部驗證通過 | 多檔案批量新增 | 授權/更新/Docker |
| 18 | 2026-07-02 23:35 | .audit_baseline.json | **update baseline** | .audit_baseline.json | 基線更新 |
| 19 | 2026-07-03 00:15 | esp32_agent.py, app-shell.html | **fix: js syntax error + bare except removal + dep verify** | esp32_agent.py, app-shell.html | 語法/異常修復 |
| 20 | 2026-07-03 00:31 | workflow_esp32_agent.py, esp32_agent.py | **fix: ThreadedHTTPServer + all deps verified + ESP32 COM4 PING confirmed** | 核心模塊 | 服務器線程/依賴 |
| 21 | 2026-07-03 00:31 | — | **cleanup: remove junk dirs** from subagent testing | 專案目錄 | 清理 |
| 22 | 2026-07-03 00:55 | app-shell.html, start.bat | **feat: command input UI + i18n + start.bat pip output visible** | 前端, 啟動腳本 | UI/i18n |
| 23 | 2026-07-03 01:01 | model_router.py, esp32_agent.py, app-shell.html | **feat: dual model router + model status UI + Holo 3.1 auto-detect** (HEAD) | model_router.py 新增, esp32_agent.py 整合, app-shell.html 顯示 | 雙模型路由/切換/狀態 |
| 24 | 2026-07-03 01:01+ | — | *(後續更新在此追加)* | | |
| 24 | 2026-07-05 03:05 | main.py, ptcf_postproc.py, ptcf_codec.py, memory_router.py | **全鏈完工：引擎修復+後處理100%+三層驗收全線綠燈** — `main.py` 分段累加/語言分片(Patch 1+2)；`ptcf_postproc.py` LCS 100%還原+多段拼接(Patch 3)；`ptcf_codec.py` phi_offset/weight/1osc；`memory_router.py` 語言隔離。三層驗收：L1黃金7字×5=100%、L2邊界長句×3=100%、L3全鏈工廠18/18。中英混合混沌+長句分段丟失全部修復 | main.py/ptcf_codec.py/memory_router.py 修改, ptcf_postproc.py 新增 | 三層驗收全線100% PASS |

---

## 提交統計

| 指標 | 數值 |
|------|------|
| 總提交次數 | 24 |
| 初始提交 | 2026-07-01 12:57 (UTC+8) |
| 最新提交 | 2026-07-03 01:01 (UTC+8) |
| 開發週期 | ~36 小時 |
| 活躍分支 | `master` (單分支) |

---

## 歸檔分類

| 類別 | 影響提交 |
|------|---------|
| 🧠 雙模型 | #23 |
| 🖥️ 硬件 HID | #1, #2, #3, #4 |
| 👁️ 視覺引擎 | #1, #5, #22 |
| 🌐 HTTP API | #6, #11, #12, #14, #16 |
| 🔧 工具 | #17, #13, #15 |
| 🧪 測試 | #7, #8, #9 |
| 📦 部署 | #11, #15, #17, #21 |

---

*自動生成 — ESP32 Agent v1.0 修改日誌頭*

## v1.01 — 2026-07-03

| 時間 | 版本 | 參數變更 | avg_recovery | avg_r_t |
|------|------|----------|-------------|---------|
| 2026-07-03T11:49:39 | v1.01 | kappa_0=7.5, gamma_tau=0.3, threshold=0.3, D0=0.005, k_S=4.0 | 96.5% | 0.8750 |

## v9.99 — 2026-07-03

| 時間 | 版本 | 參數變更 | avg_recovery | avg_r_t |
|------|------|----------|-------------|---------|
| 2026-07-03T11:50:57 | v9.99 | kappa_0=8.0, gamma_tau=0.25, threshold=0.28, D0=0.003, k_S=3.5 | 97.2% | 0.9120 |

## v1.01 — 2026-07-03

| 時間 | 版本 | 參數變更 | avg_recovery | avg_r_t |
|------|------|----------|-------------|---------|
| 2026-07-03T11:50:57 | v1.01 | kappa_0=7.0, gamma_tau=0.3, threshold=0.3, D0=0.005, k_S=4.0 | 95.0% | 0.8800 |

## v1.02 — 2026-07-05

| 時間 | 版本 | 參數變更 | avg_recovery | avg_r_t |
|------|------|----------|-------------|---------|
| 2026-07-05T01:39:50 | v1.02 | kappa_0=7.5, gamma_tau=0.3, threshold=0.3, D0=0.005, k_S=4.0 | 65.0% | 0.0000 |

## v1.03 — 2026-07-05

| 時間 | 版本 | 參數變更 | avg_recovery | avg_r_t |
|------|------|----------|-------------|---------|
| 2026-07-05T02:01:46 | v1.03 | kappa_0=7.5, gamma_tau=0.3, threshold=0.3, D0=0.005, k_S=4.0 | 65.0% | 0.0000 |

## v1.04 — 2026-07-05

| 時間 | 版本 | 參數變更 | avg_recovery | avg_r_t |
|------|------|----------|-------------|---------|
| 2026-07-05T02:05:47 | v1.04 | kappa_0=7.5, gamma_tau=0.3, threshold=0.3, D0=0.005, k_S=4.0 | 65.0% | 0.0000 |

## v1.05 — 2026-07-05

| 時間 | 檔案 | 改動摘要 | 影響範圍 | 測試項目 |
|------|------|----------|----------|----------|
| 2026-07-05 | ptcf_codec.py | **方案A頻率集群法** — 新增 `extract_semantic_labels()`、`SEMANTIC_LABEL_THRESHOLD` 常數；`decode_phase_to_semantic()` 新增 `semantic_mode` 參數（預設 False，完全向後兼容） | ptcf_codec.py 解碼管線 | 語義標籤萃取功能 |
| 2026-07-05 | semantic_router.py | **新增語義路由層** — `SemanticRouter` 類 + `extract_semantics()` 快捷函數 + `label_summary()` 摘要工具 | 新增模塊 | 結構化語義輸出 |
