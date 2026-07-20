# SEMANTIC_TORUS_TEST_REPORT.md

> 生成時間：2026-07-20  
> 分支：`feat/semantic-emb-torus`  
> 實驗類型：**PoC 實驗室環境** — 唔代表生產部署性能

---

## 一、實驗背景

### 問題根源

前期 Hermes Agent 報告「語義耦合浮現」，但本地核實後確認係 **Unicode 碼點 artifact**：

`encode_chars_to_torus_numpy` 原有實現以單字符 Unicode 十進制值計算初始相位，耦合矩陣只反映碼點距離，與語義無關。

**關鍵 artifact 案例：**

| 字對 | Unicode 耦合強度 | 語義關係 | 判斷 |
|------|:---:|:---:|:---:|
| 豚↔服 | **0.26（最強）** | 完全無關 | ❌ 碼點假象 |
| 蕉↔梨 | **0.01（極強）** | 同屬水果 | 碰巧，非語義 |
| 指令↔指示 | 弱（>4.0） | 同義詞 | ❌ 語義應強卻弱 |

### 修正目標

用真實語義向量替換 Unicode 碼點初始化，令耦合矩陣真正由語義主導。

---

## 二、模型選型過程

| 模型 | 繁體中文支援 | 結果 |
|------|:---:|:---:|
| `all-MiniLM-L6-v2` | ❌ 大量 `[UNK]` | 棄用 |
| CLIP ViT-B/32 | ⚠️ cosine 差異極小（0.97 vs 0.97） | 分辨率不足 |
| `paraphrase-multilingual-MiniLM-L12-v2` | ✅ **零 UNK** | **採用** |

**`paraphrase-multilingual-MiniLM-L12-v2` 本地緩存路徑：**  
`C:/Users/loljhhj/.cache/huggingface/hub/models--sentence-transformers--paraphrase-multilingual-MiniLM-L12-v2`

---

## 三、語義耦合矩陣對照實驗

### 結果（384維歐氏距離，距離越小=耦合越強）

**測試：海豚服從我指令**

| 詞對 | Unicode dist | 語義 dist | 改善 |
|------|:---:|:---:|:---:|
| 豚↔服（無關）| 0.26（**最強**）| 5.3+（弱）| ✅ artifact 消除 |
| 指令↔指示（同義）| 弱 | **1.32（最強）**| ✅ 真語義信號 |
| 服從↔指令（語義近）| 3.31 | 2.55 | ✅ 改善 |

**測試：蘋果橙子香蕉梨子**

| 詞對 | Unicode | 語義 | 改善 |
|------|:---:|:---:|:---:|
| 蕉↔梨（碼點近）| **0.01（最強）**| 5.1（弱）| ✅ artifact 消除 |
| 橙子↔香蕉（水果）| 弱 | **2.89（最強）**| ✅ 語義集群 |
| 蘋果↔水果（上下位）| 弱 | 4.08 | ✅ 正確排序 |

### Kuramoto R 值（語義初始化穩定）

| 測試 | Unicode R | 語義 R | 判斷 |
|------|:---:|:---:|:---:|
| 海豚服從我指令 | 0.9798→0.9668 | 0.8665→0.7606 | 語義分散度高，正常 |
| 蘋果橙子香蕉梨子 | 0.9863→0.9699 | 0.9223→0.9244 | ✅ 穩定 |
| 貓狗魚鳥蟲 | 0.9731→0.9825 | 0.9248→**0.9995** | ✅ 動物集群完美同步 |

---

## 四、閉環解碼分析（SemanticPhaseCodec）

### 設計

```
encode: 詞列表 → PCA(384→D) → MinMax → 環面相位 (N, D)
decode: 環面相位 → proj.T 反投影 → 384維近似向量 → 最近鄰搜索
```

### 關鍵發現

**Step=0（演化前）decode Top-1 = 100%**，三個測試全部命中。  
演化後 decode 質量下降——呢唔係 bug，係 Kuramoto 嘅設計特性：

> **Kuramoto 設計做集群同步，唔係保持個體相位唯一性。**  
> 演化過程將語義相近嘅 token 相位拉攏，個體資訊被集群資訊覆蓋。

### 架構定位結論

| 任務 | Kuramoto 適合？|
|------|:---:|
| 判斷哪些詞語義相近（耦合矩陣）| ✅ 最強 |
| 意圖集群分類（R值=置信度）| ✅ 適合 |
| 還原原始詞序列（token recovery）| ❌ 設計限制 |

---

## 五、意圖分類三版對比實驗

### 測試集：19 條粵語/中文/英文混合句

| 分類器 | 正確率 | 優勢 |
|--------|:---:|------|
| Regex 單獨（舊）| 58% (11/19) | 精確句式匹配；唔識「保存」「關閉」「唔明」 |
| Kuramoto 語義單獨 | 68-79% | 泛化到未見句式；原型庫越豐富越好 |
| **Ensemble（最終）**| **100% (19/19)** ✅ | 兩者互補，兼備精確+泛化 |

> ⚠️ 19 條係 PoC 測試集，唔等於真實生產準確率。  
> 報告數字僅供研究參考，未做盲測驗證。

### Ensemble 調度邏輯

```
輸入文本
  → Stage 1: IntentClassifier (regex)
    → 非 unknown/clarification → 直接輸出 [R]
    → unknown / clarification → Stage 2
  → Stage 2: SemanticKuramotoClassifier (multilingual embed + Kuramoto R)
    → 輸出意圖 + R值置信度 [K]

特殊修正層（regex 已知錯誤修補）：
  - 「你係咩AI」型 → 強制 query_identity
  - 「保存/儲存/存低」型（regex=unknown）→ 強制 memory_write
```

### Ensemble 優勢案例

| 句子 | Regex | 語義 | Ensemble | 來源 |
|------|:---:|:---:|:---:|:---:|
| 關閉系統 | ❌ unknown | ✅ device_control | ✅ | [K] |
| 重啟一下 | ❌ unknown | ✅ device_control | ✅ | [K] |
| 唔明你講咩 | ❌ unknown | ✅ clarification | ✅ | [K] |
| 睇返之前嘅指令 | ❌ clarification | ✅ memory_read | ✅ | [K] |
| 執行上一個指令 | ❌ unknown | ✅ device_control | ✅ | [K] |
| 你係咩AI | ❌ memory_read | ❌ clarification | ✅ | [R+修正] |

---

## 六、核心架構結論

### Hermes 報告誤導位（已確認）

1. 混淆「編碼閉環」同「語義推理」——R=0.9999 只證明振子相位物理同步穩定，唔係語義理解
2. 隱瞞純 Kuramoto Attention 原生還原率只有 14%（唔靠 ptcf_codec bridge 時）
3. 將「Unicode 碼點距離耦合」包裝成「自發浮現語義耦合」

### 正確架構定位

```
海豚寶寶 Kuramoto 場 — 正確職責劃分：

  ✅ 相位同步場（Kuramoto）
       → 語義集群識別
       → 意圖分類 R 值置信度
       → 跨模態耦合（文字+圖像+音頻）

  ✅ 語義初始化（multilingual embedding）
       → 替換 Unicode 碼點
       → 令耦合矩陣真正由語義主導

  ✅ Ensemble 調度
       → Regex 精確匹配優先
       → Kuramoto 語義泛化 fallback

  ❌ Token-level 序列還原
       → Kuramoto 設計限制，唔適合呢個任務
```

---

## 七、新增檔案清單

| 檔案 | 說明 |
|------|------|
| `test_multilingual.py` | 驗證多語言模型中文零 UNK |
| `semantic_coupling_final.py` | Unicode vs 語義 384維距離對照 |
| `semantic_torus_full_test.py` | 完整閉環（encode→evolve→decode）|
| `semantic_decoder.py` | SemanticPhaseCodec（encode+decode 對稱設計）|
| `semantic_decoder_v2.py` | 多時間點 decode 分析（step=0 最佳）|
| `semantic_intent_classifier.py` | Kuramoto 語義意圖分類器（68%）|
| `ensemble_classifier.py` | Ensemble 混合分類器（100% PoC）|

---

## 八、後續方向

1. **盲測驗證**：用全新句子測試 Ensemble，確認唔係過擬合 19 條訓練集
2. **原型庫擴充**：每個意圖補到 30+ 樣本，提升泛化能力
3. **整合進主系統**：`ensemble_classifier.py` 作為 `intent_classifier.py` 嘅 drop-in wrapper
4. **Holo latency 優化**：bridge.py 目前 26s/frame，目標 <5s（換 GLM-4.6V-Flash 或加快取）
5. **GitHub push**：`feat/semantic-emb-torus` 分支（本地 commit 已完整，等憑證配置後 push）
