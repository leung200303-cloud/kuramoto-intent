# 方案A：頻率集群法（最小改動）
> 輕量語義萃取骨架候選方案 — P2 訓練Agent

---

## 一、設計原理

以 **DBSCAN_EPSILON** 為唯一控制旋鈕，在 `decode_phase_to_semantic()` 現有 DBSCAN 聚類基礎上，修改聚類邏輯使其輸出 **語義標籤**（而非完整句子重建），從而將相位場狀態映射到語義類別空間。

**核心思想**：Kuramoto 場的相位聚類數量、聚類內平均頻率、相干度三者構成一個低維語義指紋，直接用指紋查詢語義碼本即可得出標籤，無需 token 級重建。

---

## 二、Dataflow 圖（文字版）

```
輸入: phi (相位), omega (頻率), K_local (耦合矩陣)
  │
  ├─ Step 1: analyze_synchrony()
  │     │
  │     ├─ R_local = |<e^{iφ}>|  (全局同步度)
  │     ├─ phase_clusters = 相位差距 > π/3 的分組數
  │     └─ locked_fraction = 鎖相振子比例
  │
  ├─ Step 2: detect_semantic_clusters(phi, omega, K_local, EPSILON)
  │     │
  │     ├─ 修改點 A：epsilon = DBSCAN_EPSILON × 2（更大半徑 → 更少聚類 → 更粗粒度語義）
  │     ├─ 修改點 B：epsilon = DBSCAN_EPSILON × 0.5（更小半徑 → 更多聚類 → 更細粒度語義）
  │     └─ 輸出: List[SemanticCluster] {center_freq, coherence, band_dominance, n_oscillators}
  │
  ├─ Step 3: extract_semantic_labels()  ← 新函數
  │     │
  │     ├─ 按 band_dominance 聚合聚類
  │     │   - alpha 簇 → "entity_label"
  │     │   - beta  簇 → "operation_label"
  │     │   - gamma 簇 → "control_label"
  │     │   - mixed 簇 → "relation_label"
  │     │
  │     ├─ coherence → confidence_weight
  │     │   - coherence > 0.7 → 高置信度標籤
  │     │   - coherence 0.3~0.7 → 中置信度標籤
  │     │   - coherence < 0.3 → "uncertain"
  │     │
  │     └─ 輸出: List[{"label": str, "confidence": float, "band": str}]
  │
  └─ Step 4: 輸出語義標籤列表（取代原格式化的完整句子）
```

---

## 三、修改文件清單

| 文件 | 修改類型 | 具體變更 |
|------|---------|---------|
| `ptcf_codec.py` | **新增函數** | 新增 `extract_semantic_labels()`，將 SemanticCluster → 語義標籤列表 |
| `ptcf_codec.py` | **修改函數** | 在 `decode_phase_to_semantic()` 內添加分支：當 `semantic_mode=True` 時跳過 frequency_to_semantics 和 token 映射，直接輸出語義標籤 |
| `ptcf_codec.py` | **新增常數** | 新增 `SEMANTIC_LABEL_THRESHOLD` = `{"entity": 0.5, "operation": 0.4, "control": 0.6, "relation": 0.45}` |
| `main.py` | **參數傳遞** | `PTCFEngine.step()` 新增參數 `semantic_mode=False`，傳遞給 `decode_phase_to_semantic()` |
| `main.py` | **輸出分支** | 當 `semantic_mode=True` 時，`format_decoded_output()` 按標籤格式輸出 |

**總改動量**：約 **80-120 行** Python 代碼（純新增為主，零破壞性改動）

---

## 四、預期語義萃取效果

### 輸入 → 輸出示例

**輸入**：「請幫我查詢今天的股價數據」
```
[Kuramoto場演化20步後]

→ 語義標籤輸出（semantic_mode=True）:
  [
    {"label": "query",      "confidence": 0.87, "band": "alpha",  "n_osc": 5},
    {"label": "data",       "confidence": 0.76, "band": "alpha",  "n_osc": 3},
    {"label": "analyze",    "confidence": 0.72, "band": "beta",   "n_osc": 4},
    {"label": "entity",     "confidence": 0.45, "band": "alpha",  "n_osc": 2},
  ]

→ 語義摘要：查詢操作 + 數據實體 (置信度: 0.76)
```

**輸入**：「如果溫度超過30度就關閉空調」
```
→ 語義標籤輸出:
  [
    {"label": "if",         "confidence": 0.91, "band": "beta-gamma", "n_osc": 3},
    {"label": "compare",    "confidence": 0.68, "band": "beta",       "n_osc": 2},
    {"label": "control",    "confidence": 0.83, "band": "gamma",      "n_osc": 4},
  ]

→ 語義摘要：條件控制 + 比較操作 (置信度: 0.83)
```

### EPSILON 粒度控制效果

| DBSCAN_EPSILON 倍率 | 聚類數 | 語義粒度 | 適用場景 |
|--------------------|--------|---------|---------|
| × 2.0 (大) | 1-2 個 | 粗糙（僅區分主體/操作） | 快速語義分類 |
| × 1.0 (默認) | 2-4 個 | 中等（實體+操作+關係） | 通用語義萃取 |
| × 0.5 (小) | 4-8 個 | 精細（逐 token 語義） | 精確語義分析 |

---

## 五、最小改動量評估

### 優點
1. **零新依賴** — 完全復用現有 DBSCAN 和語義碼本
2. **向後兼容** — `semantic_mode=False` 默認值完全保留原有行為
3. **參數可控** — 單一參數 EPSILON 控制粒度，易於調參
4. **低計算量** — 無需額外模型推理，無需訓練

### 缺點
1. **標籤多樣性受限** — 標籤只能從 `SEMANTIC_CODEBOOK` 的 17 個條目選取
2. **對相位噪聲敏感** — 當 R < 0.3 時聚類不穩定，標籤置信度低
3. **無時序信息** — 只使用瞬時相位快照，不跟踪演化軌跡

### 改動量評分

| 維度 | 評分 (1-5, 1=最小) |
|------|-------------------|
| 代碼改動量 | ★★★★☆ (1) — 純新增 80-120 行 |
| 架構侵入性 | ★★★★★ (1) — 零架構變更 |
| 回歸風險 | ★★★★★ (1) — 默認行為完全保留 |
| 效果提升 | ★★☆☆☆ (3) — 從句子重建轉為標籤輸出，信息密度提升 |

**總評：最小改動方案，適合快速驗證 Kuramoto 場的語義湧現能力**
