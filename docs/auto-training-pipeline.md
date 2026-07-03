# PTCF 自動訓練管線 — 可執行規格書
> 0號ROOT坐鎮 · 四Agent廿四小時無人輪班 · 版本自動迭代

---

## 一、檔案結構

```
E:\hermes-visual-demo\
├── training_samples/            # 採集Agent寫入
│   ├──优质/                     # 還原≥90% 樣本
│   ├──边界/                     # 還原60-89% 樣本
│   └──困难/                     # 混合句 / 還原<60% 樣本
├── candidates/                  # 訓練Agent輸出
│   ├── candidate_001.json       # 候選參數包
│   ├── candidate_002.json
│   └── ...
├── versions/                    # 封裝Agent管理
│   ├── v1.00/                   # 初始版本
│   ├── v1.01/                   # 升級版本
│   └── active/ → v1.01         # 當前生效版本 symlink
├── training_log.json            # 訓練Agent運行日誌
├── audit_trail.json             # 審計Agent決策記錄
├── config.py                    # 封裝Agent更新（黃金參數）
├── change_log.md                # 封裝Agent更新（版本記錄）
└── traceability.md              # 封裝Agent更新（溯源補充）
```

---

## 二、四Agent合約（Input / Process / Output）

### 1. 採集Agent

| 項目 | 內容 |
|------|------|
| **觸發** | `delegate_task(goal="採集Agent: 搜集新樣本")` |
| **Input** | `training_samples/` 目錄 + 當前 Engine 實例 |
| **Process** | 1. 讀取 `training_samples/` 現有樣本清單<br>2. 執行 5 條預設測試句 + 用戶最新輸入（如有）<br>3. `run_smart_segmented()` 每句跑一次<br>4. 按還原率分類存檔 |
| **Output** | 新樣本 `.json` 寫入對應 `优质/边界/困难` 子目錄 |
| **頻率** | 每次新句輸入後自動觸發；閒置每 6 小時跑一次預設集 |

**樣本格式：**
```json
{
  "id": "sample_20260703_001",
  "input": "海豚服從我指令",
  "output": "海豚服從我指令",
  "recovery": "7/7",
  "recovery_pct": 100.0,
  "confidence": 0.5819,
  "R": 0.9778,
  "paradox": 8,
  "tags": ["pure_cjk", "short", "优质"],
  "timestamp": "2026-07-03T23:00:00Z",
  "config_snapshot": {"kappa_0": 7.5, "gamma_tau": 0.3, "threshold": 0.3}
}
```

### 2. 訓練Agent

| 項目 | 內容 |
|------|------|
| **觸發** | `delegate_task(goal="訓練Agent: 迭代參數", context={base_params, scan_range})` |
| **Input** | `training_samples/` 優質+邊界樣本 + 當前 `config.py` |
| **Process** | 1. 從 `training_samples/` 抽測試集（優質×10 + 邊界×5）<br>2. 對每個候選參數：修改 config → 跑測試集 → 記錄 avg_recovery<br>3. 排序保留 Top 3<br>4. 輸出候選參數包 |
| **Output** | `candidates/candidate_NNN.json` |
| **掃描範圍預設** | `kappa_0`: [6.0, 7.0, 7.5, 8.0, 9.0]<br>`gamma_tau`: [0.2, 0.25, 0.3, 0.35, 0.4]<br>`threshold`: [0.25, 0.28, 0.3, 0.32, 0.35]<br>`D0`: [0.003, 0.005, 0.008]<br>`k_S`: [3.0, 3.5, 4.0, 4.5] |

**候選包格式：**
```json
{
  "candidate_id": "candidate_042",
  "params": {"kappa_0": 7.5, "gamma_tau": 0.3, "threshold": 0.3, "D0": 0.005, "k_S": 4.0},
  "test_results": {"avg_recovery": 85.3, "avg_conf": 0.52, "avg_paradox": 12},
  "parent_version": "v1.00"
}
```

### 3. 審計Agent

| 項目 | 內容 |
|------|------|
| **觸發** | 新 `candidates/candidate_NNN.json` 寫入後自動 |
| **Input** | `candidates/candidate_NNN.json` + ACTIVE config |
| **Process** | 1. 用 CANDIDATE 參數跑完整測試集（~23條）<br>2. 對比 ACTIVE 版本數據<br>3. 閘門判斷：recovery↑≥5% AND conf↓<5% AND paradox↑<20%<br>4. 合格 → STAGING；不合格 → 廢棄 + 寫原因入 audit_trail |
| **Output** | `audit_trail.json` 新記錄 |
| **拋棄原因記錄** | `{"candidate_id": "042", "verdict": "FAIL", "reason": "recovery +2% < +5% threshold"}` |

### 4. 封裝Agent

| 項目 | 內容 |
|------|------|
| **觸發** | `audit_trail.json` 出現新 STAGING 記錄後 |
| **Input** | 對應嘅 CANDIDATE 參數包 + 審計報告 |
| **Process** | 1. 拷貝現有 `config.py` 到 `versions/v{舊版}/`<br>2. 用新參數覆蓋 `config.py`<br>3. 更新 `change_log.md`（時間/參數變更/還原率變化）<br>4. 更新 `traceability.md` 補訓練記錄<br>5. 更新 `versions/active/` symlink<br>6. 遞交摘要俾 0 號 ROOT |
| **Output** | 更新 config.py / change_log.md / traceability.md |

---

## 三、dispatch 調度範式

### 首次啟用
```
dispatch 採集Agent {
  目標: 建立初始 training_samples/
  用 config.py 黃金參數跑預設測試集（7條）
}
→ 採集完成 → dispatch 訓練Agent
```

### 日常迭代
```
dispatch 訓練Agent {
  參數掃描: [kappa_0, gamma_tau, threshold]
  優先級: 提升 8-10字還原率
}
→ 候選參數包出爐 → 自動觸發審計Agent
→ 合格 → 自動觸發封裝Agent → 0號確認
→ 不合格 → 廢棄，訓練Agent 下一輪
```

### 0號ROOT 手動干預
```
訓練Agent，回滾到 version=v1.00
訓練Agent，鎖定 kappa_0=7.5 唔掃
訓練Agent，呢個 candidate_042 直接 promotion
```

---

## 四、與現有系統整合點

| 現有模塊 | 整合方式 |
|---------|---------|
| `config.py` · `PTCFConfig` | 封裝Agent直接更新值後 write |
| `change_log.md` | 封裝Agent append 新記錄 |
| `traceability.md` | 封裝Agent append 訓練段落 |
| `audit.py` | 審計Agent import 並 call `run_audit(deep=True)` |
| `main.py` · `run_smart_segmented()` | 採集/訓練/審計共用 |
| `ptcf_math.py` · `PTCFDefaults` | 訓練Agent 修改參數後重建 Engine |

---

## 五、實作 Phase 劃分

| Phase | 內容 | 預計工時 | 交付物 |
|-------|------|---------|--------|
| **P1** | `training_samples/` 目錄 + 採集Agent 骨架 | 1 日 | 可自動收樣本 |
| **P2** | 訓練Agent 參數掃描 + candidates 輸出 | 2 日 | 可自動出候選包 |
| **P3** | 審計Agent 閘門邏輯 + audit_trail | 1 日 | 可自動篩選 |
| **P4** | 封裝Agent 版本管理 + config.py 更新 | 1 日 | 可自動升級 |
| **P5** | 全閉環聯調 + 0號ROOT確認介面 | 2 日 | 無人管線 ready |
