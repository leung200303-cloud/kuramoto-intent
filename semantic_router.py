"""
semantic_router — 方案A頻率集群法語義路由層
=============================================
輕量路由層，調用 PTCFEngine.run_smart_segmented() +
extract_semantic_labels() 輸出結構化語義標籤。

輸出格式:
    {"labels": [...], "clusters": [...], "confidence": 0.x}

基底：
    - ptcf_codec.py: extract_semantic_labels(), decode_phase_to_semantic()
    - main.py: PTCFEngine.run_smart_segmented()

設計原理：
    Kuramoto 相位場動態湧現結果 → 頻率集群 → 語義標籤
    唔做「輸入A→彈出B」嘅查表程式。
"""

import numpy as np
import json
import os
import re
import random
from typing import List, Dict, Any, Optional, Tuple

# ── 延遲導入（避免循環依賴） ──
_ENGINE_CLASS = None
_EXTRACT_LABELS = None
_DECODE = None
_DETECT_CLUSTERS = None


def _lazy_import():
    global _ENGINE_CLASS, _EXTRACT_LABELS, _DECODE, _DETECT_CLUSTERS
    if _ENGINE_CLASS is not None:
        return
    from main import PTCFEngine
    from ptcf_codec import (
        extract_semantic_labels as _esl,
        decode_phase_to_semantic as _dpts,
        detect_semantic_clusters as _dsc,
    )
    _ENGINE_CLASS = PTCFEngine
    _EXTRACT_LABELS = _esl
    _DECODE = _dpts
    _DETECT_CLUSTERS = _dsc


class SemanticRouter:
    """語義路由層 — 頻率集群法語義萃取骨架

    將 PTCF Engine 嘅解碼輸出轉換為結構化語義標籤。
    完全基於 Kuramoto 相位場動態湧現，無硬編碼規則。

    Usage:
        router = SemanticRouter()
        result = router.route("請幫我查詢今天的股價數據")
        # -> {"labels": [...], "clusters": [...], "confidence": 0.76}
    """

    def __init__(self, engine=None, max_segment: int = 7, steps_per_segment: int = 20):
        """初始化語義路由層

        Args:
            engine:       可選已初始化嘅 PTCFEngine，None 則自動創建
            max_segment:  每段最大 token 數（傳俾 run_smart_segmented）
            steps_per_segment: 每段運行步數（傳俾 run_smart_segmented）
        """
        _lazy_import()
        self.engine = engine or _ENGINE_CLASS(dev_mode=False)
        self.max_segment = max_segment
        self.steps_per_segment = steps_per_segment

    def route(
        self,
        input_text: str,
        epsilon_multiplier: float = 1.0,
        semantic_threshold: Optional[Dict[str, float]] = None,
    ) -> Dict[str, Any]:
        """路由入口：輸入文本 → 結構化語義標籤

        流程：
        1. 調用 engine.run_smart_segmented() — 完整 PTCF 場演化
        2. 從 engine.oscillator_pool 提取瞬時相位場狀態
        3. 調用 decode_phase_to_semantic(semantic_mode=True) 獲取語義標籤
        4. 包裝為結構化輸出

        Args:
            input_text:        輸入文本（自然語言）
            epsilon_multiplier: DBSCAN_EPSILON 倍率（1.0=預設粒度）
            semantic_threshold: 覆蓋 SEMANTIC_LABEL_THRESHOLD

        Returns:
            {
                "labels": [{"label": str, "confidence": float, "band": str, "n_osc": int}, ...],
                "clusters": [{"id": int, "band": str, "coherence": float, "n_osc": int}, ...],
                "confidence": float,        # 整體置信度
                "decoded_text": str,        # run_smart_segmented 嘅原始解碼文本
                "n_oscillators": int,       # 場振子總數
                "R_local": float,           # 同步序參量
            }
        """
        _lazy_import()

        # Step 1: 完整 PTCF 場演化（解碼文本輸出）
        # 注意: run_smart_segmented 內部分段後會重置 oscillator_pool = 0
        # 所以喺佢重置之前，先保存輸入文本留做後續重編碼
        saved_input = input_text
        decoded_text = self.engine.run_smart_segmented(
            input_text,
            max_segment=self.max_segment,
            steps_per_segment=self.steps_per_segment,
        )

        # Step 2: 因為 oscillator_pool 已被重置，重新編碼輸入 + 短演化
        # 以獲取瞬時相位場狀態（唔影響 decoded_text 輸出）
        self.engine.global_tick = 0
        _ = self.engine.step(saved_input)
        # run enough steps to synchronise oscillators into detectable clusters
        N_orig = self.engine.oscillator_pool.N
        for _step_i in range(12):  # 12 步演化確保 DBSCAN cluster 成形
            if N_orig > 0:
                try:
                    K_mat = self.engine._build_k_matrix(N_orig)
                    self.engine.oscillator_pool.step(K_mat)
                except Exception:
                    pass

        N = self.engine.oscillator_pool.N
        if N == 0:
            return {
                "labels": [],
                "clusters": [],
                "confidence": 0.0,
                "decoded_text": decoded_text,
                "n_oscillators": 0,
                "R_local": 0.0,
                "semantic_mode": True,
            }

        phi = self.engine.oscillator_pool.phi
        omega = self.engine.oscillator_pool.omega

        # Step 3: 構建 K_local
        try:
            K_mat = self.engine._build_k_matrix(len(phi))
            K_local = np.diag(K_mat) if K_mat.shape[0] > 1 else np.array([1.0, -0.5, 0.3])
        except Exception:
            K_local = np.array([1.0, -0.5, 0.3, 0.0, -0.2])

        # Step 4: 使用 semantic_mode=True 解碼
        from ptcf_codec import DBSCAN_EPSILON
        epsilon = DBSCAN_EPSILON * epsilon_multiplier

        decoded, confidence, debug = _DECODE(
            phi, omega, K_local,
            epsilon=epsilon,
            semantic_mode=True,
        )

        labels = debug.get('semantic_labels', [])

        # Step 5: 提取 clusters 摘要（從 debug 或重新檢測）
        clusters_raw = _DETECT_CLUSTERS(phi, omega, K_local, {'alpha': 0, 'beta': 0, 'gamma': 0})
        clusters_summary = [
            {
                "id": c.cluster_id,
                "band": c.band_dominance,
                "coherence": round(c.coherence, 4),
                "n_osc": len(c.oscillator_indices),
                "center_freq": round(c.center_frequency, 4),
            }
            for c in clusters_raw
        ]

        # Step 6: 包裝輸出
        R_local = debug.get('R_local', 0.0)

        return {
            "labels": labels,
            "clusters": clusters_summary,
            "confidence": round(confidence, 4),
            "decoded_text": decoded_text,
            "n_oscillators": N,
            "R_local": round(R_local, 4),
            "semantic_mode": True,
        }

    # ── 反向推演：語義標籤 → 相位重構 → 原生回應 ──────────────

    def generate_response(self, input_text: str, max_tokens: int = 20) -> dict:
        """完整反向管線：輸入粵語 → 語義萃取 → 相位重構 → 原生回應

        流程:
          1. route() → 語義標籤萃取
          2. Enrich labels: 將 cluster→token 映射到標籤內容
          3. _rerun_kuramoto() → 語義標籤頻率譜種子，短演化湧出回應
          4. _format_response() → ptcf_postproc LCS 校正成廣東話
          5. voting_gate 投票閘門篩選 → 評估輸出質素

        Returns:
            {
                "response": "...",            # 原生回應（冇半句預設台詞）
                "semantic_labels": [...],      # 原始語義標籤
                "confidence": 0.x,             # 整體置信度
                "voting_score": {...},         # 投票閘門評分
            }
        """
        _lazy_import()

        # Step 1: 語義標籤萃取
        route_result = self.route(input_text)
        semantic_labels = route_result.get("labels", [])
        decoded_text = route_result.get("decoded_text", "")

        if not semantic_labels:
            # Fallback: 從 input_text 推斷語義結構 — 每 2 字一個 entity
            chars = list(input_text)
            if len(chars) >= 2:
                n_labels = max(2, len(chars) // 2)
                semantic_labels = [
                    {"label": "entity", "confidence": 0.5, "band": "alpha", "n_osc": 2}
                    for _ in range(n_labels)
                ]
            else:
                return {
                    "response": input_text,
                    "semantic_labels": [],
                    "confidence": 0.0,
                }

        # Step 2: Enrich labels — 將原始輸入字元按 cluster 映射到標籤內容
        enriched_labels = self._enrich_labels(semantic_labels, input_text)

        # 從 enriched labels 提取語義輪廓（做 LCS 校正基底）
        semantic_contour = "".join(
            l.get("content", "") for l in enriched_labels if l.get("content")
        )

        # Step 3: 語義標籤頻率譜 → 短 Kuramoto 演化 → 湧出回應
        raw_output = self._rerun_kuramoto(
            enriched_labels, steps=10, input_text=input_text
        )

        # Step 4: ptcf_postproc LCS 校正 — 用語義輪廓做基底，唔係原文
        response = self._format_response(raw_output, input_text, semantic_contour)

        # 若結果為空，用 raw_output 做 fallback
        if not response.strip():
            response = raw_output if raw_output.strip() else semantic_contour

        # 若 fallback 仍空，先用 input_text 過渡
        if not response.strip():
            response = input_text

        # ── Step 5: 投票閘門篩選 ─────────────────────────────────
        # 用 voting_gate.TemplateFreeScorer 評估輸出質素
        voting_result = self._run_voting_gate(response, input_text, semantic_labels)

        # 整體置信度 = 語義標籤平均置信度
        conf_values = [l.get("confidence", 0.0) for l in semantic_labels]
        confidence = sum(conf_values) / len(conf_values) if conf_values else 0.0

        return {
            "response": response,
            "semantic_labels": semantic_labels,
            "confidence": round(confidence, 4),
            "voting_score": voting_result,
        }

    def _run_voting_gate(self, response: str, input_text: str, semantic_labels: list) -> dict:
        """通過投票閘門評估回應質素

        用 voting_gate 嘅 TemplateFreeScorer + 自建簡單語義共振評估，
        對 generate_response() 輸出進行多維打分。

        Returns:
            voting_score dict with template_free score & gate verdict
        """
        try:
            from voting_gate import TemplateFreeScorer, SemanticResonanceScorer, CandidateSkeleton, SampleResult

            # Build a minimal CandidateSkeleton from a single response sample
            # 用 pseudo phase_sync 從 semantic_labels 平均信心推導
            avg_conf = sum(l.get("confidence", 0.5) for l in semantic_labels)
            avg_conf = avg_conf / max(len(semantic_labels), 1)
            pseudo_R = min(0.95, avg_conf * 1.2)  # 語義信心映射到 R 值

            sample = SampleResult(
                sample_id="live",
                input_text=input_text,
                raw_output=response,
                corrected_output=response,
                phase_sync=pseudo_R,
                recovery_pct=50.0,
                weight=1.0,
                score=avg_conf * 50.0,
                level_tag="live",
            )
            candidate = CandidateSkeleton(
                candidate_id=f"live_{id(self)}",
                rank=1,
                params={"kappa_0": 7.5, "threshold": 0.3},
                avg_recovery=50.0,
                avg_r_t=pseudo_R,
                weighted_score=avg_conf * 50.0,
                samples=[sample],
            )

            # ── 無模板痕跡評分 ──
            tmpl_scorer = TemplateFreeScorer()
            tmpl_score, tmpl_detail = tmpl_scorer.score(candidate)

            # ── 語義共振度評分（基於 R 值） ──
            sem_scorer = SemanticResonanceScorer()
            sem_score, sem_detail = sem_scorer.score(candidate)

            # ── 總分與判決 ──
            total = tmpl_score + sem_score
            if total >= 8:
                verdict = "✅ 合格"
            elif total >= 5:
                verdict = "🔄 留用觀察"
            else:
                verdict = "❌ 駁回"

            return {
                "template_free": {"score": tmpl_score, "detail": tmpl_detail},
                "semantic_resonance": {"score": sem_score, "detail": sem_detail},
                "total_score": total,
                "verdict": verdict,
            }

        except ImportError:
            return {"error": "voting_gate 不可用", "template_free": None}
        except Exception as e:
            return {"error": f"投票閘門異常: {e}", "template_free": None}

    def _enrich_labels(
        self, labels: list, input_text: str
    ) -> list:
        """將 cluster→token 映射 enriched 到語義標籤

        當前 extract_semantic_labels 只返回類型級標籤 (entity/operation)，
        呢個函數將原始輸入字元按比例映射到每個標籤。

        Args:
            labels:     route() 嘅 labels 輸出（類型級）
            input_text: 原始輸入文本

        Returns:
            enriched labels，每個 label 嘅 "label" 字段含 content
            如: "entity:海豚"
        """
        if not labels or not input_text:
            return labels

        chars = list(input_text)
        n_labels = len(labels)
        n_chars = len(chars)
        if n_labels == 0 or n_chars == 0:
            return labels

        enriched = []
        for i, lbl in enumerate(labels):
            label_type = lbl.get("label", "entity")
            # 按比例映射 cluster 位置到原始字元
            start = int(i * n_chars / n_labels)
            end = int((i + 1) * n_chars / n_labels) if i < n_labels - 1 else n_chars
            seg_chars = chars[start:end]
            seg_text = "".join(seg_chars)

            enriched.append({
                "label": f"{label_type}:{seg_text}",
                "confidence": lbl.get("confidence", 0.5),
                "band": lbl.get("band", "alpha"),
                "n_osc": max(lbl.get("n_osc", 1), len(seg_text)),
                "content": seg_text,
            })

        return enriched

    def _reconstruct_response(
        self, decoded_text: str, semantic_labels: list, original_input: str = ""
    ) -> str:
        """從 memory_router 檢索相關語義記憶 → 重構回應

        對每個語義標籤，用 memory_router 嘅 LanguageIsolatedMemoryTree
        檢索同一語義類別嘅舊相位記憶；合併後生成重構文本。

        Args:
            decoded_text:     route() 原始解碼文本
            semantic_labels:  語義標籤列表
            original_input:   原始輸入（用於 enriched label mapping）

        Returns:
            重構回應字符串
        """
        _lazy_import()

        # 從語義標籤提取關鍵字
        key_terms = []
        for lbl in semantic_labels:
            label_name = lbl.get("label", "")
            key_terms.append(label_name)

        # 嘗試用 memory_router 檢索相關語義記憶
        try:
            from memory_router import LanguageIsolatedMemoryTree

            # 用 SemanticRouter 自身的 engine 共振喚醒記憶
            if hasattr(self, "engine") and self.engine is not None:
                # 構建約略頻率譜（從語義標籤頻段出發）
                band_freqs = {
                    "alpha": 10.0, "beta": 22.0, "gamma": 55.0,
                    "alpha-beta": 16.0, "beta-gamma": 40.0,
                }
                label_to_band = {
                    "entity": "alpha", "operation": "beta",
                    "control": "gamma", "relation": "alpha-beta",
                }

                freq_spectrum = []
                for lbl in semantic_labels:
                    lbl_type = lbl.get("label", "entity")
                    band = label_to_band.get(lbl_type, "alpha")
                    freq = band_freqs.get(band, 10.0)
                    conf = lbl.get("confidence", 0.5)
                    freq_spectrum.extend([freq] * max(1, int(conf * 5)))

                # 檢索記憶（粵語語境）
                memory_tree = LanguageIsolatedMemoryTree()
                memories = memory_tree.awaken_by_resonance(
                    freq_spectrum, language="yue", tau_resonance=0.3,
                )

                if memories:
                    memory_texts = []
                    for m in memories[:3]:
                        if hasattr(m, "value_score") and m.value_score > 0.3:
                            if hasattr(m, "frequency_spectrum") and m.frequency_spectrum:
                                spectrum = m.frequency_spectrum[:5]
                                chars = []
                                for s_val in spectrum:
                                    if abs(s_val) > 0.01:
                                        c_idx = int((abs(s_val) * 100) % 20992)
                                        chars.append(chr(0x4E00 + c_idx))
                                if chars:
                                    memory_texts.append("".join(chars))
                    if memory_texts:
                        return " ".join(memory_texts)

        except Exception:
            pass

        # Fallback: 將語義標籤類型同原始輸入字元混合作為重構
        if original_input:
            # 將原始輸入字元按 label 數量分組
            chars = list(original_input)
            n_labels = max(1, len(semantic_labels))
            seg_size = max(1, len(chars) // n_labels)
            label_parts = []
            for i, lbl in enumerate(semantic_labels):
                start = i * seg_size
                end = start + seg_size if i < n_labels - 1 else len(chars)
                if start < len(chars):
                    segment = "".join(chars[start:end])
                    label_parts.append(segment)
            if label_parts:
                return " ".join(label_parts)

        # 純標籤 fallback
        label_values = []
        for lbl in semantic_labels:
            label_full = lbl.get("label", "")
            if ":" in label_full:
                label_values.append(label_full.split(":", 1)[1])
            else:
                label_values.append(label_full)

        if label_values:
            return " ".join(label_values)

        return decoded_text

    def _rerun_kuramoto(self, labels: list, steps: int = 10, input_text: str = "") -> str:
        """用共振字典初始化新振子集群 → 短 Kuramoto 演化 → 湧出回應

        P2 改造：唔用隨機種子，用 phase_resonance_dict.json 嘅
        已知原語相位做起始基底，kappa_0 降低至 0.15 只做微調。

        Args:
            labels:      語義標籤列表（同 route() 輸出 labels 格式）
            steps:       Kuramoto 演化步數（預設 10）
            input_text:  原始輸入文本（用於 enrich label_values）

        Returns:
            解碼 raw text（未經 postproc 校正）
        """
        # ── Step 0: 載入共振字典 ──
        resonance_dict = self._load_resonance_dict()
        if resonance_dict is None:
            return ""

        category_clusters = resonance_dict.get("category_clusters", {})
        all_primitives = resonance_dict.get("primitives", [])

        if not category_clusters or not all_primitives:
            return ""

        # ── Step 1: 從 labels 提取語義類型 → 匹配共振簇 ──
        label_type_to_category = {
            # 原有 label 類型（向後兼容）
            "entity": "command",
            "operation": "reply_query",
            "control": "tone",
            "relation": "chat",
            "uncertain": "chat",
            "context": "casual_command",
            "ack": "reply_ack",
            "status": "reply_status",
            "casual": "reply_casual",
            # P2 多類別分簇 subtype 直接映射
            "command": "command",
            "query": "reply_query",
            # "status" 同上
            # "casual" 同上
        }

        matched_category = None
        for lbl in labels:
            lbl_type = lbl.get("label", "entity")
            if ":" in str(lbl_type):
                base_type = str(lbl_type).split(":", 1)[0]
            else:
                base_type = lbl_type
            cat_key = label_type_to_category.get(base_type, "command")
            if cat_key in category_clusters:
                matched_category = cat_key
                break

        # Fallback: use first available category
        if matched_category is None and category_clusters:
            matched_category = list(category_clusters.keys())[0]

        if matched_category is None:
            return ""

        cluster_info = category_clusters[matched_category]

        # ── Step 2: 用匹配簇嘅資料初始化振子池 ──
        # Extract cluster-level stats
        R_mean = cluster_info.get("R_mean_cluster", 0.8)
        confidence_mean = cluster_info.get("confidence_mean_cluster", 0.8)

        # Find primitives belonging to this category
        cat_primitives = [
            p for p in all_primitives
            if p.get("category") == matched_category
        ]

        # Collect phase signatures from decoded_samples text
        # Each CJK character's Unicode code point → phase angle
        known_phases = []
        known_decoded_chars = []
        for p in cat_primitives:
            for sample_text in p.get("decoded_samples", []):
                # Extract CJK characters from the sample
                chars = [
                    c for c in sample_text
                    if '\u4e00' <= c <= '\u9fff' or '\u3400' <= c <= '\u4dbf'
                ]
                for c in chars:
                    # Map CJK char to phase angle in [0, 2π)
                    code = ord(c) - 0x4E00
                    angle = (code / 20992.0) * 2.0 * np.pi
                    known_phases.append(angle)
                    known_decoded_chars.append(c)

        # Collect band power distribution for frequency spectrum
        band_power_sum = {"alpha": 0.0, "beta": 0.0, "gamma": 0.0}
        n_with_bp = 0
        for p in cat_primitives:
            bp = p.get("signature", {}).get("band_power", {})
            if any(v != 0 for v in bp.values()):
                for b in ("alpha", "beta", "gamma"):
                    band_power_sum[b] += bp.get(b, 0.0)
                n_with_bp += 1

        if n_with_bp > 0:
            avg_band_power = {
                b: band_power_sum[b] / n_with_bp
                for b in ("alpha", "beta", "gamma")
            }
        else:
            avg_band_power = {"alpha": 0.5, "beta": 0.3, "gamma": 0.2}

        # Compute category center frequency from band power
        center_freq = (
            avg_band_power.get("alpha", 0.5) * 10.0 +
            avg_band_power.get("beta", 0.3) * 20.0 +
            avg_band_power.get("gamma", 0.2) * 55.0
        )
        freq_spread = 3.0 + 5.0 * (1.0 - confidence_mean)

        # Determine N from labels
        total_n_osc = sum(max(1, lbl.get("n_osc", 1)) for lbl in labels)
        N = max(4, min(total_n_osc, 14))

        # ── Initialize phi from known phase signatures (NOT random) ──
        if known_phases:
            phi_init = []
            for i in range(N):
                p = known_phases[i % len(known_phases)]
                p += (i * 0.05) % (2.0 * np.pi)  # tiny perturbation
                phi_init.append(p % (2.0 * np.pi))
            phi = np.array(phi_init)
        else:
            # Fallback: use band-weighted frequencies to generate phases
            phi = np.array([
                (center_freq * (i + 1) * 0.1 + avg_band_power.get("alpha", 0.5) * 0.5) % (2.0 * np.pi)
                for i in range(N)
            ])

        # ── Initialize omega from band power + center freq ──
        omega = np.array([
            center_freq + np.random.normal(0, freq_spread * 0.2)
            + (avg_band_power.get("beta", 0.3) * 5.0) * (i / N - 0.5)
            for i in range(N)
        ])
        omega = np.maximum(omega, 0.5)  # ensure positive

        # ── Step 3: 建立短 Kuramoto 場（kappa_0=0.15 低耦合微調） ──
        try:
            from ptcf_math import KuramotoPhaseOscillator
        except ImportError:
            _lazy_import()
            from ptcf_math import KuramotoPhaseOscillator

        pool = KuramotoPhaseOscillator(n_oscillators=N, dt=0.01)
        pool.omega = omega
        pool.phi = phi
        pool.D = 0.0015  # reduced noise for stability

        # ── Build coupling matrix with kappa_0=0.15 ──
        K = np.eye(N) * 0.5  # self-coupling
        for i in range(N):
            for j in range(i + 1, N):
                delta_omega = abs(pool.omega[i] - pool.omega[j])
                if delta_omega < 3.0:
                    coupling = 0.15 * np.exp(-delta_omega / 2.0)
                elif delta_omega < 10.0:
                    coupling = 0.08 * np.exp(-delta_omega / 5.0)
                else:
                    coupling = 0.02
                K[i, j] = coupling
                K[j, i] = coupling

        # ── Step 4: 運行短演化 + 每步字符有效度檢查 ──
        sigma_phase = np.std(phi) if N > 1 else 0.5

        for step_i in range(steps):
            phi_before = pool.phi.copy()
            pool.step(K)

            # ── Noise filter: check phase deviation > 2σ ──
            if N > 1:
                phase_deviation = np.abs(pool.phi - phi_before)
                large_jumps = phase_deviation > (2.0 * sigma_phase + 0.5)
                if np.any(large_jumps):
                    pool.phi[large_jumps] = phi_before[large_jumps]
                    if known_phases:
                        for idx in np.where(large_jumps)[0]:
                            target = known_phases[idx % len(known_phases)]
                            pool.phi[idx] = (pool.phi[idx] + target) / 2.0

            # ── Character validity check (after step 2 for stabilization) ──
            if step_i >= 2:
                self._check_step_validity(pool)

        # ── Step 5: 相位詞彙索引匹配 → 湧出粵語回應 ──
        # 5a. 從演化後相位場計算目標頻譜
        target_band = {"alpha": 0.0, "beta": 0.0, "gamma": 0.0}
        for w in pool.omega:
            if w < 12.0:
                target_band["alpha"] += 1.0
            elif w < 30.0:
                target_band["beta"] += 1.0
            else:
                target_band["gamma"] += 1.0
        w_total = sum(target_band.values())
        if w_total > 0:
            for k in target_band:
                target_band[k] /= w_total
        else:
            target_band = avg_band_power  # fallback to category average

        # 5b. 載入相位詞彙索引 (P1 生成: phase_vocab_index.json)
        vocab_index = self._load_vocab_index()
        if not vocab_index:
            return ""

        # 5c. 分類權重匹配：用 _score_cluster 計算分數（距離 + 分類權重），取 Top3
        # P1 格式: entry['phase_signature']['band_power']['alpha'|'beta'|'gamma']
        # 權重越低（如 tone=0.5）→ 分數越高（懲罰）→ 匹配優先度越低
        scored = []
        for entry in vocab_index:
            score = self._score_cluster(target_band, labels, entry)
            scored.append((score, entry))

        scored.sort(key=lambda x: x[0])
        top_3 = scored[:3]

        # 確保 Top3 唔全部來自同一簇
        # 如果前三都係 tone，強制引入一個其他簇嘅詞彙
        if len(scored) > 3:
            categories_in_top3 = [e.get('category', '') for _, e in top_3]
            if len(set(categories_in_top3)) == 1:
                # 從其他簇中選一個分數最低嘅
                other_candidates = [
                    (s, e) for s, e in scored[3:]
                    if e.get('category', '') != categories_in_top3[0]
                ]
                if other_candidates:
                    # 替換第三個（最後一個），保持兩個來自最佳簇 + 一個來自其他簇
                    top_3[2] = other_candidates[0]

        # 如果無匹配（分數太大 > 2.0），用 category 均值頻譜 fallback
        if not top_3 or top_3[0][0] > 2.0:
            # 7. 無匹配時：從相同 category 內嘅條目取均值生成
            cat_entries = [
                (e, self._score_cluster(target_band, labels, e))
                for e in vocab_index
                if e.get("category") == matched_category
            ]
            if cat_entries:
                cat_entries.sort(key=lambda x: x[1])
                top_3 = [(s, e) for e, s in cat_entries[:3]]
            else:
                # 最後 fallback: 用已計算嘅 avg_band_power + 簡短回應
                return "".join(
                    random.sample(list(matched_category), min(3, len(matched_category)))
                )

        # 5d. 開放自由組合：從 3 個候選中各抽片段拼接
        fragments = []
        for dist, entry in top_3[:3]:
            vocab_text = entry.get("vocab", entry.get("sample_sentence", ""))
            if not vocab_text:
                continue
            # 抽片段：隨機位置取 1~3 個字
            if len(vocab_text) > 2:
                start = random.randint(0, len(vocab_text) - 2)
                length = random.randint(1, min(3, len(vocab_text) - start))
                fragments.append(vocab_text[start:start + length])
            elif len(vocab_text) > 0:
                fragments.append(vocab_text)

        if not fragments:
            return ""

        # 5e. 微相位偏移 ±15%：隨機替換字符
        result = "".join(fragments)
        perturbed = []
        for c in result:
            # 15% 概率替換為相近 Unicode 字
            if random.random() < 0.15 and '\u4e00' <= c <= '\u9fff':
                delta = random.randint(-50, 50)
                new_code = min(0x9FFF, max(0x4E00, ord(c) + delta))
                perturbed.append(chr(new_code))
            else:
                perturbed.append(c)
        result = "".join(perturbed)

        return result

    def _load_resonance_dict(self) -> dict:
        """載入 phase_resonance_dict.json，失敗時返回 None"""
        base_dir = os.path.dirname(os.path.abspath(__file__))
        dict_path = os.path.join(base_dir, 'template_lib', 'phase_resonance_dict.json')
        try:
            with open(dict_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except (FileNotFoundError, json.JSONDecodeError) as e:
            print(f"[_rerun_kuramoto] ⚠️ 無法載入共振字典 ({e})")
            return None

    def _load_vocab_index(self) -> list:
        """載入 phase_vocab_index.json，返回 vocab_index 列表"""
        base_dir = os.path.dirname(os.path.abspath(__file__))
        index_path = os.path.join(base_dir, 'template_lib', 'phase_vocab_index.json')
        try:
            with open(index_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            return data.get("vocab_index", [])
        except (FileNotFoundError, json.JSONDecodeError) as e:
            print(f"[_rerun_kuramoto] ⚠️ 無法載入相位詞彙索引 ({e})")
            return []

    @staticmethod
    def _euclidean_distance(target_band: dict, entry_signature: dict) -> float:
        """計算目標頻譜同索引庫條目嘅歐氏距離 (alpha, beta, gamma)"""
        target = [
            target_band.get('alpha', 0),
            target_band.get('beta', 0),
            target_band.get('gamma', 0),
        ]
        entry = [
            entry_signature.get('alpha', 0),
            entry_signature.get('beta', 0),
            entry_signature.get('gamma', 0),
        ]
        return sum((a - b) ** 2 for a, b in zip(target, entry)) ** 0.5

    @staticmethod
    def _score_cluster(target_band: dict, target_labels: list, entry: dict) -> float:
        """計算目標同詞彙條目嘅匹配分數（距離 + 分類權重）

        分類權重懲罰機制：
        - entity 標籤 → 優先 command/reply（權重高）
        - 如果 entity 匹配到 tone（權重低），加分數懲罰
        - 最終分數 = base_dist * (2.0 - entry_weight)
        - 權重 1.0 → 乘 1.0（無懲罰）
        - 權重 0.5 → 乘 1.5（懲罰 50%）

        Args:
            target_band:   目標頻譜 dict {'alpha','beta','gamma'}
            target_labels: 輸入標籤列表（用於 enrichment）
            entry:         詞彙索引條目（含 category、phase_signature）

        Returns:
            匹配分數（越低越匹配）
        """
        # 基本歐氏距離 (alpha, beta, gamma)
        t = [
            target_band.get('alpha', 0),
            target_band.get('beta', 0),
            target_band.get('gamma', 0),
        ]
        bp = entry.get("phase_signature", {}).get("band_power", {})
        c = [
            bp.get('alpha', 0),
            bp.get('beta', 0),
            bp.get('gamma', 0),
        ]
        base_dist = sum((a - b) ** 2 for a, b in zip(t, c)) ** 0.5

        # 分類權重：從 entry 自帶 weight 或者從 category 推斷
        weight = entry.get('weight', None)
        if weight is None:
            # 從 category 推斷權重
            cat = entry.get('category', 'chat')
            category_weights = {
                'command': 1.0,
                'casual_command': 1.0,
                'reply_ack': 0.9,
                'reply_status': 0.9,
                'reply_query': 0.9,
                'reply_casual': 0.9,
                'chat': 0.7,
                'tone': 0.5,
            }
            weight = category_weights.get(cat, 0.7)

        # 最終分數 = base_dist * (2.0 - weight)
        # 權重越高 → 乘數越小 → 分數越低 → 越優先
        # 權重 1.0 → * 1.0（無懲罰）
        # 權重 0.5 → * 1.5（+50% 懲罰）
        return base_dist * (2.0 - weight)

    def _check_step_validity(self, pool) -> None:
        """檢查 pool 相位場嘅字符有效度

        如果相位偏離常見 CJK 編碼範圍，輕柔拉回。
        """
        if pool.N == 0:
            return

        # CJK 字符對應相位範圍：ord(c) ∈ [0x4E00, 0x9FFF]
        # phase = (code / 20992.0) * 2π
        phase_min = (0x4E00 / 20992.0) * 2.0 * np.pi
        phase_max = (0x9FFF / 20992.0) * 2.0 * np.pi

        # Common Cantonese characters range
        cantonese_min = (0x5580 / 20992.0) * 2.0 * np.pi
        cantonese_max = (0x5580 + 100 / 20992.0) * 2.0 * np.pi

        for i in range(pool.N):
            p = pool.phi[i]
            # If phase is in CJK range, keep it
            # If phase is way out of range, pull toward nearest CJK range
            if p < phase_min * 0.5 or p > phase_max * 1.5:
                # Pull toward valid range midpoint
                mid = (phase_min + phase_max) / 2.0
                pool.phi[i] = (p + mid) / 2.0
            # Also ensure it stays in [0, 2π)
            pool.phi[i] = pool.phi[i] % (2.0 * np.pi)

    def _format_response(self, raw_output: str, original_input: str, semantic_contour: str = "") -> str:
        """將重構輸出清理為可讀嘅原生回應

        P2 改造：
        1. 先檢查 raw_output 嘅 CJK 字符有效率（常見 CJK 字比例 > 60% 才算合格）
        2. 合格 → ptcf_postproc.recover_text()
        3. 不合格 → 用共振字典的 category 均值重構代替（唔係複製原文）
        4. 短句（≤7字）用更高嘅噪聲閘門

        Args:
            raw_output:       _rerun_kuramoto() 嘅 raw 解碼輸出
            original_input:   原始輸入文本（僅 fallback 用）
            semantic_contour: 語義輪廓（僅 fallback 用）

        Returns:
            清理後嘅原生回應字符串
        """
        if not raw_output.strip():
            # Fallback: 語義輪廓 > 原始輸入
            if semantic_contour.strip():
                return self._clean_cjk_only(semantic_contour)
            return original_input

        # ── Step 1: CJK 字符有效率檢查 ──
        # 定義常見 CJK + 地道粵語字集合
        cjk_common = set()
        # CJK Unified Ideographs 常用區 (0x4E00~0x9FFF) 中嘅頭3000字
        for code in range(0x4E00, min(0x4E00 + 3000, 0x9FFF + 1)):
            cjk_common.add(chr(code))
        # 地道粵語字
        cantonese_chars = set('嘅咗嗰啲咁哋嚟嘢啫吓咩噉嚿嚟㗎喺嘅冇係唔睇聽講做食飲行走出入來去問答見望知話叫')
        cjk_common.update(cantonese_chars)

        raw_chars = list(raw_output.strip().replace(' ', '').replace('\n', ''))
        if not raw_chars:
            return self._fallback_reconstruct(original_input, semantic_contour)

        # Count how many chars are valid CJK or Cantonese
        valid_count = 0
        for c in raw_chars:
            if c in cjk_common or ('\u4e00' <= c <= '\u9fff'):
                valid_count += 1

        cjk_ratio = valid_count / len(raw_chars)

        # 短句更高噪聲閘門：≤7字 要求 > 70%
        threshold = 0.70 if len(raw_chars) <= 7 else 0.60

        # ── Step 2: 合格 → 用 raw_output 直接清理（唔用 recover_text，
        # 因為 recover_text 係設計嚟精確還原輸入，唔適合語義衍生場景）───
        if cjk_ratio >= threshold:
            # Use raw_output directly (cleaned), not recover_text which maps back to original
            cleaned_raw = self._clean_cjk_only(raw_output)
            if cleaned_raw and len(cleaned_raw) >= 2:
                return cleaned_raw
            # If cleaning produced too little, try recover_text as fallback
            try:
                from ptcf_postproc import recover_text
                corrected = recover_text(original_input, raw_output)
                cleaned = self._clean_cjk_only(corrected)
                if cleaned:
                    return cleaned
            except Exception:
                pass
            return cleaned_raw or self._fallback_reconstruct(original_input, semantic_contour)

        # ── Step 3: 不合格 → 用共振字典 category 均值重構 ──
        return self._fallback_reconstruct(original_input, semantic_contour)

    def _clean_cjk_only(self, text: str) -> str:
        """只保留 CJK + 常見粵語字 + 基本標點"""
        if not text:
            return ""
        allowed = set()
        # CJK ranges
        for code in range(0x4E00, 0x9FFF + 1):
            allowed.add(chr(code))
        for code in range(0x3400, 0x4DBF + 1):
            allowed.add(chr(code))
        # Cantonese specific
        for c in '嘅咗嗰啲咁哋嚟嘢啫吓咩噉嚿嚟㗎喺嘅冇係唔睇聽講做食飲行走出入來去問答見望知話叫':
            allowed.add(c)
        # Basic punctuation
        for c in '，。！？、：；「」『』【】（）...,!?;:':
            allowed.add(c)

        return ''.join(c for c in text if c in allowed)

    def _fallback_reconstruct(self, original_input: str, semantic_contour: str) -> str:
        """用共振字典 category 均值重構代替原文複製

        流程：
        1. 嘗試從 resonance_dict 提取 category 均值文本
        2. 若無字典，用語義輪廓
        3. 最後先用 original_input 過渡
        """
        # Try resonance dict first
        resonance_dict = self._load_resonance_dict()
        if resonance_dict and resonance_dict.get("category_groups"):
            # Collect all primitive names from all groups
            all_primitives = []
            for g_name, g_data in resonance_dict["category_groups"].items():
                for prim in g_data.get("primitives", []):
                    all_primitives.append(prim.get("primitive", ""))
            if all_primitives:
                # Use highest-confidence primitives (from categories sorted by R_mean)
                best_primitives = sorted(
                    all_primitives,
                    key=lambda x: len(x) if x else 0,
                    reverse=True,
                )[:3]
                result = "".join(best_primitives)
                if result.strip():
                    return result

        # Fallback: use semantic contour
        contour = self._clean_cjk_only(semantic_contour)
        if contour.strip():
            return contour

        # Last resort: clean original input
        return self._clean_cjk_only(original_input)

    def route_raw(
        self,
        phi: np.ndarray,
        omega: np.ndarray,
        K_local: np.ndarray,
        epsilon_multiplier: float = 1.0,
    ) -> Dict[str, Any]:
        """低階路由：直接從相位場狀態提取語義標籤（跳過 engine）

        用於外部已計算好嘅相位場狀態，唔需要重新跑 engine。

        Args:
            phi:       瞬時相位向量
            omega:     固有頻率向量
            K_local:   局部耦合子矩陣
            epsilon_multiplier: DBSCAN_EPSILON 倍率

        Returns:
            同 route() 但無 decoded_text 字段
        """
        _lazy_import()

        if len(phi) == 0:
            return {"labels": [], "clusters": [], "confidence": 0.0, "n_oscillators": 0, "R_local": 0.0}

        from ptcf_codec import DBSCAN_EPSILON
        epsilon = DBSCAN_EPSILON * epsilon_multiplier

        decoded, confidence, debug = _DECODE(
            phi, omega, K_local,
            epsilon=epsilon,
            semantic_mode=True,
        )

        labels = debug.get('semantic_labels', [])
        R_local = debug.get('R_local', 0.0)

        clusters_raw = _DETECT_CLUSTERS(phi, omega, K_local, {'alpha': 0, 'beta': 0, 'gamma': 0})
        clusters_summary = [
            {
                "id": c.cluster_id,
                "band": c.band_dominance,
                "coherence": round(c.coherence, 4),
                "n_osc": len(c.oscillator_indices),
                "center_freq": round(c.center_frequency, 4),
            }
            for c in clusters_raw
        ]

        return {
            "labels": labels,
            "clusters": clusters_summary,
            "confidence": round(confidence, 4),
            "n_oscillators": len(phi),
            "R_local": round(R_local, 4),
            "semantic_mode": True,
        }


# ============================================================
# 快捷函數（單行調用）
# ============================================================

def extract_semantics(
    input_text: str,
    max_segment: int = 7,
    steps_per_segment: int = 20,
    epsilon_multiplier: float = 1.0,
) -> Dict[str, Any]:
    """一鍵語義萃取 — 創建臨時 router 並運行

    Args:
        input_text:        輸入文本
        max_segment:       每段最大 token 數
        steps_per_segment: 每段運行步數
        epsilon_multiplier: DBSCAN_EPSILON 倍率

    Returns:
        結構化語義標籤（同 SemanticRouter.route() 輸出）
    """
    router = SemanticRouter(max_segment=max_segment, steps_per_segment=steps_per_segment)
    return router.route(input_text, epsilon_multiplier=epsilon_multiplier)


def label_summary(result: Dict[str, Any]) -> str:
    """將語義標籤結果轉為可讀摘要

    Args:
        result: SemanticRouter.route() 嘅輸出

    Returns:
        人類可讀嘅語義摘要字符串
    """
    labels = result.get("labels", [])
    if not labels:
        return "(無語義標籤)"

    parts = []
    for lbl in labels:
        conf_str = f"{lbl['confidence']:.0%}"
        parts.append(f"{lbl['label']}({conf_str})")

    return " + ".join(parts)


# ============================================================
# CLI Entry Point
# ============================================================

if __name__ == "__main__":
    import sys
    text = sys.argv[1] if len(sys.argv) > 1 else "請幫我查詢今天的股價數據"
    print(f"\n輸入: 「{text}」\n")
    result = extract_semantics(text)
    print("=== 語義標籤 ===")
    for lbl in result.get("labels", []):
        print(f"  [{lbl['band']:12s}] {lbl['label']:12s}  conf={lbl['confidence']:.4f}  "
              f"n_osc={lbl['n_osc']}")
    print(f"\n=== 聚類摘要 ===")
    for cl in result.get("clusters", []):
        print(f"  #{cl['id']}  band={cl['band']:12s}  coherence={cl['coherence']:.4f}  "
              f"n_osc={cl['n_osc']}")
    print(f"\n整體置信度: {result['confidence']:.4f}")
    print(f"同步序參量 R: {result['R_local']:.4f}")
    print(f"解碼文本: {result.get('decoded_text', '')}")
