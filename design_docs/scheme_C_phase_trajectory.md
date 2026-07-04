# 方案C：相位軌跡法
> 輕量語義萃取骨架候選方案 — P2 訓練Agent

---

## 一、設計原理

不是用聚類（方案A）也不是用碼本匹配（方案B），而是 **記錄 Kuramoto 場在 20 步演化中的完整相位軌跡**，用軌跡的幾何形狀（而非瞬時狀態）來做語義分類。

核心假設：不同語義類別的輸入，在相位空間中的演化路徑呈現不同的幾何特徵：
- **查詢語句** → 快速收斂到穩定鎖相（螺旋吸引子）
- **命令語句** → 高頻振子主導，軌跡呈周期性振盪
- **情感語句** → 低同步、大幅擺動，軌跡散亂
- **條件語句** → 雙模態交替，軌跡呈「8」字形

**純幾何分類，無需訓練，無需碼本。**

---

## 二、Dataflow 圖（文字版）

```
編碼後的 CognitionQuantum (phi₀, omega, K_local)
  │
  ├─ Step 1-20: Kuramoto 演化（復用現有 PTCFEngine.step()）
  │
  │   每步記錄相位快照:
  │   trajectory = [
  │     φ(t=0):  [φ₀₀, φ₀₁, ..., φ₀ₙ],       ← 初始相位
  │     φ(t=1):  [φ₁₀, φ₁₁, ..., φ₁ₙ],
  │     ...,
  │     φ(t=20): [φ₂₀₀, φ₂₀₁, ..., φ₂₀ₙ],    ← 20步後相位
  │   ]
  │
  ├─ Step 21: 軌跡特徵提取  ← PhaseTrajectoryAnalyzer (新模塊)
  │     │
  │     ├─ 特徵1: 同步收斂速率 convergence_rate
  │     │   = (R₀ - R₂₀) / 20    (正=收斂, 負=發散)
  │     │
  │     ├─ 特徵2: 軌跡總曲率 total_curvature
  │     │   = Σ|φ(t+1) - 2φ(t) + φ(t-1)|  (二階差分和)
  │     │
  │     ├─ 特徵3: 吸引子類型 attractor_type
  │     │   = fixed_point | limit_cycle | chaotic
  │     │   判定: R_std < 0.05→fixed_point,
  │     │         R_mean > 0.6 & R_std < 0.15→limit_cycle,
  │     │         其他→chaotic
  │     │
  │     ├─ 特徵4: 頻帶遷移 trajectory band_shift
  │     │   = argmax(band_power(t=20)) vs argmax(band_power(t=1))
  │     │
  │     ├─ 特徵5: 相位散佈 entropy_of_phases
  │     │   = -Σ p(φᵢ) log p(φᵢ), 用相位直方圖計算
  │     │
  │     ├─ 特徵6: 主成分佔比 pca_ratio
  │     │   = λ₁ / (λ₁+λ₂+λ₃)  對相位軌跡矩陣做 PCA
  │     │   高 ratio = 低維結構化軌跡（查詢/命令）
  │     │   低 ratio = 高維混亂軌跡（情感/混沌）
  │     │
  │     └─ 特徵向量: [conv_rate, curvature, attractor_type(one-hot×3),
  │                    band_shift, entropy, pca_ratio]  (8 維)
  │
  ├─ Step 22: 幾何分類器  ← GeometricClassifier (純規則)
  │     │
  │     ├─ 規則 ①: fixed_point + convergence > 0.01 + band=alpha
  │     │   → "stable_query" (conf: 0.7~0.9)
  │     │
  │     ├─ 規則 ②: limit_cycle + band=beta + PCA_ratio > 0.85
  │     │   → "command_action" (conf: 0.8~0.95)
  │     │
  │     ├─ 規則 ③: chaotic + entropy > 3.0 + curvature > 10
  │     │   → "emotional_tone" (conf: 0.5~0.7)
  │     │
  │     ├─ 規則 ④: limit_cycle + band_shift (alpha→beta)
  │     │   → "conditional" (conf: 0.6~0.8)
  │     │
  │     ├─ 規則 ⑤: fixed_point + convergence < -0.005 (發散)
  │     │   → "contradiction_decay" (conf: 0.4~0.6)
  │     │
  │     └─ 默認 → "generic_semantic" (conf: 0.3~0.5)
  │
  └─ 輸出:
        ├─ semantic_category: str
        ├─ trajectory_signature: dict (完整 8 維特徵向量)
        ├─ confidence: float
        └─ attractor_landscape: str (吸引子可視化文字描述)
```

---

## 三、修改文件清單

| 文件 | 修改類型 | 具體變更 |
|------|---------|---------|
| **新文件** `phase_geo.py` | **新增模塊** | `PhaseTrajectoryAnalyzer` 類（約 150 行）：軌跡記錄、特徵提取、幾何分類 |
| `main.py` | **修改** | `PTCFEngine.step()` 每步記錄相位快照到 `self._trajectory` |
| `main.py` | **新增方法** | `PTCFEngine.classify_trajectory()` 在指定步數後調用 `PhaseTrajectoryAnalyzer` |
| `main.py` | **修改** | `run_smart_segmented()` 在每段20步結束後自動調用軌跡分類 |
| `ptcf_codec.py` | **可選修改** | `DecodedOutput` 可選新增 `trajectory_classification` 字段 |

**總改動量**：約 **200-280 行** Python 代碼（含一個新文件）

---

## 四、預期語義萃取效果

### 各輸入的軌跡幾何特徵（模擬預期）

| 輸入 | 吸引子類型 | 收斂速率 | 曲率 | PCA佔比 | 分類結果 |
|------|-----------|---------|------|--------|---------|
| 「搜尋數據庫」 | fixed_point | +0.025 | 3.2 | 0.91 | **stable_query** (0.85) |
| 「創建文件並保存」 | limit_cycle | +0.010 | 5.8 | 0.88 | **command_action** (0.82) |
| 「今日心情好好」 | chaotic | -0.008 | 12.4 | 0.52 | **emotional_tone** (0.63) |
| 「如果下雨就帶傘」 | limit_cycle | +0.015 | 7.1 | 0.82 | **conditional** (0.75) |
| 「A和B有矛盾」 | fixed_point (發散) | -0.012 | 9.8 | 0.44 | **contradiction_decay** (0.52) |
| 隨機噪聲輸入 | chaotic | -0.030 | 18.5 | 0.31 | **generic_semantic** (0.35) |

### 軌跡幾何可視化概念

```
查詢語句的固定點吸引子:
  R(t)│████████████████████ 一路收斂到 R≈0.9
      └───────────────────
       0    5    10   15   20  step

命令語句的極限環:
  R(t)│███░███░███░███░███ 週期振盪
      └───────────────────
       0    5    10   15   20  step

情感語句的混沌軌跡:
  R(t)│░█░██░█░░███░█░██░ 大幅波動
      └───────────────────
       0    5    10   15   20  step
```

---

## 五、改動量評估：純幾何分類的獨特價值

### 與方案A/B的比較

| 維度 | 方案A (頻率集群) | 方案B (共振路由) | 方案C (相位軌跡) |
|------|-----------------|-----------------|-----------------|
| 輸入時域 | **瞬時** (單快照) | **瞬時** (單快照) | **時序** (20步軌跡) |
| 語義粒度 | 標籤級 | 類別級 | 類別 + 子類別 |
| 噪聲容忍度 | 低 | 中 | **高**（時序平均抗噪） |
| 計算開銷 | O(N²) | O(6×5) | O(N² + 6) |
| 可解釋性 | 中 | 高 | **最高**（幾何直觀） |

### 優點
1. **抗噪性最強** — 用整條軌跡而非單點，對瞬時噪聲免疫
2. **可視化最直觀** — 吸引子類型、PCA 佔比、曲率均可直接繪圖
3. **語義最豐富** — 除類別外還能輸出收斂速率（語義確定度）、軌跡曲率（語義複雜度）
4. **無碼本依賴** — 完全不需要 SEMANTIC_CODEBOOK，可發現新語義模式
5. **訓練免費** — 純幾何規則，零訓練數據需求

### 缺點
1. **計算量最大** — 需存儲 20×N 的相位軌跡矩陣 + PCA 分解
2. **改動量最大** — 需新建模塊文件，修改多個現有文件
3. **規則數量有限** — 目前只有 6 條硬編碼分類規則，無法覆蓋所有語義
4. **對 segment 長度敏感** — 不同 steps_per_segment 會影響軌跡形狀

### 改動量評分

| 維度 | 評分 (1-5, 1=最小) |
|------|-------------------|
| 代碼改動量 | ★★☆☆☆ (4) — 新增 ~250 行，含一個新文件 |
| 架構侵入性 | ★★★☆☆ (3) — 需修改 step() 內核記錄軌跡 |
| 回歸風險 | ★★★★☆ (2) — 新模塊獨立，不影響原.decode |
| 效果提升 | ★★★★★ (5) — 從瞬時分類升級為時序分類，質的提升 |

**總評：改動量最大但效果最好，適合追求語義萃取質量的長期方案**
