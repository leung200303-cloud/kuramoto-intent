# P2 訓練Agent：輕量語義萃取骨架候選方案 — 總覽
> 基於 Kuramoto 相位場湧現，3 套無訓練語義萃取方案

---

## 鎖定參數（全部方案共用）
```
threshold=0.3, gamma_tau=0.3, kappa_0=7.5, D0=0.005,
k_S=4.0, position_weight=0.15, max_segment=7, steps_per_segment=20
```

---

## 三方案對比總表

| 維度 | **方案A 頻率集群法** | **方案B 共振路由法** | **方案C 相位軌跡法** |
|------|-------------------|-------------------|-------------------|
| **核心思想** | 修改 DBSCAN 聚類粒度 → 輸出語義標籤 | 場特徵 R/S/band → 碼本共振路由 | 20步相位軌跡幾何形狀 → 分類 |
| **輸入** | 瞬時相位 φ(t) | 瞬時 R(t), S(φ), band_power | 20步軌跡 [φ(0)..φ(20)] |
| **輸出** | 語義標籤列表 | 語義類別 (command/chat/tone/...) | 語義類別 + 吸引子類型 + 軌跡特徵 |
| **新文件** | 0 | 0 | 1 (phase_geo.py) |
| **新增代碼** | ~80-120 行 | ~130-180 行 | ~200-280 行 |
| **架構變更** | 無（純內部修改） | 低（新增模塊調用） | 中（追蹤軌跡記錄） |
| **計算開銷** | O(N²) DBSCAN | O(30) 向量點積 | O(N²) + O(6) |
| **抗噪能力** | 低 | 中 | **高**（時序平均） |
| **語義粒度** | 標籤級 (17種) | 類別級 (6種) | 類別+子類別 (6+種) |
| **可解釋性** | 中 | 高 | **最高**（幾何直觀） |
| **碼本依賴** | SEMANTIC_CODEBOOK | 自定義路由碼本 | **無依賴** |
| **開發週期** | 1-2 小時 | 2-3 小時 | 3-4 小時 |
| **風險** | 最低 | 低 | 中等 |

---

## 方案A 詳情
**文件**：`design_docs/scheme_A_frequency_cluster.md`

```
核心修改點:
  decode_phase_to_semantic()
    └─ new branch: semantic_mode=True
         └─ detect_semantic_clusters(epsilon=DBSCAN_EPSILON × factor)
              └─ extract_semantic_labels()  ← NEW
                   └─ List[{"label", "confidence", "band"}]
```

**適用場景**：快速原型驗證，不改動現有架構，零風險驗證 Kuramoto 場的語義湧現能力。

---

## 方案B 詳情
**文件**：`design_docs/scheme_B_resonance_router.md`

```
核心新增模塊:
  memory_router.py
    └─ class SemanticRouter:
         └─ route(R, S, band_power) → (category, confidence, resonance_vector)

  main.py PTCFEngine.step()
    └─ new call: self.semantic_router.route(...)
```

**適用場景**：需要將場狀態映射到高層語義類別以做下游決策（如 command→執行、chat→對話）。

---

## 方案C 詳情
**文件**：`design_docs/scheme_C_phase_trajectory.md`

```
核心新增模塊:
  (new) phase_geo.py
    ├─ class PhaseTrajectoryAnalyzer:
    │    ├─ record_step(phi)   每步記錄相位
    │    ├─ extract_features() 提取8維幾何特徵
    │    └─ classify()         純規則幾何分類
    └─ class GeometricClassifier:
         └─ 6條硬編碼分類規則 (fixed_point/limit_cycle/chaotic)
```

**適用場景**：追求最佳語義萃取質量，需要時序信息輔助分類，可接受較大改動量。

---

## 實施路線建議

### 第一階段（快速驗證）— 方案A
```
Day 1: 實現 extract_semantic_labels() + semantic_mode 分支
Day 2: 測試不同 EPSILON 倍率下的標籤輸出質量
產出: 驗證 Kuramoto 場是否能湧現語義標籤
```

### 第二階段（高層抽象）— 方案B
```
Day 3: 實現 SemanticRouter 類 + 路由碼本
Day 4: 測試 R/S/band 組合 vs 人工標注的語義類別
產出: 場狀態 → 高層語義類別的實時映射
```

### 第三階段（時序增強）— 方案C
```
Day 5-6: 實現 PhaseTrajectoryAnalyzer + 軌跡記錄集成
Day 7:  調試分類規則 + 對比瞬時 vs 時序分類效果
產出: 多維語義萃取管線（瞬態+時序雙通道）
```

---

## 關鍵風險與緩解

| 風險 | 影響方案 | 緩解措施 |
|------|---------|---------|
| DBSCAN 在低 R（<0.3）時不收斂 | A | 當 R < 0.3 時回退到「場混沌」標籤 |
| 路由碼本定義與實際場行為不符 | B | 先跑一批樣本採集真實 R/S 分佈，再定義碼本邊界 |
| 6條分類規則無法覆蓋所有語義 | C | 規則設計為遞迴樹結構，不匹配時逐級回退到 generic |
| 長文本多段拼接影響軌跡連續性 | C | 每段獨立記錄軌跡，段間軌跡不拼接 |

---

## 最終建議

**立即實施方案A**（1-2小時，零風險）驗證 Kuramoto 場對語義標籤的湧現能力。  
若方案A效果理想（標籤置信度 > 0.6），**補充方案B** 做高層語義路由。  
若需要處理複雜語義（條件句/矛盾句），**最終實施方案C** 做時序增強。

三方案之間為互補關係，可疊加使用：
```
解碼輸出 = 方案A(語義標籤) + 方案B(語義類別) + 方案C(語義軌跡簽名)
```
