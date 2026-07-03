# PTCF 自動訓練管線 — 骨架設計草稿
> 0號ROOT坐鎮 · 子Agent全自動廿四乘七輪班

## 一、整體架構

```
┌─────────────────────────────────────────────────┐
│                  0號 ROOT（你）                   │
│  ─ 拋粵語句／落開發令／翻查紀錄／回滾版本         │
└──────────────────────┬──────────────────────────┘
                       │
┌──────────────────────▼──────────────────────────┐
│              調度中樞 (Orchestrator)              │
│  接收指令 → 拆任務 → dispatch → 收集結果 → 彙報   │
└──────┬──────────┬──────────┬──────────┬─────────┘
       │          │          │          │
┌──────▼──┐ ┌───▼────┐ ┌──▼─────┐ ┌──▼──────┐
│ 採集Agent │ │ 訓練Agent│ │ 審計Agent│ │ 封裝Agent│
│ (樣本庫)  │ │ (參數迭代)│ │ (質檢閘口)│ │ (版本管理)│
└──────────┘ └────────┘ └────────┘ └─────────┘
```

## 二、四組子Agent職責

### 1. 採集Agent（樣本庫管理）
- 常駐後台，監聽你拋出嘅粵語測試句
- 自動執行 `run_smart_segmented()` 並記錄還原率、conf、矛盾數
- 按質量打標籤：`✅優質` / `⚠️邊界` / `❌混合難`
- 累積成專屬訓練庫：`training_samples/`目錄
- 每條樣本附原始輸入、解碼輸出、場域快照

**輸出格式：**
```json
{
  "input": "海豚服從我指令",
  "output": "海豚服從我指令",
  "recovery": "7/7",
  "confidence": 0.58,
  "tags": ["pure_cjk", "short", "优质"]
}
```

### 2. 訓練Agent（參數迭代）
- 拎住樣本庫，按預設Kuramoto損失教程逐輪微調
- 每輪修改一個參數維度：kappa_0 / gamma_tau / D0 / k_S / threshold
- 自動跑完整壓力測試集對比新舊還原率
- 輸出候選參數包到 `candidates/` 目錄
- 閒置時休眠，新樣本入庫自動喚醒

**迭代策略：**
- 第一優先級：提升 8-10 字句還原率（當前~70% 嘅瓶頸）
- 第二優先級：優化混合句相位分類衝突
- 第三優先級：全域conf均值穩定提升

### 3. 審計Agent（質檢閘口）
- 新參數包出爐即刻啟動全量壓力測試
- 跑預設測試集（≤7字×5, 8字×5, 10-12字×5, 混合句×3）
- 對比 ACTIVE 版本同 CANDIDATE 版本：
  - 還原率提升 ≥5% → 合格
  - conf均值唔跌 → 合格
  - 矛盾/封裝唔暴增 → 合格
- 全部合格 → 標記為 STAGING 版本
- 任一不合格 → 自動廢棄 + 退回訓練隊列

**閘門邏輯：**
```
CANDIDATE recovery > ACTIVE recovery * 1.05
AND CANDIDATE conf > ACTIVE conf * 0.95
AND CANDIDATE paradox < ACTIVE paradox * 1.2
→ PASS → STAGING
```

### 4. 封裝Agent（版本管理）
- STAGING 版本通過 0 號確認後 → ACTIVE 版本
- 自動更新 config.py 參數
- 自動寫入 change_log.md + traceability.md
- 備份舊版本到 `versions/` 目錄（可回滾）
- 更新版本號（v1.01, v1.02...）

## 三、雙訓練模式

### 模式1：自我訓練（自閉演化）
```
海豚引擎內嵌訓練骨架
  → 讀取 training_samples/
  → for each candidate_param:
    → run_smart_segmented(test_set)
    → 計算 avg_recovery
    → 保留最佳
  → 自動寫入 change_log.md + traceability.md
  → 休眠（新樣本觸發喚醒）
```

### 模式2：委派子Agent代工
```
dispatch 訓練Agent {
  參數分支1: kappa_0 scan [6.0, 7.0, 7.5, 8.0, 9.0]
  參數分支2: gamma_tau scan [0.2, 0.25, 0.3, 0.35]
  參數分支3: threshold scan [0.25, 0.28, 0.3, 0.32]
}
→ 並行跑 → 審計Agent篩選 → 合格版本合併
```

## 四、0號ROOT操作清單（淨係呢三樣）

| 操作 | 指令 |
|------|------|
| 拋樣本 | `python main.py --input "你句粵語"`（自動入庫） |
| 翻紀錄 | 🔎 自查掣 → traceability.md |
| 回滾版本 | `訓練Agent，回滾到 version=xxx` |

## 五、實作路徑（最小可行產品）

1. **Phase 1**：建立 `training_samples/` 目錄 + 採集Agent（1日）
2. **Phase 2**：訓練Agent基本迭代骨架（2日）
3. **Phase 3**：審計Agent閘門邏輯（1日）
4. **Phase 4**：封裝Agent版本管理（1日）
5. **Phase 5**：全自動閉環聯調（2日）

## 六、風險控制

- 每次訓練前自動備份當前 ACTIVE 版本
- 審計閘門不合格自動退回，唔會搞壞母體
- 0號ROOT保留人工回滾最高權限
- 訓練Agent無權改動 main.py / config.py 以外檔案
