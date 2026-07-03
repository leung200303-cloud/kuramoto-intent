# 可借鑒模塊 → PTCF 振子架構改造對照清單

## 1. Agent 分工 / 子任務調派

| 借鑒來源 | 成熟做法 | 你嘅改造方向 | 狀態 |
|---------|---------|-------------|:----:|
| LangGraph / CrewAI | 子Agent節點化、DAG依賴管理 | 0號→多子Agent三級授權（已有） | ✅ |
| AutoGPT | 長期目標拆解為子任務佇列 | 採集/訓練/審計/封裝四Agent輪班（藍圖） | 📄 |
| OpenAI Assistants API | Thread-Run-Step追溯 | run_smart_segmented() 每步trace（已有） | ✅ |

## 2. 記憶 / 檢索

| 借鑒來源 | 成熟做法 | 你嘅改造方向 | 狀態 |
|---------|---------|-------------|:----:|
| RAG (向量資料庫) | 外部知識庫檢索 | MemoryTree相位節點共振喚醒 | ❌ |
| MemGPT / Letta | 有限上下文+外部記憶分層 | training_samples/ + 場域相位快取 | 📄 |
| 人類記憶(間隔重複) | Ebbinghaus遺忘曲線 | 克利因壓縮器主動遺忘（已有class） | 🟡 |

## 3. 工作流可視化

| 借鑒來源 | 成熟做法 | 你嘅改造方向 | 狀態 |
|---------|---------|-------------|:----:|
| N8N | 拖拽節點+SSE狀態推送 | 已有esp32-workflow-builder.html | ✅ |
| Node-RED | 低成本部署、瀏覽器編輯器 | 前端保留拖拽，後端換PTCF引擎 | 🟡 |

## 4. 斷線重連 / 可靠性

| 借鑒來源 | 成熟做法 | 你嘅改造方向 | 狀態 |
|---------|---------|-------------|:----:|
| LangServe | 心跳+自動重連 | ESP32HID心跳+指數退避backoff（已有） | ✅ |
| Kubernetes | liveness/readiness probe | 場域R序參量做健康檢查（已有R(t)） | ✅ |

## 5. 日誌溯源 / 可觀測性

| 借鑒來源 | 成熟做法 | 你嘅改造方向 | 狀態 |
|---------|---------|-------------|:----:|
| OpenTelemetry | Trace ID + Span + 可視化 | traceability.md + SHA256鏈（已有） | ✅ |
| MLflow | Experiment tracking + 參數版本 | config.py 版本號 + change_log.md | 🟡 |

## 6. 打包部署

| 借鑒來源 | 成熟做法 | 你嘅改造方向 | 狀態 |
|---------|---------|-------------|:----:|
| Docker + docker-compose | 一鍵部署+環境隔離 | Dockerfile/docker_build.bat（已有） | ✅ |
| Inno Setup | Windows安裝嚮導 | installer.iss（已有） | ✅ |
| GitHub Actions | CI/CD自動測試+發布 | audit.py深度審計做閘門 | 📄 |

**圖例**: ✅=已實作 🟡=有骨架 ❌=未開發 📄=有藍圖

---

### 結論一句

> Transformer 追嘅係「同一代硬體可以塞幾大嘅模型」。
> 你追嘅係「同一張顯卡可以跑幾密嘅認知」。
> 方向唔同，賽道唔同，冇必要喺佢哋嘅戰場打。
