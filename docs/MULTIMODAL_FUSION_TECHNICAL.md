# 海豚寶寶多模態融合架構技術說明
## 三振子場設計決策、邊界條件修復與工程注意事項

**版本**：v1.03-dev  
**涵蓋分支**：`spike/dual-kuramoto-field` / `feat/image-phase-mapping` / `feat/audio-phase-poc`  
**文件性質**：技術決策記錄（Architecture Decision Record），供後續開發、盡調審閱使用

---

## 一、三振子場架構總覽

### 1.1 設計動機

傳統多模態融合方式（特徵拼接 / 注意力加權 / 投票機制）在工業機器人場景有以下問題：

- **特徵拼接**：異構特徵維度不對齊，需人工設計融合矩陣
- **注意力加權**：需要訓練，每個新場景需重新微調
- **投票機制**：多模態意見衝突時無機制化解，結果不確定

**三振子場方案**：借鑒 Kuramoto 模型，讓三個振子場（文字 / 視覺 / 音頻）在同一相位空間耦合，通過調節耦合係數 κ 實現動態加權，無需訓練。

### 1.2 三振子場定義

```
振子場 1：文字語義場（TextSemanticField）
  輸入  → 自然語言文字指令
  模塊  → IntentClassifier（PTCF 語義相位簇）
  輸出  → 意圖標籤 + 置信度分數

振子場 2：Kuramoto 推理場（KuramotoReasoningField）
  輸入  → 特徵向量（來自視覺 / 音頻 / 文字）
  模塊  → PhaseMapper（8 個虛擬振子）
  輸出  → R（同步序參量）/ S（語義張力）/ band_power

振子場 3：視覺場 / 音頻場（可插拔）
  視覺  → CLIPDetector → ImageSampler → MultimodalCoupler
  音頻  → AudioSampler → MFCCPhaseMapper → MultimodalCoupler
  輸出  → band_power → 注入振子場 2
```

### 1.3 耦合機制

```python
# MultimodalCoupler 線性耦合
fused_R = text_R * (1 - κ) + modal_R * κ
fused_S = text_S * (1 - κ) + modal_S * κ

# κ 典型取值
κ = 0.0   # 純文字場，忽略視覺/音頻
κ = 0.3   # 默認：文字主導，視覺/音頻補充（推薦）
κ = 1.0   # 純視覺/音頻場
```

**κ=0.3 選擇依據**：
- 文字指令比視覺/音頻更精確（人類語言比圖像/聲音更有語義確定性）
- 視覺/音頻可補充環境上下文（「看到危險物」可提升 device_control 傾向）
- 30% 視覺/音頻影響不足以反轉明確文字意圖

---

## 二、三個系統邊界條件引發的 Bug 根因分析

### 2.1 問題背景

在音頻 PoC 開發過程中，`intent_classifier.py` 暴露三個底層設計邊界條件。這三個問題在原始純文字設計下不會觸發，但在多模態擴展後（audio band_power 注入、多規則覆蓋、多場景交叉測試）被激活。

以下記錄根因與最小改動修復方案，作為後續 Phase 2 架構升級參考。

---

### 2.2 Bug A：分數 Cap 機制削弱多 Pattern 優勢

**觸發條件**：多條 pattern 命中同一意圖，得分被 cap 至 1.0

**問題代碼**（`_score_by_keywords()`）：
```python
base = match_count * 0.3
length_bonus = min(max_match_len / 10.0, 0.4)
scores[intent] = min(base + length_bonus, 1.0)  # ← cap 削弱數量優勢
```

**失敗案例**：
```
輸入：將「啟動ESP32硬件」寫入常用指令
memory_write 命中：4 條 pattern → min(4×0.3+0.4, 1.0) = 1.0
device_control 命中：2 條 pattern → min(2×0.3+0.4, 1.0) = 1.0
→ 兩者同分，結果取決於字典插入順序 → 不穩定
```

**修復方案（最小改動）**：
```python
# 在 _score_by_keywords() 末尾加語境 tiebreak
if abs(scores.get("memory_write",0) - scores.get("device_control",0)) < 0.05:
    write_verb = r"(?:寫入|記入|存入|存低|記低|登記).{0,15}(?:指令|清單|庫|列表|記錄|規則)"
    if re.search(write_verb, text_lower):
        scores["memory_write"] = scores["memory_write"] + 0.05
        scores["device_control"] = max(0.0, scores["device_control"] - 0.05)
```

**影響評估**：
- ✅ 僅影響 memory_write vs device_control 打平邊界
- ✅ 不改變 cap 邏輯本身（避免全局影響）
- ⚠️ 長遠應考慮移除 cap 或改用 softmax 歸一化（Phase 2 優化項）

---

### 2.3 Bug B：RS Band-Power Boost 跨域污染

**觸發條件**：音頻場 band_power 默認值（beta=0.5 主導）透過 RS 計算給 device_control 附加分

**問題代碼**（`_score_by_rs_features()`）：
```python
# 原始邏輯：中等共振 + beta 主導 → device_control +0.3
if 0.3 <= R <= 0.7:
    bp_max = max(bp for bp in band_power.values())
    if band_power.get("beta", 0) == bp_max:
        scores["device_control"] = scores.get("device_control", 0.0) + 0.3
```

**觸發路徑**：
```
純文字分類 → band_power 默認 {alpha:0.33, beta:0.50, gamma:0.17}
→ beta=0.50 最高 → R=0.5（中等共振）
→ device_control 獲 +0.3 RS 附加分（×0.25 merge 權重 = +0.075）
→ 兩意圖打平時 device_control 勝出
```

**修復方案（最小改動）**：
```python
# 加 has_multimodal_labels 守衛
has_multimodal_labels = any(
    lbl.get("label", "").startswith(("visual:", "audio:", "entity:device", "operation:control"))
    for lbl in semantic_labels
)
if 0.3 <= R <= 0.7 and has_multimodal_labels:  # ← 加守衛條件
    bp_max = max(bp for bp in band_power.values())
    if band_power.get("beta", 0) == bp_max:
        scores["device_control"] += 0.3
```

**影響評估**：
- ✅ 有視覺/音頻 semantic_labels 的場景行為不變
- ✅ 純文字分類場景消除 beta 默認干擾
- ⚠️ 音頻 PoC 當前直接從 MFCC band_power 計算 R/S，不傳入 semantic_labels，此守衛對音頻路徑不生效（音頻路徑已通過 MFCC→band_power→R/S 注入，不依賴 RS boost）

---

### 2.4 Bug C：同分選取依賴字典插入順序

**觸發條件**：`_select_best()` 使用 `max()` 在兩個同分意圖中選取，結果取決於 Python 字典插入順序

**問題代碼**（`_select_best()`）：
```python
best_intent = max(merged_scores, key=merged_scores.get)
# 若 merged_scores = {"device_control": 0.4, "memory_write": 0.4}
# → max() 返回先插入的 "device_control"（字典順序）
# → 非語義決策，存在不確定性
```

**修復方案（最小改動）**：
不修改 `_select_best()` 本身，而是從源頭消除同分：
- Bug A 修復消除 memory_write vs device_control 打平
- Bug B 修復消除 RS boost 造成的意外 device_control 優勢
- tiebreak 規則作為最後防線

**影響評估**：
- ✅ 保持 `_select_best()` 邏輯簡單，無需引入複雜優先級排序
- ⚠️ 若 Phase 2 引入學習式加權，建議改為按語義優先級排序或使用 softmax 採樣

---

### 2.5 三個 Bug 的交互關係

```
Bug A（Cap 打平）
    ↓  使得兩意圖同分（1.0 vs 1.0）
Bug B（RS 跨域污染）
    ↓  在 merge 階段微微抬高 device_control（+0.075）
Bug C（字典順序決定）
    ↓  在 select_best 時「確認」了 device_control 的優先
    
三者疊加 → 純文字句「將啟動ESP32硬件寫入常用指令」誤判 device_control
修復順序：先消除 Bug B（降低 device_control 優勢）→ 再加 Bug A tiebreak → Bug C 自動消失
```

---

## 三、模塊接口規範

### 3.1 IntentClassifier 標準輸入

```python
IntentClassifier.classify(
    text: str,                          # 自然語言指令（必填）
    semantic_labels: List[Dict],        # 視覺/音頻語義標籤（可空列表）
    R: float,                           # Kuramoto 同步序參量 [0,1]
    S: float,                           # 語義張力 [0,1]
    band_power: Dict[str, float],       # 頻段能量 {alpha, beta, gamma}
    raw_phase: str = "",                # 原始相位字符串（審計用）
    pipeline_recovery: str = ""         # 管線恢復信息（審計用）
) -> IntentResult
```

**純文字場景（推薦默認值）：**
```python
clf.classify(
    text="啟動傳送帶",
    semantic_labels=[],                 # 空列表
    R=0.5, S=0.4,
    band_power={"alpha":0.33,"beta":0.33,"gamma":0.34}   # 均衡默認，避免 beta 偏高
)
```

**視覺增強場景：**
```python
clf.classify(
    text="有障礙物",
    semantic_labels=[{"label": "obstacle blocking the path", "confidence": 0.87}],
    R=coupled.R, S=coupled.S,
    band_power=coupled.band_power
)
```

### 3.2 MFCCPhaseMapper 標準輸入

```python
mapper.perceive(
    sample: AudioSampleResult,          # AudioSampler 輸出
    operator_text: str = "",            # 對應文字指令（增強語義）
    label: str = "unknown"             # 記憶標籤（審計用）
) -> dict  # {intent, confidence, R, S, band_power, elapsed_ms}
```

---

## 四、鎖定參數（Phase 1 封版）

以下參數在 Phase 1 測試期間固定，修改須重跑全量回歸：

| 參數 | 值 | 說明 |
|------|:--:|------|
| `threshold` | 0.3 | 意圖置信度輸出閾值 |
| `gamma_tau` | 0.3 | PTCF 時間常數 |
| `kappa_0` | 7.5 | Kuramoto 初始耦合強度 |
| `D0` | 0.005 | 擴散係數 |
| `k_S` | 4.0 | 語義張力放大係數 |
| `κ`（耦合） | 0.3 | 多模態耦合默認係數 |
| MFCC 係數 | 13 | DCT 截取係數數量 |
| Mel 濾波器 | 26 | Mel 濾波器組數量 |
| 採樣率 | 22050 Hz | 音頻標準採樣率 |

---

*本文件記錄架構決策與邊界條件，供技術審閱與後續開發使用。*  
*所有數據來自本機 PC 軟件層測試，不涉及任何真實工業硬件。*
