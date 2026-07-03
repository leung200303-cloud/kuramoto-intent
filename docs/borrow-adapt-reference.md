# 可借鑒模塊 → PTCF 振子架構改造對照清單

核心原則：外邊成熟工程流程、調度、監控思路直接參考；核心推演內核全程替換為Kuramoto相位振子場，唔照搬Transformer向量/注意力邏輯

---

## 1. Agent 分工 / 子任務調派

| 借鑒來源 | 成熟做法 | 你嘅改造方向 | 狀態 | 示例（你嘅真實場景） |
|---------|---------|-------------|:----:|--------------------|
| LangGraph / CrewAI | 子Agent節點化、DAG依賴管理 | 0號ROOT→多子Agent三級授權體系，現有實現 | ✅ | `delegate_task` 派 3 組子Agent 並行修串口+雙模型+稽核，各自交草稿你簽批 |
| AutoGPT | 長目標拆分多階段任務佇列 | 採集/訓練/審計/封裝四大Agent廿四小時輪班，完整藍圖寫好未落地 | 📄 | 自動訓練管線：採集Agent收粵語句 → 訓練Agent調參 → 審計Agent跑測試集 → 封裝Agent寫config.py |
| OpenAI Assistants API | Thread-Run-Step 全鏈路執行追溯 | run_smart_segmented()逐段演算軌跡寫入traceability.md，已實現 | ✅ | `run_smart_segmented("海豚服從我指令")` — 每段 20 步演化，每步 R(t)/S(φ)/P(x) 全部入 trace |

## 2. 記憶 / 長上下文認知

| 借鑒來源 | 成熟做法 | 你嘅改造方向 | 狀態 | 示例（你嘅真實場景） |
|---------|---------|-------------|:----:|--------------------|
| RAG向量資料庫 | 外部文本檢索召回 | 捨棄向量嵌入，改用MemoryTree相位節點共振匹配喚醒舊認知 | ❌ | 而家每次 Engine 重建，舊句相位唔保留。將來 MemoryTree 可以一句「海豚聽我吩咐」共振喚醒上次「乖跟足指令」嘅振子軌跡 |
| MemGPT / Letta | 長短文分層緩存、上下文窗口切分 | 訓練樣本庫分類存儲 + 高頻語義相位快取模塊 | 📄 | `training_samples/` 分類存：優質樣本（還原100%）、邊界樣本（8字87%）、難樣本（混合句30%），各自標籤 |
| 人類間隔重複記憶 | 艾賓浩斯遺忘曲線優化留存 | 克利因壓縮器自動衰減低價值相位，已有完整類別 | 🟡 | 低頻粵語字「乜」嘅相位特徵若 7 日未出現，自動摺入克利因背景曲率，騰出振子容量畀高頻字 |

## 3. 工作流可視化編輯

| 借鑒來源 | 成熟做法 | 你嘅改造方向 | 狀態 | 示例（你嘅真實場景） |
|---------|---------|-------------|:----:|--------------------|
| N8N | 拖拽節點 + SSE實時狀態推送 | esp32-workflow-builder.html 前端頁面已完成 | ✅ | ESP32 Workflow Builder 拖「PING ESP32」節點 → 「MOVE(500,500)」節點 → SSE 推送實時相位 R(t)=0.94 到 Dashboard |
| Node-RED | 輕量瀏覽器編輯、低成本部署 | 保留拖拽操作介面，後端執行引擎替換成PTCF振子解碼 | 🟡 | Workflow Builder 前端拖「粵語輸入」節點，後端唔行 Node.js，行 PTCF `run_smart_segmented()` 解碼 |

## 4. 斷線重連 & 系統穩健性

| 借鑒來源 | 成熟做法 | 你嘅改造方向 | 狀態 | 示例（你嘅真實場景） |
|---------|---------|-------------|:----:|--------------------|
| LangServe | 心跳包偵測、指數退避自動重連 | ESP32 HID硬體心跳監控，斷線自動重試邏輯已寫 | ✅ | COM4 斷線 → `workflow_esp32_agent.py` 指數退避：1s→2s→4s→8s→16s，最多等 30s，唔會瘋狂轟 USB |
| Kubernetes | 存活/就緒探針健康檢查 | 透過振子場R(t)序參量判斷引擎運行狀態，原生實現 | ✅ | 60 步推演完 check `R(t)=0.98 > 0.5` → 場健康；若 `R(t)<0.2`（混沌相）→ 自動重啟 Engine 重置振子場 |

## 5. 日誌溯源 & 全鏈可觀測

| 借鑒來源 | 成熟做法 | 你嘅改造方向 | 狀態 | 示例（你嘅真實場景） |
|---------|---------|-------------|:----:|--------------------|
| OpenTelemetry | TraceID、Span分段追蹤 | traceability.md + SHA256版本鏈記錄每輪相位演算細節 | ✅ | 每次 `run_smart_segmented()` 自動生成 batch ID `PTCF_20260702_213936_632...`，SHA256 鏈駁落 traceability.md 對應段落 |
| MLflow | 實驗批次管理、參數版本對比 | config.py版本遞進機制 + change_log.md迭代記錄 | 🟡 | 訓練Agent 出 `candidate_kappa=7.5_gamma=0.3` 對比 `candidate_kappa=8.0_gamma=0.25`，審計Agent 自動揀還原率高嘅入 `config.py` |

## 6. 打包、自動化部署

| 借鑒來源 | 成熟做法 | 你嘅改造方向 | 狀態 | 示例（你嘅真實場景） |
|---------|---------|-------------|:----:|--------------------|
| Docker + docker-compose | 容器隔離、一鍵啟動環境 | Dockerfile + docker_build.bat 腳本完備 | ✅ | `docker_build.bat` 一鍵打包 Python 3.11-slim + pyserial + opencv，ESP32 串口 mount 入 container，port 8080 對外 |
| Inno Setup | Windows一體安裝嚮導 | installer.iss 安裝配置文件已存在 | ✅ | `iscc installer.iss` → `dist/ESP32_Agent_Setup_v1.0.0.exe`，65MB 一鍵裝到 Program Files |
| GitHub Actions | CI/CD自動測試、批量發布 | audit.py深度審計作為版本發布閘門，規劃藍圖 | 📄 | PR merge 前自動 `python audit.py --deep`，測試集全部 PASS 先准合併，fail 自動 comment 邊個模塊出問題 |

### 圖例說明
- ✅ = 完整開發可用
- 🟡 = 已有基礎骨架，待補全細節
- ❌ = 暫未開發，僅有設計思路
- 📄 = 文檔藍圖齊全，未編寫執行代碼

---

## 核心定位對比（總結重點）

**市面Transformer大模型研發邏輯：** 同一套硬體資源，追求塞入愈龐大參數、愈多通用知識，靠堆規模換表現，受平方級注意力算力枷鎖限制，記憶一多運算速度急跌。

**PTCF Kuramoto振子引擎研發邏輯：** 同一套硬體資源，追求更高密度、更高精準度嘅私人認知沉澱；線性相位演化唔怕記憶庫膨脹，速度同記憶可以同步拉滿。

兩者底層數學架構完全唔同，唔需要跟隨大模型嘅競賽標準比拼，專攻邊緣離線、粵語指令、硬體自動化、本地全自動迭代賽道天然佔優。

---

## 項目目錄結構

```
E:\hermes-visual-demo\
├── PTCF_Source/           # 核心自家Kuramoto振子認知引擎（非Transformer、無注意力機制）
├── docs/
│   ├── auto-training-pipeline.md   # 廿四小時無人自動訓練管線完整藍圖
│   └── borrow-adapt-reference.md   # 第三方模塊借鑒改造對照清單（本文檔）
├── traceability.md        # 全鏈路演算、參數調校溯源記錄
└── config.py              # 黃金相位參數一鍵載入配置檔
```

### 項目基礎資訊
- 提交記錄：26 commits
- 子代理任務模塊：35+
- 整體打磨工時：10 小時

完整 git log 摘要：
```
1d4630a docs: final polish — consistent heading levels + positioning text
18ce806 docs: polished borrow-adapt — unified tone, clearer status markers
cb27aee docs: refined borrow-adapt reference + positioning comparison
a04bd8d docs: borrow-adapt reference — skeleton swap strategy
bbee0c4 docs: auto-training pipeline blueprint
190b518 docs: PTCF final archive — params, boundaries, todos
... +21 more commits
```
