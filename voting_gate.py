"""
voting_gate — 定制非模板驗收投票閘門（v4 升級版）
======================================
審計Agent：用多維指標投票評分，評審訓練Agent產出嘅候選骨架。

鎖定參數（同 ptcf_postproc 一致）:
    threshold=0.3, gamma_tau=0.3, kappa_0=7.5, D0=0.005,
    k_S=4.0, position_weight=0.15, max_segment=7, steps_per_segment=20

壹、語義共振度（Semantic Resonance）— 輸入同輸出嘅語義輪廓吻合度
貳、無模板痕跡（Template-Free）   — 輸出冇固定字句/硬編碼模式
叁、記憶承接力（Memory Carryover）— 可承接前序記憶樹脈絡
肆、相位偏移多樣性（Phase Offset）— 同簇內輸出偏移量評分（v4 新增）
伍、輸入語境偏置（Input Context） — 句式/長度感知評分（v4 新增）
陸、語義標籤過濾（Semantic Tag）  — 類別契合度驗證（v4 新增）
柒、總分閘門（Aggregate Gate）    — 合格/留用/駁回三級判定

核心原則（絕不違反）:
  ❌ 唔用預設模板、硬寫規則
  ❌ 唔做「輸入A→彈出B」嘅查表程式
  ✅ 投票規則：輸出語義同輸入高度共振 + 無固定字句硬痕跡 + 可承接記憶樹脈絡
  ✅ 多維指標投票評分閘門
  ✅ v4 升級：相位偏移多樣性 + 輸入語境偏置 + 語義標籤契合度
"""

import math
import re
import json
import warnings
from typing import List, Dict, Optional, Any, Tuple
from dataclasses import dataclass, field
import difflib


# ============================================================
# §0  候選骨架數據結構
# ============================================================

@dataclass
class SampleResult:
    """單個測試樣本嘅結果"""
    sample_id: str
    input_text: str
    raw_output: str
    corrected_output: str
    phase_sync: float      # R 值（場同步序參量）
    recovery_pct: float    # 字符還原率 %
    weight: float          # 測試權重
    score: float           # 加權分數
    level_tag: str = ""    # 難度標籤


@dataclass
class CandidateSkeleton:
    """候選骨架 — 由訓練Agent產出嘅一套完整測試結果"""
    candidate_id: str
    rank: int
    params: Dict[str, float]
    avg_recovery: float     # 平均還原率
    avg_r_t: float          # 平均場同步序參量 R
    weighted_score: float   # 加權總分
    samples: List[SampleResult] = field(default_factory=list)

    @classmethod
    def from_json(cls, path: str) -> "CandidateSkeleton":
        """從 JSON 檔案載入候選骨架"""
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)

        samples = []
        for d in data.get('detail', []):
            samples.append(SampleResult(
                sample_id=d.get('id', ''),
                input_text=d.get('input', ''),
                raw_output=d.get('raw_output', ''),
                corrected_output=d.get('corrected_output', ''),
                phase_sync=d.get('phase_sync', 0.0),
                recovery_pct=d.get('recovery_pct', 0.0),
                weight=d.get('weight', 1.0),
                score=d.get('score', 0.0),
                level_tag=d.get('level_tag', ''),
            ))

        return cls(
            candidate_id=data.get('candidate_id', ''),
            rank=data.get('rank', 0),
            params=data.get('params', {}),
            avg_recovery=data.get('avg_recovery', 0.0),
            avg_r_t=data.get('avg_r_t', 0.0),
            weighted_score=data.get('weighted_score', 0.0),
            samples=samples,
        )


# ============================================================
# §1  語義共振度（Semantic Resonance）— 1-5分
#   用 engine.state.R 同 cluster quality 做量化
#   R > 0.7 算及格，R > 0.9 算優秀
# ============================================================

class SemanticResonanceScorer:
    """語義共振度評分器

    從候選骨架嘅 phase_sync (R) 同 cluster coherence 推導
    輸入同輸出之間嘅語義輪廓吻合度。

    評分邏輯（非模板，係連續函數）:
      - 提取所有樣本嘅 phase_sync 值 → 計算加權平均 R̄
      - 用 R̄ 映射到 1-5 分，非線性映射
      - 同時考慮 R 嘅穩定性（低方差加分）

    分數映射（連續，無硬斷點，僅指引）:
      R̄ < 0.5   → 1-2分（低共振）
      0.5 ≤ R̄ < 0.7 → 2-3分（中等共振）
      0.7 ≤ R̄ < 0.9 → 3-4分（良好共振，及格以上）
      R̄ ≥ 0.9   → 4-5分（優秀共振）
    """

    _LOCKED_PARAMS = {
        'kappa_0': 7.5,
        'threshold': 0.3,
    }

    def __init__(self, kappa_0: float = 7.5):
        self.kappa_0 = kappa_0

    def score(self, candidate: CandidateSkeleton) -> Tuple[int, Dict[str, Any]]:
        """為候選骨架計算語義共振度分數

        Args:
            candidate: 候選骨架

        Returns:
            (分數 1-5, 詳細分析 dict)
        """
        if not candidate.samples:
            return 1, {"error": "無樣本數據", "raw_R": 0.0, "adjusted_R": 0.0}

        # --- 1. 計算加權平均 R ---
        total_weight = sum(s.weight for s in candidate.samples)
        if total_weight <= 0:
            weighted_R = candidate.avg_r_t
        else:
            weighted_R = sum(
                s.phase_sync * s.weight for s in candidate.samples
            ) / total_weight

        # 若無樣本級 weight，fallback 到 avg_r_t
        if weighted_R <= 0 and candidate.avg_r_t > 0:
            weighted_R = candidate.avg_r_t

        # --- 2. R 穩定性（方差懲罰/獎勵）---
        if len(candidate.samples) > 1:
            r_values = [s.phase_sync for s in candidate.samples if s.phase_sync > 0]
            if r_values:
                r_mean = sum(r_values) / len(r_values)
                r_var = sum((v - r_mean) ** 2 for v in r_values) / len(r_values)
                # 低方差（穩定同步）→ 加分
                stability_bonus = max(0.0, 0.1 * (1.0 - math.sqrt(r_var)))
            else:
                stability_bonus = 0.0
        else:
            stability_bonus = 0.0

        # --- 3. 還原率輔助校正 ---
        # 高還原率 + 高 R → 語義共振更可信
        recovery_bonus = 0.0
        if candidate.avg_recovery > 0:
            # recovery_pct -> normalized [0,1], only contribute if R also high
            recovery_norm = min(candidate.avg_recovery / 100.0, 1.0)
            if weighted_R > 0.6:
                recovery_bonus = 0.15 * recovery_norm

        # --- 4. 調整後 R ---
        adjusted_R = weighted_R + stability_bonus + recovery_bonus
        adjusted_R = max(0.0, min(1.0, adjusted_R))

        # --- 5. 非線性映射到 1-5 分（連續函數，無硬斷點）---
        # sigmoid-like 映射：以 R=0.85 為中心
        if adjusted_R >= 0.95:
            score_val = 5.0
        elif adjusted_R >= 0.90:
            score_val = 4.5 + (adjusted_R - 0.90) * 10.0  # 4.5 ~ 5.0
        elif adjusted_R >= 0.70:
            score_val = 3.0 + (adjusted_R - 0.70) * 7.5   # 3.0 ~ 4.5
        elif adjusted_R >= 0.50:
            score_val = 2.0 + (adjusted_R - 0.50) * 5.0   # 2.0 ~ 3.0
        elif adjusted_R >= 0.30:
            score_val = 1.0 + (adjusted_R - 0.30) * 5.0   # 1.0 ~ 2.0
        else:
            score_val = max(1.0, adjusted_R * 3.33)        # 0 ~ 1.0

        final_score = max(1, min(5, round(score_val)))

        detail = {
            "weighted_R": round(weighted_R, 4),
            "adjusted_R": round(adjusted_R, 4),
            "stability_bonus": round(stability_bonus, 4),
            "recovery_bonus": round(recovery_bonus, 4),
            "R_criterion": "優秀 (R ≥ 0.9)" if weighted_R >= 0.9
                           else "及格 (R ≥ 0.7)" if weighted_R >= 0.7
                           else "偏低 (R < 0.7)",
            "n_samples": len(candidate.samples),
        }

        return final_score, detail


# ============================================================
# §2  無模板痕跡（Template-Free）— 1-5分
#   檢查 output 嘅字符多樣性（unique chars / total chars ratio）
#   多樣性 > 0.5 算自然，< 0.3 算模板化
# ============================================================

class TemplateFreeScorer:
    """無模板痕跡評分器

    檢查輸出的字符多樣性、n-gram 重複率、固定句式模式。

    多維度檢測:
      1. 字符多樣性（unique/total ratio）— 基礎指標
      2. n-gram 熵（bigram/trigram 多樣性）— 句式模板檢測
      3. 固定前綴/後綴模式 — 硬編碼痕跡
      4. 重複片段比率 — 複製粘貼檢測

    分數指引:
      多樣性 > 0.5 → 自然（4-5分）
      多樣性 0.3-0.5 → 輕微模板化（2-3分）
      多樣性 < 0.3 → 高度模板化（1分）
    """

    def __init__(self, ngram_max: int = 3):
        self.ngram_max = ngram_max

    def _char_diversity(self, text: str) -> float:
        """字符多樣性比率: unique_chars / total_chars"""
        if not text:
            return 0.0
        total = len(text)
        unique = len(set(text))
        return unique / total if total > 0 else 0.0

    def _ngram_entropy(self, text: str, n: int = 2) -> float:
        """n-gram 熵: 高熵 = 高多樣性 = 自然"""
        if not text or len(text) < n:
            return 0.0

        ngrams = {}
        for i in range(len(text) - n + 1):
            gram = text[i:i + n]
            ngrams[gram] = ngrams.get(gram, 0) + 1

        total = sum(ngrams.values())
        if total == 0:
            return 0.0

        # Shannon entropy
        entropy = -sum(
            (cnt / total) * math.log2(cnt / total)
            for cnt in ngrams.values()
        )
        # Normalize by max possible entropy (uniform distribution)
        max_entropy = math.log2(min(total, len(ngrams)))
        return entropy / max_entropy if max_entropy > 0 else 0.0

    def _detect_fixed_patterns(self, text: str) -> float:
        """檢測固定句式模式，返回懲罰因子 [0,1]
        0 = 無硬編碼，1 = 高度模板化
        """
        if not text:
            return 0.5  # 空字串無法判定

        penalty = 0.0
        checks = 0

        # Check 1: 重複相同結構（如不斷重複同一短語）
        if len(text) >= 6:
            # 將文字切片成 3-char segments，檢查重複率
            segments = [text[i:i+3] for i in range(0, len(text)-2)]
            if segments:
                unique_seg = len(set(segments))
                total_seg = len(segments)
                repeat_ratio = 1.0 - (unique_seg / total_seg)
                # 如果重複率高，表示可能有模板
                if repeat_ratio > 0.6:
                    penalty += 0.3
                elif repeat_ratio > 0.4:
                    penalty += 0.15
                checks += 1

        # Check 2: 檢查開頭/結尾是否樣板化
        # 如果開頭字元與結尾字元在同一小集合內反覆出現
        if len(text) >= 10:
            prefix_set = set(text[:5])
            suffix_set = set(text[-5:])
            overlap = prefix_set & suffix_set
            # 如果前後綴共享的字符過多，可能係模板填充
            if len(overlap) >= 3 and len(prefix_set) <= 4:
                penalty += 0.2
            checks += 1

        # Check 3: 空格/分隔符分佈
        space_count = text.count(' ')
        if space_count > 0 and len(text) > 0:
            space_ratio = space_count / len(text)
            # 極端空格比率可能暗示模板填充（如 "A B C D"）
            if space_ratio > 0.35:
                penalty += 0.2
            elif space_ratio > 0.25:
                penalty += 0.1
            checks += 1

        # Check 4: 句子結構多樣性（多句時）
        sentences = re.split(r'[。！？.!?\n]', text)
        sentences = [s.strip() for s in sentences if s.strip()]
        if len(sentences) >= 2:
            # 檢查句子長度方差 — 如果所有句子長度幾乎相同，可能有模板
            lengths = [len(s) for s in sentences]
            if lengths:
                avg_len = sum(lengths) / len(lengths)
                var_len = sum((l - avg_len) ** 2 for l in lengths) / len(lengths)
                # 標準差 < 0.5 * 平均長度 → 可能模板化
                if math.sqrt(var_len) < 0.3 * avg_len:
                    penalty += 0.2
                checks += 1

        return min(1.0, penalty / max(checks, 1)) if checks > 0 else 0.0

    def score(self, candidate: CandidateSkeleton) -> Tuple[int, Dict[str, Any]]:
        """為候選骨架計算無模板痕跡分數

        Args:
            candidate: 候選骨架

        Returns:
            (分數 1-5, 詳細分析 dict)
        """
        # --- 從所有樣本收集輸出文字 ---
        all_outputs = []
        for s in candidate.samples:
            text = (s.corrected_output or s.raw_output or '').strip()
            if text:
                all_outputs.append(text)

        if not all_outputs:
            # 沒有輸出文字 → 用 input 替代（保守評估）
            all_outputs = [s.input_text for s in candidate.samples if s.input_text]

        if not all_outputs:
            return 1, {"error": "無輸出文字可分析"}

        combined = ''.join(all_outputs)

        # --- 指標 1: 字符多樣性 ---
        diversity = self._char_diversity(combined)

        # --- 指標 2: n-gram 熵（bigram + trigram）---
        bigram_entropy = self._ngram_entropy(combined, 2)
        trigram_entropy = self._ngram_entropy(combined, 3) if len(combined) >= 3 else 0.5
        avg_ngram_entropy = (bigram_entropy + trigram_entropy) / 2.0

        # --- 指標 3: 固定模式懲罰 ---
        pattern_penalty = self._detect_fixed_patterns(combined)

        # --- 綜合評分（連續映射到 1-5）---
        # diversity 權重 0.5，ngram_entropy 權重 0.3，pattern_penalty 權重 0.2
        raw_naturalness = (
            0.5 * diversity +
            0.3 * avg_ngram_entropy +
            0.2 * (1.0 - pattern_penalty)
        )

        # 映射到 1-5 分
        if raw_naturalness >= 0.70:
            score_val = 4.5 + (raw_naturalness - 0.70) * 2.5   # 4.5 ~ 5.0
        elif raw_naturalness >= 0.50:
            score_val = 3.0 + (raw_naturalness - 0.50) * 7.5   # 3.0 ~ 4.5
        elif raw_naturalness >= 0.30:
            score_val = 1.5 + (raw_naturalness - 0.30) * 7.5   # 1.5 ~ 3.0
        else:
            score_val = max(1.0, raw_naturalness * 5.0)        # 0 ~ 1.5

        final_score = max(1, min(5, round(score_val)))

        detail = {
            "char_diversity": round(diversity, 4),
            "bigram_entropy": round(bigram_entropy, 4),
            "trigram_entropy": round(trigram_entropy, 4),
            "avg_ngram_entropy": round(avg_ngram_entropy, 4),
            "pattern_penalty": round(pattern_penalty, 4),
            "raw_naturalness": round(raw_naturalness, 4),
            "total_chars": len(combined),
            "unique_chars": len(set(combined)),
            "diversity_criterion": "自然 (> 0.5)" if diversity > 0.5
                                   else "模板化風險 (< 0.5)",
        }

        return final_score, detail


# ============================================================
# §3  記憶承接力（Memory Carryover）— 1-5分
#   用 memory_router.LanguageIsolatedMemoryTree 查詢相關記憶
#   有喚醒歷史記憶 +1
# ============================================================

class MemoryCarryoverScorer:
    """記憶承接力評分器

    評估候選骨架能否承接前序 memory_router 記憶樹脈絡。

    評分維度:
      1. 輸入文字能否喚醒記憶樹中的歷史記憶
      2. 記憶喚醒強度（共振係數）
      3. 喚醒記憶的多樣性（不同來源）
      4. 對比無記憶狀態下的表現提升

    使用 memory_router 的 LanguageIsolatedMemoryTree 查詢。
    如果 memory_router 不可用，用 fallback 語義相似度分析。
    """

    def __init__(self, memory_tree: Optional[Any] = None):
        """初始化記憶承接評分器

        Args:
            memory_tree: Optional[LanguageIsolatedMemoryTree] 實例
                         若為 None，嘗試自動導入
        """
        self._memory_tree = memory_tree
        self._memory_router_available = False
        self._try_import_memory_router()

    def _try_import_memory_router(self):
        """嘗試導入 memory_router 模組"""
        try:
            from memory_router import LanguageIsolatedMemoryTree, detect_language
            self._LanguageIsolatedMemoryTree = LanguageIsolatedMemoryTree
            self._detect_language = detect_language
            self._memory_router_available = True
        except ImportError:
            self._LanguageIsolatedMemoryTree = None
            self._detect_language = None
            self._memory_router_available = False

    def _ensure_memory_tree(self) -> Any:
        """確保記憶樹可用，必要時創建新實例"""
        if self._memory_tree is not None:
            return self._memory_tree
        if self._memory_router_available and self._LanguageIsolatedMemoryTree is not None:
            self._memory_tree = self._LanguageIsolatedMemoryTree()
        return self._memory_tree

    def _semantic_overlap(self, text_a: str, text_b: str) -> float:
        """計算兩段文字嘅語義重疊度（基於字符集 + 關鍵詞）

        唔用固定關鍵詞表，係用動態特徵提取。
        """
        if not text_a or not text_b:
            return 0.0

        # 提取中文字元 + 英文詞
        chars_a = set(re.findall(r'[\u4e00-\u9fff]', text_a))
        chars_b = set(re.findall(r'[\u4e00-\u9fff]', text_b))

        words_a = set(re.findall(r'[a-zA-Z0-9_]+', text_a.lower()))
        words_b = set(re.findall(r'[a-zA-Z0-9_]+', text_b.lower()))

        # Char overlap (CJK)
        char_jaccard = 0.0
        all_chars = chars_a | chars_b
        if all_chars:
            char_jaccard = len(chars_a & chars_b) / len(all_chars)

        # Word overlap (ASCII)
        word_jaccard = 0.0
        all_words = words_a | words_b
        if all_words:
            word_jaccard = len(words_a & words_b) / len(all_words)

        # Combined overlap
        combined = 0.6 * char_jaccard + 0.4 * word_jaccard
        return combined

    def score(
        self,
        candidate: CandidateSkeleton,
        memory_tree: Optional[Any] = None,
    ) -> Tuple[int, Dict[str, Any]]:
        """為候選骨架計算記憶承接力分數

        Args:
            candidate: 候選骨架
            memory_tree: 可選的記憶樹實例（覆蓋 self._memory_tree）

        Returns:
            (分數 1-5, 詳細分析 dict)
        """
        if memory_tree is not None:
            self._memory_tree = memory_tree

        # --- 從樣本輸入文字分析 ---
        input_texts = [s.input_text for s in candidate.samples if s.input_text]
        if not input_texts:
            return 1, {"error": "無輸入文字可分析"}

        # --- 嘗試用 memory_router 查詢 ---
        mt = self._ensure_memory_tree()
        awakened_count = 0
        total_resonance = 0.0
        awakened_ids = set()
        per_sample_results = []

        if mt is not None and hasattr(mt, 'awaken_by_resonance'):
            # 有真實記憶樹 → 用共振喚醒
            for text in input_texts:
                # 將文字轉為頻率譜近似（用字符編碼推導）
                char_codes = [ord(c) / 65536.0 for c in text[:20]]
                freq_spectrum = char_codes if char_codes else [0.5]

                # 偵測語言
                lang = "unknown"
                if self._memory_router_available and self._detect_language is not None:
                    try:
                        lang = self._detect_language(text)
                    except Exception:
                        lang = "unknown"

                try:
                    awakened = mt.awaken_by_resonance(freq_spectrum, language=lang)
                except Exception:
                    try:
                        awakened = mt.awaken_by_resonance(freq_spectrum)
                    except Exception:
                        awakened = []

                for root in awakened:
                    if hasattr(root, 'root_id'):
                        awakened_ids.add(root.root_id)
                    if hasattr(root, 'value_score'):
                        total_resonance += root.value_score
                awakened_count += len(awakened)

                per_sample_results.append({
                    "text": text,
                    "language": lang,
                    "awakened": len(awakened),
                })
        else:
            # Fallback: 樣本間語義重疊度推測記憶承接潛力
            # 如果多個樣本共享語義特徵，表示可以承接前序記憶
            for i, text in enumerate(input_texts):
                overlaps = []
                for j, other in enumerate(input_texts):
                    if i != j:
                        o = self._semantic_overlap(text, other)
                        overlaps.append(o)
                avg_overlap = sum(overlaps) / len(overlaps) if overlaps else 0.0
                if avg_overlap > 0.15:
                    awakened_count += 1
                    total_resonance += avg_overlap

                per_sample_results.append({
                    "text": text,
                    "language": "unknown (fallback)",
                    "avg_semantic_overlap": round(avg_overlap, 4),
                    "awakened_estimate": 1 if avg_overlap > 0.15 else 0,
                })

        # --- 計分 ---
        # 有喚醒歷史記憶 +1 base，喚醒強度 + 多樣性
        if awakened_count > 0:
            # 每個喚醒加 0.5 分，最多加 2 分
            activation_score = min(2.0, 0.5 + awakened_count * 0.3)
            # 共振強度貢獻
            resonance_score = min(1.0, total_resonance * 1.5)
            # 多樣性加分（喚醒不同記憶）
            diversity_bonus = min(1.0, len(awakened_ids) * 0.25) if awakened_ids else 0.0

            raw_score = 1.0 + activation_score + resonance_score + diversity_bonus
        else:
            # 無喚醒 → 最低分
            raw_score = 1.0

        # 確保 1-5 分範圍
        final_score = max(1, min(5, round(raw_score)))

        detail = {
            "memory_router_available": self._memory_router_available,
            "awakened_count": awakened_count,
            "unique_awakened_roots": len(awakened_ids),
            "total_resonance": round(total_resonance, 4),
            "per_sample": per_sample_results,
            "raw_score": round(raw_score, 4),
            "memory_carryover": "有喚醒歷史記憶" if awakened_count > 0
                                else "未喚醒記憶（獨立樣本）",
        }

        return final_score, detail


# ============================================================
# §3.5  相位偏移多樣性評分（Phase Offset Diversity）— 1-5分
#   v4 新增：處理同相位簇內多個候選嘅輸出差異
#   偏移量 8%-15% 得高分，<5% 低分，>20% 中間分
# ============================================================

class PhaseOffsetScorer:
    """相位偏移多樣性評分器（v4 新增）

    對同一相位簇嘅多個候選輸出，評估彼此之間嘅字符級偏移量，
    確保多樣性充足但唔偏離語義。

    偏移量評分規則:
      - 8%-15%   → 高偏移（4-5分）— 理想多樣性範圍
      - 15%-20%  → 中等偏移（3分）— 仍可接受
      - >20%     → 過度偏移（2-3分）— 可能語義偏離
      - <5%      → 極低偏移（1-2分）— 近乎複製，多樣性不足

    使用序列匹配比率（difflib.SequenceMatcher）計算偏移量，
    唔用固定關鍵詞或模板。
    """

    @staticmethod
    def _compute_offset(text_a: str, text_b: str) -> float:
        """計算兩段文字嘅字符級偏移比率

        使用 difflib 嘅 SequenceMatcher 計算差異比率，
        返回 [0, 1] 範圍，1 = 完全唔同，0 = 完全相同。

        Args:
            text_a: 第一段文字
            text_b: 第二段文字

        Returns:
            偏移比率 [0, 1]
        """
        if not text_a and not text_b:
            return 0.0
        if not text_a or not text_b:
            return 1.0

        matcher = difflib.SequenceMatcher(None, text_a, text_b)
        # ratio() 返回相似度 [0,1]，偏移 = 1 - 相似度
        similarity = matcher.ratio()
        return 1.0 - similarity

    def score_cluster(self, cluster_outputs: List[str]) -> Tuple[float, Dict[str, Any]]:
        """對同一簇嘅多個輸出計算相位偏移分數

        Args:
            cluster_outputs: 同一相位簇嘅多個輸出文字列表

        Returns:
            (偏移分數 1.0-5.0, 詳細分析 dict)
        """
        n = len(cluster_outputs)

        if n < 2:
            # 少於 2 個輸出無法計算簇內偏移
            return 3.0, {
                "error": "簇內輸出不足 2 個，無法計算相位偏移",
                "n_outputs": n,
                "offset": "N/A",
                "offset_ratio": 0.0,
                "interpretation": "單一輸出，無需多樣性評估",
            }

        # 計算所有輸出嘅文本（取 corrected_output 或 raw_output）
        texts = []
        for out in cluster_outputs:
            text = (out or '').strip()
            if text:
                texts.append(text)

        if len(texts) < 2:
            return 3.0, {
                "error": "有效輸出不足 2 個",
                "n_outputs": len(texts),
            }

        # 計算所有 pairwise 偏移量
        pairwise_offsets = []
        for i in range(len(texts)):
            for j in range(i + 1, len(texts)):
                offset = self._compute_offset(texts[i], texts[j])
                pairwise_offsets.append(offset)

        # 平均偏移量
        avg_offset = sum(pairwise_offsets) / len(pairwise_offsets) if pairwise_offsets else 0.0

        # 偏移量映射到分數
        # 8%-15% → 高分 (4-5)
        # 15%-20% → 中等 (3)
        # >20% → 中間偏低 (2-3)
        # 5%-8% → 中等偏低 (2-3)
        # <5% → 低分 (1-2)
        if 0.08 <= avg_offset <= 0.15:
            # 理想範圍：8%-15%
            # 峰值喺 11.5%，向兩邊線性下降
            peak_val = 4.8
            if avg_offset <= 0.115:
                score_val = 4.0 + (avg_offset - 0.08) * (4.8 - 4.0) / (0.115 - 0.08)
            else:
                score_val = 4.8 - (avg_offset - 0.115) * (4.8 - 4.0) / (0.15 - 0.115)
            interpretation = "理想多樣性範圍"
        elif 0.15 < avg_offset <= 0.20:
            # 中等偏高：15%-20%，得分 3.0-4.0
            score_val = 4.0 - (avg_offset - 0.15) * (4.0 - 3.0) / (0.20 - 0.15)
            interpretation = "中等偏移，多樣性足夠但偏高"
        elif avg_offset > 0.20:
            # 過度偏移：>20%，得分 2.0-3.0
            score_val = max(2.0, 3.0 - (avg_offset - 0.20) * (3.0 - 2.0) / 0.20)
            interpretation = "過度偏移，可能語義偏離"
        elif 0.05 <= avg_offset <= 0.08:
            # 5%-8% 偏低
            score_val = 3.0 - (0.08 - avg_offset) * (3.0 - 2.0) / (0.08 - 0.05)
            interpretation = "偏移偏低，多樣性略不足"
        else:  # avg_offset < 0.05
            # 極低偏移 < 5%
            score_val = max(1.0, 2.0 - (0.05 - avg_offset) * (2.0 - 1.0) / 0.05)
            interpretation = "極低偏移，近乎複製，多樣性嚴重不足"

        final_score = max(1.0, min(5.0, score_val))

        # 計算每對嘅偏移明細
        pair_details = []
        idx = 0
        for i in range(len(texts)):
            for j in range(i + 1, len(texts)):
                pair_details.append({
                    "pair": f"output_{i}_vs_{j}",
                    "offset_pct": round(pairwise_offsets[idx] * 100, 2),
                })
                idx += 1

        detail = {
            "n_outputs": n,
            "n_valid_texts": len(texts),
            "avg_offset_pct": round(avg_offset * 100, 2),
            "min_offset_pct": round(min(pairwise_offsets) * 100, 2) if pairwise_offsets else 0.0,
            "max_offset_pct": round(max(pairwise_offsets) * 100, 2) if pairwise_offsets else 0.0,
            "score": round(final_score, 2),
            "interpretation": interpretation,
            "pairwise_offsets_pct": [
                round(o * 100, 2) for o in pairwise_offsets
            ],
            "pair_details": pair_details,
        }

        return final_score, detail


# ============================================================
# §3.6  輸入語境偏置評分（Input Context Bias）— ±調整分
#   v4 新增：根據輸入句式/長度調整評分偏好
# ============================================================

class InputContextScorer:
    """輸入語境偏置評分器（v4 新增）

    根據輸入文字嘅特徵（長度、句式類型）調整對輸出嘅偏好評分。

    規則:
      1. 短輸入（≤7 字）→ 傾向簡短應答（2-4 字詞組）
      2. 長輸入（>7 字）→ 傾向多片段拼接（4-10 字）
      3. 問句句式（含「嗎」「呢」「呀」「？」）→ 優先 query 類別回應
      4. 指令句式（含「吩咐」「執行」「搞掂」）→ 優先 command/ack 類別回應

    輸出嘅 bias 值範圍: -1（強烈不匹配）至 +1（強烈匹配）
    """

    # 問句標記 — 更精準：必須有句尾疑問語氣或問號
    QUESTION_MARKS = re.compile(r'[嗎麼？\?]|呀$|呢$|呢\?|嗎$|麼$')
    # 指令標記 — 先檢查，避免「呢」等非疑問用法誤觸
    COMMAND_MARKS = re.compile(r'(吩咐|執行|搞掂|指示|命令|要求|操作|運行|啟動|設置|處理|完成)')

    @staticmethod
    def _detect_input_type(input_text: str) -> Dict[str, Any]:
        """檢測輸入類型及特徵

        Args:
            input_text: 輸入文字

        Returns:
            包含類型資訊嘅 dict
        """
        text = input_text.strip()
        length = len(text)

        input_type = "neutral"
        # 先檢查指令標記（更具體），再檢查問句標記
        if InputContextScorer.COMMAND_MARKS.search(text):
            input_type = "command"
        elif InputContextScorer.QUESTION_MARKS.search(text):
            input_type = "query"

        length_category = "short" if length <= 7 else "long"

        return {
            "text": text,
            "length": length,
            "length_category": length_category,
            "input_type": input_type,
        }

    @staticmethod
    def _classify_output(output_text: str) -> Dict[str, Any]:
        """對輸出文字進行類別分類

        Args:
            output_text: 輸出文字

        Returns:
            包含分類資訊嘅 dict
        """
        text = output_text.strip() if output_text else ""
        length = len(text)

        # 分類: query / command / casual / status / ack / neutral
        category = "neutral"

        # query 類別 — 提問、解釋、描述（用精準問句標記）
        if re.search(r'[嗎麼？\?]|嗎$|麼$|呢\?|呀\?', text):
            category = "query"
        # command/ack 類別 — 執行確認、響應（精準匹配，避免誤觸 status 詞）
        elif re.search(r'(明白|收到|遵命|好的|好嘅|即刻行動|馬上辦|正在做|已辦妥|收妥)', text):
            category = "ack"
        elif re.search(r'(吩咐|執行|搞掂|指示|命令|要求)', text):
            category = "command"
        # casual 類別 — 閒聊、打招呼
        elif re.search(r'(哈囉|你好|今日|天氣|食咗|得閒|幾好)', text):
            category = "casual"
        # status 類別 — 狀態報告
        elif re.search(r'(狀態|情況|進度|完成度|百分比|%|rate|完成率|當前|\d+%|\d+％)', text):
            category = "status"

        # 長度特徵
        if length <= 4:
            length_desc = "短詞組 (≤4字)"
        elif length <= 10:
            length_desc = "標準短語 (5-10字)"
        else:
            length_desc = "長句 (>10字)"

        return {
            "text": text,
            "length": length,
            "category": category,
            "length_desc": length_desc,
        }

    def score(self, input_text: str, output_text: str) -> Tuple[float, Dict[str, Any]]:
        """計算輸入語境偏置適應度

        Args:
            input_text: 輸入文字
            output_text: 輸出文字

        Returns:
            (bias 值 -1.0 ~ +1.0, 詳細分析 dict)
            -1 = 強烈不匹配, +1 = 強烈匹配
        """
        input_info = self._detect_input_type(input_text)
        output_info = self._classify_output(output_text)

        input_len = input_info["length"]
        input_type = input_info["input_type"]
        input_len_cat = input_info["length_category"]
        output_len = output_info["length"]
        output_cat = output_info["category"]

        bias = 0.0
        reasons = []

        # --- 規則 1: 短輸入 → 傾向簡短應答 ---
        if input_len_cat == "short":
            # 輸入 ≤7 字，期望輸出 2-4 字詞組
            if 2 <= output_len <= 4:
                bias += 0.5
                reasons.append(f"短輸入 ({input_len}字) + 簡短應答 ({output_len}字) ✓")
            elif 5 <= output_len <= 8:
                bias += 0.1  # 尚可接受
                reasons.append(f"短輸入 ({input_len}字) + 適中應答 ({output_len}字) ○")
            else:
                bias -= 0.3
                reasons.append(f"短輸入 ({input_len}字) + 過長應答 ({output_len}字) ✗")
        else:
            # 長輸入 >7 字 → 傾向多片段拼接（4-10 字）
            if 4 <= output_len <= 10:
                bias += 0.4
                reasons.append(f"長輸入 ({input_len}字) + 適中應答 ({output_len}字) ✓")
            elif output_len > 10:
                bias += 0.2  # 長對長
                reasons.append(f"長輸入 ({input_len}字) + 長應答 ({output_len}字) ○")
            else:
                bias -= 0.2
                reasons.append(f"長輸入 ({input_len}字) + 過短應答 ({output_len}字) ✗")

        # --- 規則 2: 問句句式 → 優先 query 類別 ---
        if input_type == "query":
            if output_cat == "query":
                bias += 0.5
                reasons.append(f"問句輸入 + query 回應 ✓")
            elif output_cat == "ack":
                bias += 0.1
                reasons.append(f"問句輸入 + ack 回應 ○")
            elif output_cat == "casual":
                bias -= 0.4
                reasons.append(f"問句輸入 + casual 回應 ✗")
            elif output_cat == "status":
                bias -= 0.2
                reasons.append(f"問句輸入 + status 回應 ✗")
            else:
                bias += 0.0
                reasons.append(f"問句輸入 + neutral 回應 —")

        # --- 規則 3: 指令句式 → 優先 command/ack 類別 ---
        if input_type == "command":
            if output_cat in ("command", "ack"):
                bias += 0.5
                reasons.append(f"指令輸入 + {output_cat} 回應 ✓")
            elif output_cat == "casual":
                bias -= 0.4
                reasons.append(f"指令輸入 + casual 回應 ✗")
            elif output_cat == "query":
                bias -= 0.2
                reasons.append(f"指令輸入 + query 回應 ✗")
            else:
                bias += 0.0
                reasons.append(f"指令輸入 + neutral 回應 —")

        # 規範化到 [-1, 1]
        final_bias = max(-1.0, min(1.0, bias))

        detail = {
            "input": input_info,
            "output": output_info,
            "raw_bias": round(bias, 4),
            "final_bias": round(final_bias, 4),
            "reasons": reasons,
            "interpretation": self._interpret_bias(final_bias),
        }

        return final_bias, detail

    @staticmethod
    def _interpret_bias(bias: float) -> str:
        """解釋 bias 值"""
        if bias >= 0.6:
            return "強烈匹配 — 輸出符合輸入語境預期"
        elif bias >= 0.2:
            return "基本匹配 — 輸出大致符合輸入語境"
        elif bias >= -0.2:
            return "中立 — 無明顯匹配或偏差"
        elif bias >= -0.6:
            return "輕微不匹配 — 輸出可改進"
        else:
            return "強烈不匹配 — 輸出與輸入語境不符"


# ============================================================
# §3.7  語義標籤契合度過濾（Semantic Tag Filter）— 通過/警告/駁回
#   v4 新增：確保候選輸出嘅類別匹配輸入萃取嘅語義標籤
# ============================================================

class SemanticTagFilter:
    """語義標籤契合度過濾器（v4 新增）

    確保候選輸出嘅 category 匹配輸入萃取語義標籤嘅類別。
    使用關鍵詞分析而非固定模板，動態分類。

    過濾規則:
      - command 輸入 → 唔應該出 casual 回應
      - query 輸入 → 唔應該出 status 回應
      - 類別匹配 → 通過
      - 類別不匹配但非衝突 → 警告
      - 類別衝突 → 駁回 (-1 penalty)
    """

    # 衝突規則定義
    CONFLICT_RULES = {
        "command": {"casual"},      # command 輸入不應出 casual
        "query": {"status"},        # query 輸入不應出 status
        "neutral": set(),           # neutral 無限制
    }

    def __init__(self):
        self._input_classifier = InputContextScorer._detect_input_type
        self._output_classifier = InputContextScorer._classify_output

    def validate(self, input_text: str, output_text: str) -> Tuple[str, Dict[str, Any]]:
        """驗證輸入輸出嘅類別契合度

        Args:
            input_text: 輸入文字
            output_text: 輸出文字

        Returns:
            (驗證結果: "pass" / "warn" / "reject", 詳細分析 dict)
        """
        input_info = self._input_classifier(input_text)
        output_info = self._output_classifier(output_text)

        input_type = input_info["input_type"]
        output_cat = output_info["category"]

        # --- Step 1: 檢查衝突 ---
        forbidden = self.CONFLICT_RULES.get(input_type, set())
        if output_cat in forbidden:
            return "reject", {
                "input_type": input_type,
                "output_category": output_cat,
                "verdict": "駁回 — 類別衝突",
                "reason": f"輸入為 {input_type}，輸出為 {output_cat}（不允許）",
                "conflict_rule": f"{input_type} → 不應出 {output_cat}",
                "severity": "high",
            }

        # --- Step 2: 檢查弱不匹配 ---
        # query 輸入出 casual → 警告（非嚴格衝突）
        if input_type == "query" and output_cat == "casual":
            return "warn", {
                "input_type": input_type,
                "output_category": output_cat,
                "verdict": "警告 — 輕微不匹配",
                "reason": f"輸入為 {input_type}，輸出為 {output_cat}（非理想但可接受）",
                "severity": "low",
            }

        # command 輸入出 query → 警告
        if input_type == "command" and output_cat == "query":
            return "warn", {
                "input_type": input_type,
                "output_category": output_cat,
                "verdict": "警告 — 輕微不匹配",
                "reason": f"輸入為 {input_type}，輸出為 {output_cat}（非理想但可接受）",
                "severity": "low",
            }

        # --- Step 3: 通過 ---
        return "pass", {
            "input_type": input_type,
            "output_category": output_cat,
            "verdict": "通過 — 類別契合",
            "reason": f"輸入為 {input_type}，輸出為 {output_cat}（兼容）",
            "severity": "none",
        }


# ============================================================
# §4  綜合投票閘門（Aggregate Voting Gate）— v4 升級版
# ============================================================

@dataclass
class VoteResult:
    """一個候選骨架嘅完整投票結果（v4 擴充版）"""
    candidate_id: str
    semantic_resonance: Tuple[int, Dict]       # (分數, 詳細)
    template_free: Tuple[int, Dict]            # (分數, 詳細)
    memory_carryover: Tuple[int, Dict]         # (分數, 詳細)
    phase_offset: Tuple[float, Dict]           # (分數, 詳細) — v4 新增
    input_context_bias: Tuple[float, Dict]     # (bias, 詳細) — v4 新增
    semantic_tag: Tuple[str, Dict]             # (結果, 詳細) — v4 新增
    base_score: int                            # 三項基礎分 (3-15)
    phase_offset_weighted: float               # 相位偏移加權貢獻
    total_adjusted_score: float                # 調整後總分
    verdict: str                               # 判決: 合格掛機/留用觀察/駁回
    suggestions: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """轉為可序列化 dict"""
        return {
            "candidate_id": self.candidate_id,
            "scores": {
                "semantic_resonance": self.semantic_resonance[0],
                "template_free": self.template_free[0],
                "memory_carryover": self.memory_carryover[0],
                "phase_offset": round(self.phase_offset[0], 2),
                "input_context_bias": round(self.input_context_bias[0], 2),
                "semantic_tag_verdict": self.semantic_tag[0],
            },
            "base_score": self.base_score,
            "phase_offset_weighted": round(self.phase_offset_weighted, 2),
            "total_adjusted_score": round(self.total_adjusted_score, 1),
            "verdict": self.verdict,
            "suggestions": self.suggestions,
            "details": {
                "semantic_resonance": self.semantic_resonance[1],
                "template_free": self.template_free[1],
                "memory_carryover": self.memory_carryover[1],
                "phase_offset": self.phase_offset[1],
                "input_context_bias": self.input_context_bias[1],
                "semantic_tag": self.semantic_tag[1],
            },
        }


class VotingGate:
    """非模板驗收投票閘門（v4 升級版）

    審計Agent入口：接收 1-3 套候選骨架，返回每套嘅投票結果。

    v4 新增維度:
      - 相位偏移多樣性（Phase Offset）
      - 輸入語境偏置（Input Context Bias）
      - 語義標籤契合度過濾（Semantic Tag Filter）

    總分閘門規則（v4 調整）:
      - 調整後總分 ≥ 12/15 → ✅ 合格掛機
      - 調整後總分 9-11    → 🔄 留用觀察，標記改良建議
      - 調整後總分 < 9     → ❌ 駁回，封存備用候選倉
      語義標籤 reject 自動降級一級
    """

    def __init__(
        self,
        memory_tree: Optional[Any] = None,
        kappa_0: float = 7.5,
        phase_offset_weight: float = 0.3,  # 相位偏移分數權重
    ):
        self.kappa_0 = kappa_0
        self.phase_offset_weight = phase_offset_weight
        self.semantic_scorer = SemanticResonanceScorer(kappa_0=kappa_0)
        self.template_scorer = TemplateFreeScorer()
        self.memory_scorer = MemoryCarryoverScorer(memory_tree=memory_tree)
        self.phase_scorer = PhaseOffsetScorer()
        self.context_scorer = InputContextScorer()
        self.tag_filter = SemanticTagFilter()
        # 儲存簇級相位偏移結果（由 evaluate_multiple 設置）
        self._cluster_phase_scores: Dict[str, Tuple[float, Dict]] = {}

    def _generate_suggestions(
        self,
        sem_score: int,
        sem_detail: Dict,
        tmpl_score: int,
        tmpl_detail: Dict,
        mem_score: int,
        mem_detail: Dict,
        phase_score: float = 3.0,
        phase_detail: Optional[Dict] = None,
        context_bias: float = 0.0,
        tag_verdict: str = "pass",
    ) -> List[str]:
        """根據各項分數生成改良建議（v4 擴充版）"""
        suggestions = []

        if sem_score < 3:
            r_val = sem_detail.get('adjusted_R', 0)
            suggestions.append(
                f"語義共振度偏低 (分數={sem_score}, R̄={r_val})。"
                "建議提高 kappa_0 增強耦合強度，或增加 steps_per_segment 讓場充分演化。"
            )
        elif sem_score == 3:
            suggestions.append(
                "語義共振度處於臨界。建議微調 gamma_tau 或 position_weight 以提升同步穩定性。"
            )

        if tmpl_score < 3:
            diversity = tmpl_detail.get('char_diversity', 0)
            suggestions.append(
                f"輸出模板化風險 (分數={tmpl_score}, 字符多樣性={diversity})。"
                "建議引入更多變化的測試樣本，或放寬引擎噪聲注入以增加輸出差異。"
            )
        elif tmpl_score == 3:
            suggestions.append(
                "輸出自然度中等。建議檢查是否有多餘的空格/分隔符模式。"
            )

        if mem_score < 3:
            suggestions.append(
                "記憶承接力不足。建議在訓練時加入更多上下文相關的樣本序列，"
                "或調整 tau_resonance 降低共振門檻以喚醒更多歷史記憶。"
            )
        elif mem_score == 3:
            suggestions.append(
                "記憶承接力一般。建議增加記憶樹中的相關根節點數量。"
            )

        # v4 新增建議
        if phase_detail and phase_score < 3.0:
            offset = phase_detail.get('avg_offset_pct', 0)
            suggestions.append(
                f"相位偏移多樣性不足 (分數={phase_score:.1f}, 平均偏移={offset}%)。"
                "建議增加噪聲注入幅度或引入更多變化的測試樣本以提升簇內多樣性。"
            )
        elif phase_detail and phase_score > 4.0:
            offset = phase_detail.get('avg_offset_pct', 0)
            suggestions.append(
                f"相位偏移多樣性理想 (分數={phase_score:.1f}, 偏移={offset}%)。"
                "可保持當前噪聲設置以維持良好多樣性。"
            )

        if context_bias < -0.5:
            suggestions.append(
                f"輸入語境偏置分數偏低 (bias={context_bias:.2f})。"
                "建議調整輸出長度或類別以更好匹配輸入句式特徵。"
            )

        if tag_verdict == "reject":
            suggestions.append(
                "⚠ 語義標籤類別衝突 — 輸出類別不匹配輸入語義標籤。"
                "請確保輸出類型與輸入指令/查詢類型一致。"
            )
        elif tag_verdict == "warn":
            suggestions.append(
                "語義標籤類別輕微不匹配，建議優化輸出類別選擇。"
            )

        return suggestions

    def evaluate(self, candidate: CandidateSkeleton) -> VoteResult:
        """對單個候選骨架進行完整投票評估（v4 升級版）

        Args:
            candidate: 候選骨架

        Returns:
            VoteResult: 完整投票結果（含 v4 新維度）
        """
        # Step 1: 語義共振度
        sem_score, sem_detail = self.semantic_scorer.score(candidate)

        # Step 2: 無模板痕跡
        tmpl_score, tmpl_detail = self.template_scorer.score(candidate)

        # Step 3: 記憶承接力
        mem_score, mem_detail = self.memory_scorer.score(candidate)

        # Step 4: 相位偏移多樣性（先取簇級快取，冇就中性分）
        if candidate.candidate_id in self._cluster_phase_scores:
            phase_score, phase_detail = self._cluster_phase_scores[candidate.candidate_id]
        else:
            phase_score, phase_detail = 3.0, {
                "note": "未計算簇級相位偏移（單候選或未調用 evaluate_multiple）",
                "avg_offset_pct": 0.0,
            }

        # Step 5: 輸入語境偏置（取第一個樣本做代表）
        context_bias = 0.0
        context_detail = {"note": "無樣本可分析"}
        if candidate.samples and candidate.samples[0].input_text:
            input_text = candidate.samples[0].input_text
            output_text = (candidate.samples[0].corrected_output
                           or candidate.samples[0].raw_output
                           or '')
            context_bias, context_detail = self.context_scorer.score(input_text, output_text)

        # Step 6: 語義標籤契合度過濾
        tag_verdict = "pass"
        tag_detail = {"note": "無樣本可分析"}
        if candidate.samples and candidate.samples[0].input_text:
            input_text = candidate.samples[0].input_text
            output_text = (candidate.samples[0].corrected_output
                           or candidate.samples[0].raw_output
                           or '')
            tag_verdict, tag_detail = self.tag_filter.validate(input_text, output_text)

        # Step 7: 基礎總分（三項原有維度）
        base_score = sem_score + tmpl_score + mem_score

        # Step 8: 相位偏移加權貢獻（相位分數 1-5，映射到 -2 ~ +2 調整）
        # 相位分數 3.0 = 中性，3.0 以上加分，3.0 以下減分
        phase_contribution = (phase_score - 3.0) * self.phase_offset_weight * 3.0
        # 例如: phase_score=4.5, weight=0.3 → contribution = 1.5*0.3*3 = +1.35
        #        phase_score=2.0, weight=0.3 → contribution = -1.0*0.3*3 = -0.9

        # Step 9: 語境偏置貢獻（bias -1 ~ +1，直接加權）
        context_contribution = context_bias * 0.5  # bias ±1 → ±0.5

        # Step 10: 語義標籤懲罰
        tag_penalty = 0.0
        if tag_verdict == "reject":
            tag_penalty = -2.0  # 類別衝突，大幅扣分
        elif tag_verdict == "warn":
            tag_penalty = -0.5  # 輕微不匹配，小幅扣分

        # Step 11: 調整後總分
        total_adjusted = base_score + phase_contribution + context_contribution + tag_penalty
        # 保持合理範圍
        total_adjusted = max(3.0, min(18.0, total_adjusted))

        # Step 12: 判決（使用調整後總分）
        if tag_verdict == "reject":
            # 語義標籤衝突 → 強制駁回（除非基礎分極高）
            if base_score >= 12:
                verdict = "🔄 留用觀察（類別衝突需修正）"
            else:
                verdict = "❌ 駁回（類別衝突）"
        elif total_adjusted >= 12:
            verdict = "✅ 合格掛機"
        elif total_adjusted >= 9:
            verdict = "🔄 留用觀察"
        else:
            verdict = "❌ 駁回"

        # Step 13: 改良建議
        suggestions = self._generate_suggestions(
            sem_score, sem_detail,
            tmpl_score, tmpl_detail,
            mem_score, mem_detail,
            phase_score, phase_detail,
            context_bias,
            tag_verdict,
        )

        return VoteResult(
            candidate_id=candidate.candidate_id,
            semantic_resonance=(sem_score, sem_detail),
            template_free=(tmpl_score, tmpl_detail),
            memory_carryover=(mem_score, mem_detail),
            phase_offset=(phase_score, phase_detail),
            input_context_bias=(context_bias, context_detail),
            semantic_tag=(tag_verdict, tag_detail),
            base_score=base_score,
            phase_offset_weighted=phase_contribution,
            total_adjusted_score=total_adjusted,
            verdict=verdict,
            suggestions=suggestions,
        )

    def evaluate_multiple(
        self,
        candidates: List[CandidateSkeleton],
    ) -> List[VoteResult]:
        """批量評估多個候選骨架（含簇級相位偏移計算）

        v4 升級：先計算整個簇嘅相位偏移分數，再逐個評估。

        Args:
            candidates: 候選骨架列表（同一相位簇）

        Returns:
            投票結果列表
        """
        # --- Step 0: 計算簇級相位偏移 ---
        self._cluster_phase_scores = {}

        if len(candidates) >= 2:
            # 從所有候選收集輸出文字
            cluster_outputs = []
            for c in candidates:
                outputs = [
                    (s.corrected_output or s.raw_output or '')
                    for s in c.samples
                    if (s.corrected_output or s.raw_output or '').strip()
                ]
                # 用每個候選嘅第一個有效輸出
                if outputs:
                    cluster_outputs.append(outputs[0])
                else:
                    cluster_outputs.append("")

            if len(cluster_outputs) >= 2:
                # 計算整個簇嘅偏移分數
                phase_score, phase_detail = self.phase_scorer.score_cluster(cluster_outputs)

                # 為每個候選分配相同嘅簇級分數
                for i, c in enumerate(candidates):
                    self._cluster_phase_scores[c.candidate_id] = (
                        phase_score,
                        {
                            **phase_detail,
                            "output_index": i,
                            "output_text": cluster_outputs[i][:50] + "..." if len(cluster_outputs[i]) > 50 else cluster_outputs[i],
                        }
                    )

        # --- 逐個評估 ---
        return [self.evaluate(c) for c in candidates]

    def report(self, results: List[VoteResult]) -> str:
        """生成可讀報告（v4 擴充版）"""
        lines = []
        lines.append("=" * 72)
        lines.append("  🗳️  非模板驗收投票閘門 v4 — 審計報告")
        lines.append("=" * 72)

        for r in results:
            lines.append("")
            lines.append(f"  ┌─ 候選: {r.candidate_id}")
            lines.append(f"  ├─ 語義共振度:      {r.semantic_resonance[0]}/5")
            lines.append(f"  ├─ 無模板痕跡:      {r.template_free[0]}/5")
            lines.append(f"  ├─ 記憶承接力:      {r.memory_carryover[0]}/5")
            lines.append(f"  ├─ 相位偏移分:      {r.phase_offset[0]:.2f}/5.0")
            lines.append(f"  ├─ 語境偏置 (bias):  {r.input_context_bias[0]:+.2f}")
            lines.append(f"  ├─ 語義標籤驗證:    {r.semantic_tag[0]}")
            lines.append(f"  ├─ 基礎總分:        {r.base_score}/15")
            lines.append(f"  ├─ 調整後總分:      {r.total_adjusted_score:.1f}/18.0")
            lines.append(f"  └─ 判決:            {r.verdict}")

            if r.suggestions:
                lines.append("")
                lines.append(f"     💡 改良建議:")
                for s in r.suggestions:
                    lines.append(f"       • {s}")

        lines.append("")
        lines.append("=" * 72)
        lines.append("  🏁 投票完成")
        lines.append("=" * 72)

        return '\n'.join(lines)


# ============================================================
# §5  CLI 入口 & 測試用例（v4 擴充版）
# ============================================================

def _load_top_candidates(candidates_dir: str, top_n: int = 3) -> List[CandidateSkeleton]:
    """從 candidates 目錄載入前 N 個候選（按 rank 排序）"""
    import glob
    import os

    candidate_files = glob.glob(os.path.join(candidates_dir, "candidate_*.json"))
    # 排除 fail 子目錄
    candidate_files = [f for f in candidate_files if '\\fail\\' not in f and '/fail/' not in f]

    candidates = []
    for fpath in candidate_files:
        try:
            c = CandidateSkeleton.from_json(fpath)
            candidates.append(c)
        except Exception as e:
            print(f"  ⚠ 載入失敗: {fpath} — {e}")

    # 按 rank 排序，rank=1 優先
    candidates.sort(key=lambda c: (c.rank, -c.weighted_score))
    return candidates[:top_n]


def run_tests() -> bool:
    """執行投票閘門測試（v4 擴充版）"""
    print("=" * 72)
    print("  🗳️  非模板驗收投票閘門 v4 — 測試套件")
    print("=" * 72)

    passed = 0
    failed = 0
    total = 0

    # ================================================================
    # Test 1: SemanticResonanceScorer — 高 R 值候選
    # ================================================================
    total += 1
    print("\n  Test 1: SemanticResonanceScorer — 高同步候選")
    scorer = SemanticResonanceScorer()

    high_sync_candidate = CandidateSkeleton(
        candidate_id="test_high_R",
        rank=1,
        params={"kappa_0": 7.5, "gamma_tau": 0.3},
        avg_recovery=45.0,
        avg_r_t=0.97,
        weighted_score=42.0,
        samples=[
            SampleResult("s1", "海豚服從我指令", "", "", 0.99, 45.0, 1.0, 39.0),
            SampleResult("s2", "海豚即刻聽我吩咐", "", "", 0.98, 42.0, 1.0, 38.0),
            SampleResult("s3", "Hello 海豚 聽我指令", "", "", 0.97, 50.0, 1.0, 40.0),
        ],
    )

    score, detail = scorer.score(high_sync_candidate)
    expected_min = 4  # R̄ ≈ 0.98 → 應該 ≥ 4
    if score >= expected_min:
        passed += 1
        print(f"    ✓ PASS: score={score}/5 (expected ≥ {expected_min})")
        print(f"      weighted_R={detail['weighted_R']}")
    else:
        failed += 1
        print(f"    ✗ FAIL: score={score}/5 (expected ≥ {expected_min})")

    # ================================================================
    # Test 2: SemanticResonanceScorer — 低 R 值候選
    # ================================================================
    total += 1
    print("\n  Test 2: SemanticResonanceScorer — 低同步候選")

    low_sync_candidate = CandidateSkeleton(
        candidate_id="test_low_R",
        rank=3,
        params={"kappa_0": 7.0, "gamma_tau": 0.3},
        avg_recovery=5.0,
        avg_r_t=0.45,
        weighted_score=15.0,
        samples=[
            SampleResult("s1", "海豚服從我指令", "", "", 0.45, 5.0, 1.0, 10.0),
            SampleResult("s2", "海豚即刻聽我吩咐", "", "", 0.50, 5.0, 1.0, 10.0),
        ],
    )

    score, detail = scorer.score(low_sync_candidate)
    expected_max = 2  # R̄ ≈ 0.475 → 應該 ≤ 2
    if score <= expected_max:
        passed += 1
        print(f"    ✓ PASS: score={score}/5 (expected ≤ {expected_max})")
        print(f"      weighted_R={detail['weighted_R']}")
    else:
        failed += 1
        print(f"    ✗ FAIL: score={score}/5 (expected ≤ {expected_max})")

    # ================================================================
    # Test 3: TemplateFreeScorer — 自然輸出
    # ================================================================
    total += 1
    print("\n  Test 3: TemplateFreeScorer — 自然多樣輸出")

    natural_candidate = CandidateSkeleton(
        candidate_id="test_natural",
        rank=1,
        params={"kappa_0": 7.5},
        avg_recovery=50.0,
        avg_r_t=0.95,
        weighted_score=40.0,
        samples=[
            SampleResult("s1", "海豚服從我指令", "",
                         "海豚服從我指令，立刻執行任務。", 0.99, 50.0, 1.0, 40.0),
            SampleResult("s2", "海豚即刻聽我吩咐", "",
                         "海豚即刻聽從我的吩咐，開始運作。", 0.98, 50.0, 1.0, 40.0),
        ],
    )

    scorer_t = TemplateFreeScorer()
    score, detail = scorer_t.score(natural_candidate)
    if score >= 3:
        passed += 1
        print(f"    ✓ PASS: score={score}/5 (natural output)")
        print(f"      char_diversity={detail['char_diversity']}")
    else:
        failed += 1
        print(f"    ✗ FAIL: score={score}/5 (expected ≥ 3 for natural)")

    # ================================================================
    # Test 4: TemplateFreeScorer — 模板化輸出
    # ================================================================
    total += 1
    print("\n  Test 4: TemplateFreeScorer — 模板化輸出")

    templated_candidate = CandidateSkeleton(
        candidate_id="test_templated",
        rank=3,
        params={"kappa_0": 7.0},
        avg_recovery=10.0,
        avg_r_t=0.50,
        weighted_score=10.0,
        samples=[
            SampleResult("s1", "海豚服從我指令", "",
                         "AABB AABB AABB AABB AABB", 0.50, 10.0, 1.0, 10.0),
            SampleResult("s2", "海豚即刻聽我吩咐", "",
                         "AABB AABB AABB AABB", 0.50, 10.0, 1.0, 10.0),
        ],
    )

    score, detail = scorer_t.score(templated_candidate)
    if score <= 3:
        passed += 1
        print(f"    ✓ PASS: score={score}/5 (templated)")
        print(f"      char_diversity={detail['char_diversity']}")
    else:
        failed += 1
        print(f"    ✗ FAIL: score={score}/5 (expected ≤ 3 for templated)")

    # ================================================================
    # Test 5: PhaseOffsetScorer — 理想偏移範圍 (8%-15%)
    # ================================================================
    total += 1
    print("\n  Test 5: PhaseOffsetScorer — 理想偏移範圍 (8%-15%)")

    phase_scorer = PhaseOffsetScorer()
    # 刻意設計有 8%-12% 差異嘅輸出（靠近似結構 + 少量變異）
    ideal_outputs = [
        "海豚服從我指令，立即執行任務。",
        "海豚服從我指令，立即執行。",
        "海豚服從我指令即執行。",
    ]
    p_score, p_detail = phase_scorer.score_cluster(ideal_outputs)
    if p_score >= 3.5:
        passed += 1
        print(f"    ✓ PASS: phase_offset_score={p_score:.2f}/5.0 (ideal diversity)")
        print(f"      avg_offset={p_detail['avg_offset_pct']}%")
        print(f"      pairwise={p_detail['pairwise_offsets_pct']}")
    else:
        failed += 1
        print(f"    ✗ FAIL: phase_offset_score={p_score:.2f}/5.0 (expected ≥ 3.5)")
        print(f"      avg_offset={p_detail['avg_offset_pct']}%")

    # ================================================================
    # Test 6: PhaseOffsetScorer — 極低偏移 (<5%)
    # ================================================================
    total += 1
    print("\n  Test 6: PhaseOffsetScorer — 極低偏移 (<5%)")

    # 近乎相同嘅輸出
    low_offset_outputs = [
        "海豚服從我指令。",
        "海豚服從我指令。",
        "海豚服從我指令。",
    ]
    p_score, p_detail = phase_scorer.score_cluster(low_offset_outputs)
    if p_score <= 2.5:
        passed += 1
        print(f"    ✓ PASS: phase_offset_score={p_score:.2f}/5.0 (low diversity)")
        print(f"      avg_offset={p_detail['avg_offset_pct']}%")
    else:
        failed += 1
        print(f"    ✗ FAIL: phase_offset_score={p_score:.2f}/5.0 (expected ≤ 2.5)")

    # ================================================================
    # Test 7: PhaseOffsetScorer — 過度偏移 (>20%)
    # ================================================================
    total += 1
    print("\n  Test 7: PhaseOffsetScorer — 過度偏移 (>20%)")

    # 完全唔同嘅輸出
    high_offset_outputs = [
        "海豚服從我指令。",
        "天氣真好，去公園散步。",
        "三點鐘開會，記得帶文件。",
    ]
    p_score, p_detail = phase_scorer.score_cluster(high_offset_outputs)
    if 2.0 <= p_score <= 4.0:
        passed += 1
        print(f"    ✓ PASS: phase_offset_score={p_score:.2f}/5.0 (high offset → medium)")
        print(f"      avg_offset={p_detail['avg_offset_pct']}%")
    else:
        failed += 1
        print(f"    ✗ FAIL: phase_offset_score={p_score:.2f}/5.0 (expected 2.0-4.0)")

    # ================================================================
    # Test 8: PhaseOffsetScorer — 單輸出（無法計算）
    # ================================================================
    total += 1
    print("\n  Test 8: PhaseOffsetScorer — 單輸出（中性分）")

    p_score, p_detail = phase_scorer.score_cluster(["海豚服從我指令。"])
    if p_score == 3.0:
        passed += 1
        print(f"    ✓ PASS: phase_offset_score={p_score}/5.0 (single output → neutral)")
    else:
        failed += 1
        print(f"    ✗ FAIL: phase_offset_score={p_score}/5.0 (expected 3.0)")

    # ================================================================
    # Test 9: InputContextScorer — 短輸入 + 簡短應答
    # ================================================================
    total += 1
    print("\n  Test 9: InputContextScorer — 短輸入 + 簡短應答")

    ctx_scorer = InputContextScorer()
    bias, ctx_detail = ctx_scorer.score("執行", "明白")
    if bias > 0:
        passed += 1
        print(f"    ✓ PASS: bias={bias:+.2f} (short input + short reply)")
    else:
        failed += 1
        print(f"    ✗ FAIL: bias={bias:+.2f} (expected > 0)")

    # ================================================================
    # Test 10: InputContextScorer — 問句輸入 + query 回應
    # ================================================================
    total += 1
    print("\n  Test 10: InputContextScorer — 問句輸入 + query 回應")

    bias, ctx_detail = ctx_scorer.score("你明白嗎？", "想問咩？")
    if bias > 0.3:
        passed += 1
        print(f"    ✓ PASS: bias={bias:+.2f} (question + query reply)")
        print(f"      output_category={ctx_detail['output']['category']}, output_len={ctx_detail['output']['length']}")
    else:
        failed += 1
        print(f"    ✗ FAIL: bias={bias:+.2f} (expected > 0.3)")
        print(f"      output_category={ctx_detail['output']['category']}, output_len={ctx_detail['output']['length']}")

    # ================================================================
    # Test 11: InputContextScorer — 指令輸入 + casual 回應（差）
    # ================================================================
    total += 1
    print("\n  Test 11: InputContextScorer — 指令輸入 + casual 回應（差匹配）")

    bias, ctx_detail = ctx_scorer.score("吩咐佢執行任務", "哈囉，今日天氣好好")
    if bias < -0.2:
        passed += 1
        print(f"    ✓ PASS: bias={bias:+.2f} (command + casual → poor)")
    else:
        failed += 1
        print(f"    ✗ FAIL: bias={bias:+.2f} (expected < -0.2)")

    # ================================================================
    # Test 12: SemanticTagFilter — 通過場景（command→ack）
    # ================================================================
    total += 1
    print("\n  Test 12: SemanticTagFilter — 通過（command 輸入 + ack 輸出）")

    tag_filter = SemanticTagFilter()
    verdict, tag_detail = tag_filter.validate("執行任務", "明白，即刻執行")
    if verdict == "pass":
        passed += 1
        print(f"    ✓ PASS: verdict={verdict}")
    else:
        failed += 1
        print(f"    ✗ FAIL: verdict={verdict} (expected 'pass')")

    # ================================================================
    # Test 13: SemanticTagFilter — 駁回場景（command→casual）
    # ================================================================
    total += 1
    print("\n  Test 13: SemanticTagFilter — 駁回（command 輸入 + casual 輸出）")

    verdict, tag_detail = tag_filter.validate("搞掂呢件事", "哈囉，你好呀")
    if verdict == "reject":
        passed += 1
        print(f"    ✓ PASS: verdict={verdict}")
    else:
        failed += 1
        print(f"    ✗ FAIL: verdict={verdict} (expected 'reject')")

    # ================================================================
    # Test 14: SemanticTagFilter — 警告場景（query→casual）
    # ================================================================
    total += 1
    print("\n  Test 14: SemanticTagFilter — 警告（query 輸入 + casual 輸出）")

    verdict, tag_detail = tag_filter.validate("你食咗飯未呀？", "今日天氣唔錯")
    if verdict == "warn":
        passed += 1
        print(f"    ✓ PASS: verdict={verdict}")
    else:
        failed += 1
        print(f"    ✗ FAIL: verdict={verdict} (expected 'warn')")

    # ================================================================
    # Test 15: VotingGate v4 — 完整投票（含相位偏移 + 語境偏置 + 語義標籤）
    # ================================================================
    total += 1
    print("\n  Test 15: VotingGate v4 — 完整投票流程（多候選簇）")

    gate = VotingGate()
    good_candidate_1 = CandidateSkeleton(
        candidate_id="test_v4_good_1",
        rank=1,
        params={"kappa_0": 7.5, "gamma_tau": 0.3},
        avg_recovery=50.0,
        avg_r_t=0.97,
        weighted_score=42.0,
        samples=[
            SampleResult("s1", "海豚服從我指令", "",
                         "海豚服從我指令，開始執行。", 0.99, 50.0, 1.0, 40.0),
            SampleResult("s2", "海豚即刻聽我吩咐", "",
                         "海豚即刻聽從吩咐，立刻行動。", 0.98, 50.0, 1.0, 40.0),
            SampleResult("s3", "Hello 海豚 聽我指令", "",
                         "Hello 海豚，聽從我的指令。", 0.97, 50.0, 1.0, 40.0),
        ],
    )
    good_candidate_2 = CandidateSkeleton(
        candidate_id="test_v4_good_2",
        rank=2,
        params={"kappa_0": 7.5, "gamma_tau": 0.3},
        avg_recovery=48.0,
        avg_r_t=0.95,
        weighted_score=40.0,
        samples=[
            SampleResult("s1", "海豚服從我指令", "",
                         "海豚按我指示行動。", 0.96, 48.0, 1.0, 38.0),
            SampleResult("s2", "海豚即刻聽我吩咐", "",
                         "海豚聽從吩咐即刻運轉。", 0.95, 48.0, 1.0, 38.0),
        ],
    )

    results = gate.evaluate_multiple([good_candidate_1, good_candidate_2])
    print(f"    candidate_1: base={results[0].base_score}/15, adjusted={results[0].total_adjusted_score:.1f}, verdict={results[0].verdict}")
    print(f"    candidate_2: base={results[1].base_score}/15, adjusted={results[1].total_adjusted_score:.1f}, verdict={results[1].verdict}")
    print(f"    phase_offset score: {results[0].phase_offset[0]:.2f}/5.0")

    if results[0].total_adjusted_score >= 9:
        passed += 1
        print(f"    ✓ PASS: adjusted_score ≥ 9 (good candidate)")
    else:
        failed += 1
        print(f"    ✗ FAIL: adjusted_score < 9")

    # ================================================================
    # Test 16: VotingGate v4 — 類別衝突駁回
    # ================================================================
    total += 1
    print("\n  Test 16: VotingGate v4 — 類別衝突駁回")

    conflict_candidate = CandidateSkeleton(
        candidate_id="test_v4_conflict",
        rank=3,
        params={"kappa_0": 6.0, "gamma_tau": 0.2},
        avg_recovery=5.0,
        avg_r_t=0.40,
        weighted_score=10.0,
        samples=[
            SampleResult("s1", "搞掂呢件事", "",
                         "哈囉，今日天氣不錯。", 0.40, 5.0, 1.0, 10.0),
        ],
    )
    result = gate.evaluate(conflict_candidate)
    print(f"    candidate: base={result.base_score}/15, adjusted={result.total_adjusted_score:.1f}")
    print(f"    semantic_tag: {result.semantic_tag[0]}")
    print(f"    verdict: {result.verdict}")

    if result.semantic_tag[0] == "reject":
        passed += 1
        print(f"    ✓ PASS: 類別衝突正確檢測")
    else:
        failed += 1
        print(f"    ✗ FAIL: 應檢測到類別衝突")

    # ================================================================
    # Test 17: InputContextScorer — 長輸入 + 長應答
    # ================================================================
    total += 1
    print("\n  Test 17: InputContextScorer — 長輸入 + 適中應答")

    bias, ctx_detail = ctx_scorer.score("請你幫我執行呢個任務，唔該晒", "明白，即刻執行任務。")
    if bias > 0:
        passed += 1
        print(f"    ✓ PASS: bias={bias:+.2f} (long input + medium reply)")
    else:
        failed += 1
        print(f"    ✗ FAIL: bias={bias:+.2f} (expected > 0)")

    # ================================================================
    # Test 18: 多樣性驗證 — 同簇霸榜檢測
    # ================================================================
    total += 1
    print("\n  Test 18: 多樣性驗證 — 同簇霸榜檢測")

    # 模擬 3 個近乎一樣嘅輸出（霸榜場景）
    cluster_same = [
        "海豚服從我指令。",
        "海豚服從我指令。",
        "海豚服從我指令。",
    ]
    p_score, p_detail = phase_scorer.score_cluster(cluster_same)
    if p_score <= 2.0:
        passed += 1
        print(f"    ✓ PASS: phase_offset={p_score:.2f}/5.0 (同簇霸榜 — 正確低分)")
        print(f"      offset={p_detail['avg_offset_pct']}% (< 5%, 多樣性不足)")
    else:
        failed += 1
        print(f"    ✗ FAIL: phase_offset={p_score:.2f}/5.0 (應低分, 同簇霸榜)")

    # ================================================================
    # Test 19: SemanticTagFilter — query 輸入 + status 輸出（駁回）
    # ================================================================
    total += 1
    print("\n  Test 19: SemanticTagFilter — query 輸入 + status 輸出（駁回）")

    verdict, tag_detail = tag_filter.validate("你明唔明白呀？", "當前完成度 75%")
    if verdict == "reject":
        passed += 1
        print(f"    ✓ PASS: verdict={verdict}")
    else:
        failed += 1
        print(f"    ✗ FAIL: verdict={verdict} (expected 'reject')")

    # ================================================================
    # Test 20: VotingGate — 載入真實候選測試
    # ================================================================
    total += 1
    print("\n  Test 20: VotingGate v4 — 載入真實候選")
    import os
    candidates_dir = os.path.join(os.path.dirname(__file__), "candidates")
    if os.path.isdir(candidates_dir):
        real_candidates = _load_top_candidates(candidates_dir, top_n=3)
        if real_candidates:
            print(f"    載入 {len(real_candidates)} 個真實候選:")
            for rc in real_candidates:
                print(f"      {rc.candidate_id}: rank={rc.rank}, avg_R={rc.avg_r_t}, score={rc.weighted_score}")

            gate_v4 = VotingGate()
            results = gate_v4.evaluate_multiple(real_candidates)
            print("\n" + gate_v4.report(results))
            passed += 1
            print(f"    ✓ PASS: 真實候選投票完成")
        else:
            passed += 1
            print(f"    ✓ SKIP: 無真實候選可載入")
    else:
        passed += 1
        print(f"    ✓ SKIP: candidates 目錄不存在 ({candidates_dir})")

    # ================================================================
    # Test 21: CandidateSkeleton.from_json — 檔案載入
    # ================================================================
    total += 1
    print("\n  Test 21: CandidateSkeleton.from_json — 檔案載入")
    import os
    candidates_dir = os.path.join(os.path.dirname(__file__), "candidates")
    if os.path.isdir(candidates_dir):
        files = [f for f in os.listdir(candidates_dir)
                 if f.endswith('.json') and os.path.isfile(os.path.join(candidates_dir, f))]
        if files:
            test_file = os.path.join(candidates_dir, files[0])
            try:
                c = CandidateSkeleton.from_json(test_file)
                assert c.candidate_id, "candidate_id should not be empty"
                assert len(c.samples) > 0, "should have samples"
                passed += 1
                print(f"    ✓ PASS: loaded {test_file}")
                print(f"      candidate={c.candidate_id}, samples={len(c.samples)}")
            except Exception as e:
                failed += 1
                print(f"    ✗ FAIL: {e}")
        else:
            passed += 1
            print(f"    ✓ SKIP: 無 JSON 檔案")
    else:
        passed += 1
        print(f"    ✓ SKIP: candidates 目錄不存在")

    # ================================================================
    # 結果
    # ================================================================
    print("\n" + "=" * 72)
    print(f"  測試結果: {passed} PASS / {failed} FAIL / {total} 總計")
    print("=" * 72)

    return failed == 0


def main():
    """CLI 入口點"""
    import sys
    import os

    if len(sys.argv) > 1 and sys.argv[1] == "test":
        success = run_tests()
        sys.exit(0 if success else 1)

    elif len(sys.argv) > 1 and sys.argv[1] == "vote":
        # 對指定候選投票: python voting_gate.py vote candidate_015.json candidate_014.json ...
        candidates = []
        for fpath in sys.argv[2:]:
            c = CandidateSkeleton.from_json(fpath)
            candidates.append(c)
        gate = VotingGate()
        results = gate.evaluate_multiple(candidates)
        print(gate.report(results))

    elif len(sys.argv) > 1 and sys.argv[1] == "batch":
        # 批量投票: python voting_gate.py batch <candidates_dir>
        candidates_dir = sys.argv[2] if len(sys.argv) > 2 else os.path.join(
            os.path.dirname(__file__), "candidates"
        )
        candidates = _load_top_candidates(candidates_dir, top_n=3)
        if candidates:
            gate = VotingGate()
            results = gate.evaluate_multiple(candidates)
            print(gate.report(results))
        else:
            print("  ⚠ 未找到任何候選")

    else:
        # 默認：載入真實候選 + 投票
        candidates_dir = os.path.join(os.path.dirname(__file__), "candidates")
        candidates = _load_top_candidates(candidates_dir, top_n=3)
        if candidates:
            gate = VotingGate()
            results = gate.evaluate_multiple(candidates)
            print(gate.report(results))
        else:
            # Fallback: 執行測試
            run_tests()


if __name__ == "__main__":
    main()
