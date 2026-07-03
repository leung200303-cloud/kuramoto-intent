# PTCF 自動訓練管線 — 可執行規格書

> 0號ROOT坐鎮 · 四Agent廿四小時無人輪班 · 版本自動迭代

---

## 一、檔案結構

```
E:\hermes-visual-demo\
├── training_samples/            # 採集Agent寫入樣本庫
│   ├── 优质/                     # 還原≥90% 標準短句樣本
│   ├── 边界/                     # 還原60-89% 輕微歧義語句
│   └── 困难/                     # 中英混合、長句、還原<60% 難例
├── candidates/                  # 訓練Agent輸出候選參數包
│   ├── candidate_001.json
│   ├── candidate_002.json
│   └── ...
├── versions/                    # 封裝Agent版本存檔庫
│   ├── v1.00/                   # 初始穩定基底版本
│   ├── v1.01/                   # 迭代升級版本
│   └── active/ → v1.01         # 軟鏈接指向當前生效版本
├── training_log.json            # 訓練Agent全流程運行日誌
├── audit_trail.json             # 審計Agent質檢判斷記錄
├── config.py                    # 封裝Agent自動更新黃金相位參數
├── change_log.md                # 封裝Agent同步更新版本迭代記錄
└── traceability.md              # 封裝Agent補充每版演算溯源鏈
```

---

## 二、四Agent合約（Input / Process / Output）

### 1. 採集Agent

| 項目 | 內容 |
|------|------|
| **觸發** | `delegate_task(goal="採集Agent: 搜集新樣本")` |
| **Input** | `training_samples/` 現有樣本清單 + 當前PTCF引擎實例 |
| **Process** | 1. 掃描現存樣本，避免重複採集<br>2. 自動執行5條標準測試句 + 用戶最新輸入指令<br>3. 呼叫`run_smart_segmented()`完成相位解碼演算<br>4. 按還原百分比自動分類歸檔 |
| **Output** | 生成標準JSON樣本檔，存入對應`优质/边界/困难`子目錄 |
| **執行頻率** | 每一次手動輸入粵語指令後即時觸發；閒置狀態每6小時完整跑一次標準測試集 |

**單條樣本標準JSON格式**
```json
{
  "id": "sample_20260703_001",
  "input": "海豚服從我指令",
  "output": "海豚服從我指令",
  "recovery": "7/7",
  "recovery_pct": 100.0,
  "confidence": 0.5819,
  "phase_sync_score": 0.92,
  "scene_tag": "pure_cantonese_short",
  "level_tag": "优质",
  "timestamp": "2026-07-03T15:32:11",
  "engine_version": "v1.00"
}
```

### 2. 訓練Agent

| 項目 | 內容 |
|------|------|
| **觸發** | 採集Agent累計新增20條樣本 / 0號ROOT手動下達訓練指令 |
| **Input** | `training_samples/` 全量樣本 + 當前active版本config參數 |
| **Process** | 1. 分層抽取優質樣本作為主訓練集，困難樣本作懲罰約束<br>2. 掃描耦合係數、尾部boost、分段閾值多維參數空間<br>3. 迭代演算每組參數對應整體平均還原率、R(t)穩定度<br>4. 保留前3組綜合表現最佳配置輸出候選包 |
| **Output** | `candidates/candidate_xxx.json` 候選參數包，寫入訓練日誌 |
| **執行頻率** | 樣本累積達標自動喚醒；閒置每日凌晨2點全量重訓一次 |

**候選參數包結構示例**
```json
{
  "candidate_id": "candidate_001",
  "base_version": "v1.00",
  "params": {
    "coupling_strength": 0.72,
    "tail_boost_factor": 1.35,
    "segment_threshold": 0.41,
    "r_min_stable": 0.8
  },
  "avg_recovery": 96.2,
  "avg_r_t": 0.86,
  "test_sample_count": 127,
  "generate_time": "2026-07-03T16:10:45"
}
```

### 3. 審計Agent（版本質檢閘門）

| 項目 | 內容 |
|------|------|
| **觸發** | 訓練Agent輸出新候選參數包後自動調度 |
| **Input** | `candidates/` 候選參數 + audit.py深度審計腳本 + 舊版基線數據 |
| **Process** | 1. 載入候選參數臨時啟動PTCF引擎<br>2. 跑完整壓力測試集：短句、長句、中英混合邊界案例<br>3. 對比舊版基線：平均還原率、相位穩定性、推論延遲三項指標<br>4. 判斷規則：整體還原提升≥2% 且無崩潰、無嚴重曲解才算合格 |
| **Output** | 合格候選標記待封裝；不合格直接丟棄，記錄失敗原因至`audit_trail.json` |
| **執行頻率** | 每產生一組候選參數必執行，不可跳過 |

### 4. 封裝Agent（版本管理與更新）

| 項目 | 內容 |
|------|------|
| **觸發** | 審計Agent判定候選參數合格後觸發 |
| **Input** | 合格candidate參數包、當前active版本檔案、change_log.md、traceability.md |
| **Process** | 1. 版本號遞進（v1.00 → v1.01）<br>2. 複製整套運行環境至`versions/新版目錄`<br>3. 覆蓋更新全局`config.py`黃金參數<br>4. 追加版本更新記錄至change_log.md<br>5. 補充本版全鏈演算軌跡至traceability.md，生成SHA256溯源鏈<br>6. 切換active軟鏈接指向新版本 |
| **Output** | 完整可部署新版本、更新全部配置與文檔、輸出版本完畢通知至0號ROOT |
| **執行頻率** | 僅審計通過後執行 |

---

## 三、調度執行範式

### 場景1：首次啟動整套管線

1. 0號ROOT下達全局指令：`啟動四Agent自動訓練管線`
2. 調度中樞順序喚起採集Agent，生成基礎樣本庫
3. 樣本積累完畢派發訓練Agent產生首批候選參數
4. 審計Agent完成質檢，合格則封裝Agent輸出v1.01迭代版本
5. 完成後推送摘要訊息回覆0號ROOT，記錄完整流程日誌

### 場景2：日常自動迭代（無人手干預）

閒置計時器到點 → 採集Agent補充測試樣本 → 樣本數量達標觸發訓練 → 審計把關 → 合格自動升級版本，全程無需介入。

### 場景3：0號ROOT手動干預

- 強制重訓：手動調度訓練Agent忽略樣本數量限制直接重跑
- 版本回滾：指令封裝Agent切換active鏈接回舊版本
- 單獨審計：指定某個候選包強制執行audit.py測試

---

## 四、系統整合關聯點

1. **config.py**：封裝Agent唯一合法寫入入口，其餘模塊只讀不修改
2. **audit.py**：審計Agent依賴核心質檢腳本，所有版本發布強制閘門
3. **traceability.md / change_log.md**：每次版本迭代自動追加記錄，維持完整溯源鏈
4. **PTCF_Source核心引擎**：採集、訓練兩個Agent共用演算底層，參數隔離互不衝突

---

## 五、分階段實作規劃

- **P1**（1日內完成）：調度中樞 + 採集Agent完整邏輯，樣本分類存檔功能落地
- **P2**（2日內完成）：訓練Agent參數掃描迭代模塊，輸出標準候選json包
- **P3**（3日內完成）：審計Agent綁定audit.py，實現自動對比基線判斷閘門
- **P4**（5日內完成）：封裝Agent版本打包、文檔自動更新、軟鏈切換邏輯
- **P5**（7日總結）：全鏈閉環測試，二十四小時無人運行穩定性驗收
