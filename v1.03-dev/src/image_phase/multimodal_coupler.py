"""
multimodal_coupler.py — 圖像場 ↔ 文字場耦合介面
==================================================
輸入：
  - image_phase: PhaseMapResult（圖像振子場）
  - text_features: dict {R, S, band_power}（文字 PTCF 場）
  - coupling_strength κ ∈ [0, 1]

輸出：
  - fused: dict {R, S, band_power}（融合後場狀態）
  - delta: 圖像對文字場的影響量（調試用）

耦合模型：
  R_fused    = (1−κ)·R_text    + κ·R_image
  S_fused    = (1−κ)·S_text    + κ·S_image
  bp_fused   = (1−κ)·bp_text   + κ·bp_image

  κ=0: 純文字場（圖像無影響）
  κ=1: 純圖像場（文字無影響）
  κ=0.3: 文字主導，圖像補充（推薦默認）

完全隔離 ESP32 / 音頻 / 文字意圖分類模塊。
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Dict, Optional

from .phase_mapper import PhaseMapResult


@dataclass
class CoupledFieldState:
    """耦合後的場狀態（可直接送 IntentClassifier.classify()）"""
    R: float
    S: float
    band_power: Dict[str, float]
    coupling_strength: float

    # 調試信息
    R_text: float = 0.0
    R_image: float = 0.0
    S_text: float = 0.0
    S_image: float = 0.0
    delta_R: float = 0.0
    delta_S: float = 0.0

    def to_classify_kwargs(self) -> dict:
        """直接用於 IntentClassifier.classify(**kwargs)"""
        return {
            "R": round(self.R, 4),
            "S": round(self.S, 4),
            "band_power": {k: round(v, 4) for k, v in self.band_power.items()},
        }

    def summary(self) -> dict:
        return {
            "κ": round(self.coupling_strength, 3),
            "R_fused": round(self.R, 4),
            "S_fused": round(self.S, 4),
            "band_power": {k: round(v, 4) for k, v in self.band_power.items()},
            "delta_R": round(self.delta_R, 4),
            "delta_S": round(self.delta_S, 4),
        }


class MultimodalCoupler:
    """圖像場 ↔ 文字場耦合器

    Usage:
        coupler = MultimodalCoupler(coupling_strength=0.3)
        fused = coupler.couple(image_phase_result, text_ptcf_features)
        result = classifier.classify(text=..., **fused.to_classify_kwargs())
    """

    def __init__(
        self,
        coupling_strength: float = 0.3,  # κ
        mode: str = "linear",             # 目前只支持 linear，後期可加 resonance
    ):
        if not 0.0 <= coupling_strength <= 1.0:
            raise ValueError(f"coupling_strength must be in [0,1], got {coupling_strength}")
        self.coupling_strength = coupling_strength
        self.mode = mode

    def couple(
        self,
        image_phase: PhaseMapResult,
        text_features: Optional[Dict] = None,
    ) -> CoupledFieldState:
        """執行場耦合

        Args:
            image_phase:   圖像相位映射結果
            text_features: 文字場特徵 {R, S, band_power}
                          如果 None，使用中性默認值（純圖像模式）

        Returns:
            CoupledFieldState
        """
        # 提取圖像場特徵
        R_img = image_phase.R
        S_img = image_phase.S
        bp_img = image_phase.band_power

        # 文字場特徵（默認中性值）
        if text_features is None:
            text_features = {
                "R": 0.5, "S": 0.5,
                "band_power": {"alpha": 0.33, "beta": 0.33, "gamma": 0.34}
            }
        R_txt = text_features.get("R", 0.5)
        S_txt = text_features.get("S", 0.5)
        bp_txt = text_features.get("band_power", {"alpha": 0.33, "beta": 0.33, "gamma": 0.34})

        κ = self.coupling_strength

        # 線性耦合
        R_fused = (1 - κ) * R_txt + κ * R_img
        S_fused = (1 - κ) * S_txt + κ * S_img

        # 頻段功率融合
        bp_keys = set(bp_txt) | set(bp_img)
        bp_fused = {}
        for k in bp_keys:
            v_txt = bp_txt.get(k, 0.33)
            v_img = bp_img.get(k, 0.33)
            bp_fused[k] = (1 - κ) * v_txt + κ * v_img

        # 正規化 band_power（確保總和=1）
        total = sum(bp_fused.values())
        if total > 0:
            bp_fused = {k: v / total for k, v in bp_fused.items()}

        return CoupledFieldState(
            R=R_fused,
            S=S_fused,
            band_power=bp_fused,
            coupling_strength=κ,
            R_text=R_txt,
            R_image=R_img,
            S_text=S_txt,
            S_image=S_img,
            delta_R=R_fused - R_txt,
            delta_S=S_fused - S_txt,
        )

    def sweep_kappa(
        self,
        image_phase: PhaseMapResult,
        text_features: Optional[Dict] = None,
        steps: int = 11,
    ) -> list:
        """掃描 κ 從 0→1，觀察耦合影響

        Returns:
            list of CoupledFieldState
        """
        results = []
        original_kappa = self.coupling_strength
        for i in range(steps):
            self.coupling_strength = i / (steps - 1)
            results.append(self.couple(image_phase, text_features))
        self.coupling_strength = original_kappa
        return results
