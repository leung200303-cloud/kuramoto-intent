# 可借鑒模塊 → PTCF 振子架構改造對照清單

核心原則：外邊成熟工程流程、調度、監控思路直接參考；核心推演內核全程替換為Kuramoto相位振子場，唔照搬Transformer向量/注意力邏輯

---

## 1. Agent 分工 / 子任務調派

| 借鑒來源 | 成熟做法 | 你嘅改造方向 | 狀態 |
|---------|---------|-------------|:----:|
| LangGraph / CrewAI | 子Agent節點化、DAG依賴管理 | 0號ROOT→多子Agent三級授權體系，現有實現 | ✅ |
| AutoGPT | 長目標拆分多階段任務佇列 | 採集/訓練/審計/封裝四大Agent廿四小時輪班，完整藍圖寫好未落地 | 📄 |
| OpenAI Assistants API | Thread-Run-Step 全鏈路執行追溯 | run_smart_segmented()逐段演算軌跡寫入traceability.md，已實現 | ✅ |

## 2. 記憶 / 長上下文認知

| 借鑒來源 | 成熟做法 | 你嘅改造方向 | 狀態 |
|---------|---------|-------------|:----:|
| RAG向量資料庫 | 外部文本檢索召回 | 捨棄向量嵌入，改用MemoryTree相位節點共振匹配喚醒舊認知 | ❌ |
| MemGPT / Letta | 長短文分層緩存、上下文窗口切分 | 訓練樣本庫分類存儲 + 高頻語義相位快取模塊 | 📄 |
| 人類間隔重複記憶 | 艾賓浩斯遺忘曲線優化留存 | 克利因壓縮器自動衰減低價值相位，已有完整類別 | 🟡 |

## 3. 工作流可視化編輯

| 借鑒來源 | 成熟做法 | 你嘅改造方向 | 狀態 |
|---------|---------|-------------|:----:|
| N8N | 拖拽節點 + SSE實時狀態推送 | esp32-workflow-builder.html 前端頁面已完成 | ✅ |
| Node-RED | 輕量瀏覽器編輯、低成本部署 | 保留拖拽操作介面，後端執行引擎替換成PTCF振子解碼 | 🟡 |

## 4. 斷線重連 & 系統穩健性

| 借鑒來源 | 成熟做法 | 你嘅改造方向 | 狀態 |
|---------|---------|-------------|:----:|
| LangServe | 心跳包偵測、指數退避自動重連 | ESP32 HID硬體心跳監控，斷線自動重試邏輯已寫 | ✅ |
| Kubernetes | 存活/就緒探針健康檢查 | 透過振子場R(t)序參量判斷引擎運行狀態，原生實現 | ✅ |

## 5. 日誌溯源 & 全鏈可觀測

| 借鑒來源 | 成熟做法 | 你嘅改造方向 | 狀態 |
|---------|---------|-------------|:----:|
| OpenTelemetry | TraceID、Span分段追蹤 | traceability.md + SHA256版本鏈記錄每輪相位演算細節 | ✅ |
| MLflow | 實驗批次管理、參數版本對比 | config.py版本遞進機制 + change_log.md迭代記錄 | 🟡 |

## 6. 打包、自動化部署

| 借鑒來源 | 成熟做法 | 你嘅改造方向 | 狀態 |
|---------|---------|-------------|:----:|
| Docker + docker-compose | 容器隔離、一鍵啟動環境 | Dockerfile + docker_build.bat 腳本完備 | ✅ |
| Inno Setup | Windows一體安裝嚮導 | installer.iss 安裝配置文件已存在 | ✅ |
| GitHub Actions | CI/CD自動測試、批量發布 | audit.py深度審計作為版本發布閘門，規劃藍圖 | 📄 |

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
18ce806 docs: polished borrow-adapt — unified tone, clearer status markers
cb27aee docs: refined borrow-adapt reference + positioning comparison
a04bd8d docs: borrow-adapt reference — skeleton swap strategy
bbee0c4 docs: auto-training pipeline blueprint
190b518 docs: PTCF final archive — params, boundaries, todos
... +21 more commits
```
