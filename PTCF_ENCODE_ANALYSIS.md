# PTCF 編碼層分析：語義向量 → Kuramoto 相位映射機制

## 1. 編碼管線 Dataflow（完整路徑）

```
Input Text (str)
    │
    ▼
┌─────────────────────────────────────────────────────────┐
│  main.py step() L264                                     │
│  particle = encode_input_to_particle(I, mode='nlp', ...) │
│  self._last_tokens = [t.text for t in nlp_tokenize(I)]   │
└────────────────────────┬────────────────────────────────┘
                         │
                         ▼
┌─────────────────────────────────────────────────────────┐
│  ptcf_codec.py :: encode_input_to_particle()            │
│  L482-605                                               │
├─────────────────────────────────────────────────────────┤
│                                                          │
│  Step 1: Tokenization                                    │
│  ─────────────────────────                                │
│  primitives = tokenize_input(I, 'nlp')                   │
│    └→ nlp_tokenize(I)                                    │
│         純CJK模式 (>80%漢字):                              │
│          每個漢字 → SemanticPrimitive(category='E',       │
│                                weight=0.4, position=i)    │
│          標點符號 → SemanticPrimitive(category='M',       │
│                                weight=0.3, position=i)    │
│         混合模式:                                          │
│          字符級切分 + 分類 (E/O/R/M/C)                    │
│                                                          │
│  Step 2: 逐原語→振子映射                                   │
│  ─────────────────────────                                │
│  for prim in primitives:                                 │
│    omega, init_phi = primitive_to_oscillators(prim,       │
│                              BASE_FREQ_RANGE)             │
│      └→ 按 category dispatch:                             │
│           E: _map_entity    → 3~6 個振子                  │
│           O: _map_operation → 2 個振子                     │
│           R: _map_relation  → 2 個振子                     │
│           M: _map_modifier  → 1 個振子                     │
│           C: _map_control   → 2 個振子                     │
│           θ: _map_metaphor  → 2~3 個振子                   │
│                                                          │
│    if strategy == 'RANDOM':                               │
│      phi_0 = 2π * random(len(omega))    ← 關鍵：隨機相位！ │
│                                                          │
│    K_block = init_local_K(omega, cat, weight)             │
│                                                          │
│  Step 3: 合併所有振子                                      │
│  ──────────────────────                                   │
│  omega = concat(all_omega)                                │
│  phi_0 = concat(all_phi_0)                                │
│  K_local = block_diag(all_K_blocks)                       │
│                                                          │
│  Step 4: 跨語義原語耦合 (§5.2.1)                           │
│  ────────────────────────────                             │
│  for (i,j) with i<j:                                     │
│    coup = KAPPA_0 * exp(-|pos_i-pos_j|/LAMBDA_POS)       │
│            * cos(CATEGORY_ANGLES[cat_i]                   │
│                  - CATEGORY_ANGLES[cat_j])                │
│                                                          │
│  Step 5: 時空錨定                                         │
│  ────────────────                                         │
│  anchor = {t0, tau, spatial_label, decay_rate, ...}      │
│                                                          │
│  Step 6: Meta label                                       │
│  ────────────────                                         │
│  meta = {source_layer='PA', input_hash, trace_id, ...}    │
│                                                          │
│  ↓ 產出: CognitionQuantum(phi=phi_0, omega=omega,          │
│         K_local=K_local, meta=meta, anchor=anchor)         │
└──────────────────────────────────────────────────────────┘
                         │
                         ▼
┌─────────────────────────────────────────────────────────┐
│  main.py step() L276-298                                 │
│  將 particle.phi/omega 注入 oscillator_pool              │
│  擴展振子池 (old_N → new_N)                               │
│  複製phi/omega到 KuramotoPhaseOscillator                 │
│  同步到 field.PA.phase_vector                            │
└──────────────────────────────────────────────────────────┘
                         │
                         ▼
┌─────────────────────────────────────────────────────────┐
│  場演化 (Kuramoto + PTCF cycle, steps_per_segment 步)    │
└──────────────────────────────────────────────────────────┘
                         │
                         ▼
┌─────────────────────────────────────────────────────────┐
│  解碼: decode_phase_to_semantic(phi, omega, K_local,     │
│          original_tokens=self._last_tokens)               │
│  L921-1063                                              │
│                                                          │
│  Step 1: 同步分析 (analyze_synchrony)                     │
│  Step 2: 聚類 (detect_semantic_clusters)                  │
│  Step 3: 頻率→語義 (frequency_to_semantics)               │
│  Step 4: 置信度計算 (compute_confidence)                  │
│  Step 5: original_tokens 映射 (關鍵還原邏輯)               │
│    if conf > 0.5: 使用原 token 文本                       │
│    if conf > 0.3: tok_xxx → original_tokens[token_idx]   │
│    if conf >= 0.2: "."                                   │
│    else: "..."                                           │
│                                                          │
│  映射公式:                                                │
│    token_idx = int(osc_idx * len(original_tokens)        │
│                         / n_total)                        │
│                                                          │
│  ↑ 這是還原 7字粵語 的核心機制！                            │
└──────────────────────────────────────────────────────────┘
```

## 2. 每個環節可用嘅 Mapping 參數

### Tokenization 層

| 參數 | 當前值 | 位置 | 對 7字還原影響 |
|------|--------|------|----------------|
| CJK weight (E) | 0.4 | nlp_tokenize L252 | 影響振子頻率基底，進而影響聚類 |
| CJK weight (M) | 0.3 | nlp_tokenize L250 | 只影響 punctuation，影響細 |
| CJK threshold | 80% | nlp_tokenize L242 | 切換純CJK/混合模式 |

### Primitive→Oscillator 映射層

| 參數 | 當前值 | 位置 | 對 7字還原影響 |
|------|--------|------|----------------|
| `BASE_FREQ_RANGE` | (0.1, 1.0) | ptcf_codec L150 | **高**：決定所有振子頻率範圍，直接影響聚類分佈 |
| E: 振子數 | 1 + randint(2,5) = 3~6 | `_map_entity` L369 | **中**：每個字3~6個振子，太多會導致跨字振子混淆 |
| E: 頻率計算 | weight * (0.1 + 0.9*0.3) = 0.4*0.37 = 0.148 | `_map_entity` L370 | **高**：所有 CJK 字都一樣！無法區分 |
| `strategy` | 'RANDOM' | encode_input_to_particle L518 | **極高**：初始相位完全隨機，無語義信息 |
| `strategy` = 'BIASED' | phi = π * weight * i/n | L522-523 | 可選：weight-based 偏置相位 |

### 局部耦合層

| 參數 | 當前值 | 位置 | 對 7字還原影響 |
|------|--------|------|----------------|
| `KAPPA_0` | 0.5 | ptcf_codec L145 | **高**：耦合強度，影響同步收斂速度 |
| `LAMBDA_OMEGA` | 0.2 | ptcf_codec L146 | **中**：頻差衰減長度 |
| `CATEGORY_COUPLING_FACTOR['E']` | 1.0 | ptcf_codec L213 | **中**：實體類別耦合倍率 |

### 跨原語耦合層

| 參數 | 當前值 | 位置 | 對 7字還原影響 |
|------|--------|------|----------------|
| `LAMBDA_POS` | 3.0 | ptcf_codec L147 | **中**：位置距離衰減，影響遠距離字間耦合 |
| `CATEGORY_ANGLES['E']` | 0 | ptcf_codec L198 | **中**：類別角，決定 cos(θ) = 1.0 (E-E) |
| `CATEGORY_ANGLES['M']` | π/2 | ptcf_codec L201 | **低**：標點類隔離度高 |

### 解碼映射層

| 參數 | 當前值 | 位置 | 對 7字還原影響 |
|------|--------|------|----------------|
| `confidence > 0.3` threshold | 0.3 | decode_phase_to_semantic L1043 | **高**：決定是否還原原文 |
| `DBSCAN_EPSILON` | π/6 ≈ 30° | ptcf_codec L153 | **高**：聚類半徑，影響分群粒度 |
| `position_weight` | 0.15 | compute_confidence L864 | **中**：尾部補償權重 |
| original_tokens 映射公式 | 比例索引 | decode_phase_to_semantic L1030 | **極高**：線性映射假設，對 7字還原最關鍵 |

### 分段器參數（run_segmented/run_smart_segmented）

| 參數 | 當前值（鎖定） | 對 7字還原影響 |
|------|---------------|----------------|
| `max_segment` | 7 | **極高**：每段字數上限，直接決定相位方差累積 |
| `steps_per_segment` | 20 | **高**：演化步數，影響同步程度 |
| 鎖定值不可修改 | — | 但可調整內部編碼參數 |

## 3. CognitionQuantum 結構

```python
@dataclass
class CognitionQuantum:
    phi: np.ndarray       # 瞬時相位向量 [N] — 初始是隨機相位
    omega: np.ndarray     # 固有頻率向量 [N]
    K_local: np.ndarray   # 局部耦合子矩陣 [N×N]
    meta: dict            # source_layer, input_hash, trace_id, ...
    anchor: dict          # t0, tau, spatial_label, decay_rate
    dev_pulse: Optional[Dict]  # DEV_MODE 診斷資訊
```

- 每個 token（漢字）生成 3~6 個振子 → N = 7字 × (3~6) ≈ 21~42 個振子
- phi 初始值：RANDOM strategy → `2π * random()`，**不含任何語義信息**
- omega 初始值：weight * base_freq，**是語義信息的主要載體**
- K_local 初始值：頻差指數衰減 + 類別因子 + 位置因子

## 4. 核心發現：編碼層唔係「語義→相位」映射

**關鍵洞察**：
- 目前 `strategy='RANDOM'` 令初始相位 **phi_0 完全隨機**，冇 carry 任何語義信息
- 語義信息其實編碼在 **omega（頻率）** 和 **K_local（耦合矩陣）** 中
- Kuramoto 演化的作用是讓隨機相位在頻率和耦合驅動下自組織
- 解碼端的 `original_tokens` 映射是**比例索引匹配**，唔係真正嘅「相位→語義」解碼

也就是說，目前嘅編碼層本質係：
```
語義 → omega (頻率編碼) + K_local (結構編碼)
     + phi_0 (隨機噪聲)
     ↓ Kuramoto 演化
phi(t) (自組織後的相位) → 聚類 → 比例索引 → original_tokens 查表
```

**7字粵語還原率瓶頸**：
1. 純CJK模式下所有漢字 weight=0.4，category='E' → 所有字嘅 omega 幾乎相同
2. RANDOM phase 等於放棄 phi_0 嘅語義編碼能力
3. 解碼端 proportional mapping (`osc_idx * len(tokens) / n_total`) 假設振子與 token 均勻對應——但實際振子數每個字唔同（3~6個），引入偏差
4. 尾部相位方差累積（position_weight 15% 補償唔夠）

## 5. 最少改動量建議（提升 7字粵語還原率）

### 方案 A：改 strategy → 'BIASED'（1處修改，風險最低）

**改法**：`encode_input_to_particle()` L518 將 `strategy` 默認值從 `'RANDOM'` 改為 `'BIASED'`

```python
# 當前 (L518)
if strategy == 'RANDOM':
    np.random.seed(...)
    init_phi = 2 * np.pi * np.random.random(len(omega_vec))

# BIASED (L521-523) — 已經存在，只需啟用
elif strategy == 'BIASED':
    n = len(omega_vec)
    init_phi = np.pi * prim.weight * np.arange(n) / max(n, 1)
```

**效果**：
- phi_0 從純隨機變為 weight-based 線性相位
- 相同 weight 嘅振子保持相位近距，不同 weight 嘅自然分散
- 8個字中每個字 weight=0.4 → 同 weight 集群内部相位近 → 解碼聚類更準

### 方案 B：CJK weight diversity（1處修改）

**改法**：`nlp_tokenize()` L252 將 CJK 字符 weight 改為位置相關

```python
# 當前 (L252)
primitives.append(SemanticPrimitive(text=ch, category='E', weight=0.4, position=i))

# 改為 — 根據位置輕微變化 weight
position_factor = 0.4 + 0.05 * (i / max(len(I), 1))  # 0.40~0.45
primitives.append(SemanticPrimitive(text=ch, category='E', weight=position_factor, position=i))
```

**效果**：
- 每個字 weight 微調 → omega 基底有小差異 → 頻率分佈更有區分度
- 不改結構，只改權重值

### 方案 C：增加 phi_0 嘅 hash-based 偏置（2處修改, 最推薦）

**改法**：在 `encode_input_to_particle()` 的 RANDOM branch 加入字元偏置

```python
# 當前 (L518-520)
if strategy == 'RANDOM':
    np.random.seed(hash(prim.text + str(prim.position)) % (2**31))
    init_phi = 2 * np.pi * np.random.random(len(omega_vec))

# 改為 — 保留隨機性但疊加文本相關相位偏移
if strategy == 'RANDOM':
    np.random.seed(hash(prim.text + str(prim.position)) % (2**31))
    init_phi = 2 * np.pi * np.random.random(len(omega_vec))
    # text-dependent phase offset — 讓同字同相位中心
    text_hash = abs(hash(prim.text)) % 360
    phi_offset = np.radians(text_hash)
    init_phi = (init_phi + phi_offset) % (2 * np.pi)
```

**效果**：
- 同一漢字在不同位置也有相近相位中心 → 解碼聚類更穩定
- 保留 RANDOM strategy 嘅內部打散特性
- 8字粵語中重複字更容易被聚類識別

### 方案 D：解碼端 proportional mapping 改良（最核心）

**改法**：`decode_phase_to_semantic()` L1029-1031

```python
# 當前 (L1030)
token_idx = int(osc_idx * len(original_tokens) / n_total)

# 改為 — 考慮每個 token 嘅振子份額
# 用 offset 替代比例映射
# 假設每個 token 約佔 n_osc_per_token 個振子
n_osc_per_token = n_total / max(len(original_tokens), 1)
token_idx = min(int(osc_idx / n_osc_per_token), len(original_tokens) - 1)
```

**效果**：
- 更準確地將振子映射回其源 token
- 解決 3~6 個振子/token 不均勻導致嘅映射偏差

## 6. 總結：編碼層可用調校參數一覽

| 層級 | 可調參數 | 當前值 | 建議方向 | 修改量 |
|------|---------|--------|---------|--------|
| Tokenization | CJK weight | 0.4 (全部一樣) | 0.4~0.45 按位置微調 | 1行 |
| Primitive→Osc | `strategy` | 'RANDOM' | 改 'BIASED' 或加 phi_offset | 1~3行 |
| Primitive→Osc | `BASE_FREQ_RANGE` | (0.1, 1.0) | (0.2, 1.5) 擴展頻散 | 1行 |
| Local coupling | `KAPPA_0` | 0.5 | 0.6~0.8 加快同步 | 1行 |
| Cross coupling | `LAMBDA_POS` | 3.0 | 2.0~4.0 | 1行 |
| Decoding | `DBSCAN_EPSILON` | π/6 (30°) | π/8~π/5 | 1行 |
| Decoding | proportional mapping | 均分 | 按振子份額 | 2行 |
| Segmented | `max_segment` | 7 **(鎖定)** | — | 不改 |
| Segmented | `steps_per_segment` | 20 **(鎖定)** | — | 不改 |

**最推薦最小改動**：方案 C（phi_offset） + 方案 D（改良 proportional mapping）= **4行代碼改動**
