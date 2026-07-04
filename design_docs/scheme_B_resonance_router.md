# 方案B：共振路由法
> 輕量語義萃取骨架候選方案 — P2 訓練Agent

---

## 一、設計原理

在 `memory_router.py` 的 `LanguageIsolatedMemoryTree` 包裝模式基礎上，新增 **`SemanticRouter`** 類。該類以 Kuramoto 場的即時狀態 **R(t)**（全局同步度）、**S(φ)**（相位梯度方差）、**頻帶功率分佈**（alpha/beta/gamma 比例）為輸入特徵向量，通過共振匹配將場狀態路由到預定義語義類別。

**不涉及任何機器學習訓練** — 純粹基於碼本共振匹配（最小頻率距離 + 相位一致性加權）。

---

## 二、Dataflow 圖（文字版）

```
Kuramoto場演化 20 步後
  │
  ├─ 從 PTCFEngine.state 讀取:
  │   ├─ R(t)      — 全局同步度 (0~1)
  │   ├─ S(φ)      — 相位梯度方差 (0~inf)
  │   ├─ dominant_band — 主導頻帶 (alpha/beta/gamma/mixed)
  │   └─ band_power — 各頻帶功率佔比 dict
  │
  │   → 構成場特徵向量: [R, S, alpha_pct, beta_pct, gamma_pct]
  │
  ├─ 傳入 SemanticRouter
  │     │
  │     ├─ Step 1: 語義類別碼本定義
  │     │     ├─ "command"   → {R_desired: 0.6~0.8, S_desired: <0.1, band: "beta"}
  │     │     ├─ "chat"      → {R_desired: 0.4~0.7, S_desired: 0.1~0.3, band: "alpha"}
  │     │     ├─ "query"     → {R_desired: 0.5~0.7, S_desired: <0.15, band: "alpha"}
  │     │     ├─ "tone"      → {R_desired: <0.4,    S_desired: >0.3, band: "gamma"}
  │     │     ├─ "contradiction" → {R_desired: <0.3, S_desired: >0.5, band: "mixed"}
  │     │     └─ "idle"      → {R_desired: >0.7,    S_desired: <0.05, band: "alpha"}
  │     │
  │     ├─ Step 2: 共振距離計算
  │     │     d_c = w_R·|R - R_desired| + w_S·|S - S_desired| + w_band·band_diff
  │     │     其中 band_diff = 0 if dominant_band matches else 0.5
  │     │     權重: w_R=0.4, w_S=0.35, w_band=0.25
  │     │
  │     ├─ Step 3: 路由決策
  │     │     ├─ 最小距離 < threshold (0.3) → 分配到該類別
  │     │     ├─ 最小距離在 0.3~0.5 → "transition" 過渡狀態
  │     │     └─ 最小距離 > 0.5 → "uncertain"
  │     │
  │     └─ Step 4: 輸出路由結果
  │           ├─ category: str (command/chat/query/tone/contradiction/idle/transition/uncertain)
  │           ├─ confidence: float
  │           └─ resonance_vector: {各類別距離分數}
  │
  └─ 結果可供下游決策使用（如：command→執行；chat→對話生成；tone→情感分析）
```

---

## 三、修改文件清單

| 文件 | 修改類型 | 具體變更 |
|------|---------|---------|
| `memory_router.py` | **新增類** | 新增 `SemanticRouter` 類（約 100 行），含碼本定義、共振距離計算、路由決策 |
| `memory_router.py` | **新增常數** | `SEMANTIC_ROUTING_CODEBOOK` — 語義類別特徵模板 |
| `main.py` | **新增分支** | `PTCFEngine.step()` 在解碼步驟後新增 `route_by_resonance()` 調用 |
| `main.py` | **新增輸出** | `DecodedOutput` 新增 `semantic_category` 字段 |
| `ptcf_codec.py` | **小改** | `format_decoded_output()` 支援 `semantic_category` 格式輸出 |

**總改動量**：約 **130-180 行** Python 代碼

---

## 四、預期語義萃取效果

### 場狀態 → 語義類別映射示例

| 輸入文本 | Kuramoto 20步後 | 場狀態特徵 | 路由結果 |
|---------|----------------|-----------|---------|
| 「請幫我查詢股價」 | R=0.72, S=0.08, band=beta | 高度同步, 操作頻帶 | **command** (conf=0.88) |
| 「今日天氣唔錯」 | R=0.55, S=0.22, band=alpha | 中等同步, 實體頻帶 | **chat** (conf=0.76) |
| 「如果 A > B 就暫停」 | R=0.68, S=0.12, band=beta-gamma | 條件控制結構 | **command** (conf=0.82) |
| 「我好嬲！點解會咁」 | R=0.35, S=0.42, band=gamma | 低同步高張力 | **tone** (conf=0.71) |
| 空輸入（純噪聲） | R=0.15, S=0.55, band=mixed | 混沌無序 | **uncertain** (conf=0.12) |

### 多步演化語義穩定性

```
20步演化中的語義類別穩定性曲線（預期）:

command   ████████████████████  → 穩定保持 command
chat      ██████░░████████████  → 開局 chat，中期短暫過渡
tone      ████░░████░░████████  → 波動較大，但多數步保持 tone
uncertain ░░░░░░░░░░░░░░░░░░    → 只在 R<0.3 時短暫出現
```

---

## 五、改動量評估：在 LanguageIsolatedMemoryTree 基礎上構建

### SemanticRouter 與現有 MemoryTree 的協作關係

```
PTCFEngine.step() 
  │
  ├→ decode_phase_to_semantic()     → 現有解碼流程（句子重建）
  │
  └→ SemanticRouter.route()         → 新增路由流程（語義分類）
        │
        └→ (可選) 路由結果傳入 LanguageIsolatedMemoryTree
             的 language 參數，進一步細化記憶路由
```

### 優點
1. **輕量無訓練** — 基於碼本共振，完全無需 ML 模型
2. **實時性高** — 每步計算量僅為 O(6)（6 個類別 × 5 維特徵）
3. **可解釋性強** — 路由決策可細化到每個特徵維度的貢獻
4. **模塊化設計** — 與現有 MemoryTree 松耦合，可獨立測試

### 缺點
1. **分類粒度粗** — 只能區分 6 個高層語義類別，無法細分
2. **碼本固定** — 類別定義需手動設定，無法動態發現新類別
3. **狀態敏感** — R/S 值受振子數影響，同樣輸入在不同 N 下可能路由不同

### 改動量評分

| 維度 | 評分 (1-5, 1=最小) |
|------|-------------------|
| 代碼改動量 | ★★★☆☆ (3) — 新增 ~150 行 |
| 架構侵入性 | ★★★★☆ (2) — 新增獨立模塊，低侵入 |
| 回歸風險 | ★★★★☆ (2) — 只在 step() 末端加調用，不影響編碼/演化/解碼 |
| 效果提升 | ★★★☆☆ (3) — 從句子重建升級到語義分類，維度提升大 |

**總評：中等改動量，但語義分類效果顯著提升，適合做場狀態的高層抽象**
