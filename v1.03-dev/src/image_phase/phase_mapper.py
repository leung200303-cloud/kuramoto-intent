"""
phase_mapper.py — 特徵→Kuramoto相位映射層
===========================================
輸入：ImageSampler 輸出的 SamplerResult（亮度/邊緣特徵）
輸出：每個振子的初始相位 φ ∈ [0, 2π]，及融合後的 R（order parameter）

映射原理：
  φ_i = 2π × f(brightness_i, edge_i)
  其中 f 係可配置的映射函數：
    - "brightness"   : φ = 2π × brightness
    - "edge"         : φ = 2π × edge_strength
    - "combined"     : φ = 2π × (α·brightness + β·edge)
    - "polar"        : φ = atan2(edge, brightness)  ——幾何映射
    - "contrast_mod" : φ = 2π × brightness + π × contrast（相位調製）

PTCF 銜接點：
  - R（order parameter）= |mean(exp(iφ))| ∈ [0,1]
  - S（語義張力代理）= std(φ) / π ∈ [0,1]
  - band_power 由相位頻率分佈估算（alpha/beta/gamma 段）

完全隔離 ESP32 / 音頻 / 文字意圖分類模塊。
"""
from __future__ import annotations
import math
from dataclasses import dataclass, field
from typing import Dict, List, Literal, Optional, Tuple

import numpy as np

from .image_sampler import SamplerResult


# 映射模式類型
MappingMode = Literal["brightness", "edge", "combined", "polar", "contrast_mod"]


@dataclass
class PhaseMapResult:
    """相位映射完整輸出"""
    phases: np.ndarray           # shape (N,)，φ ∈ [0, 2π]
    R: float                     # Kuramoto order parameter [0,1]
    S: float                     # 語義張力代理 [0,1]
    band_power: Dict[str, float] # {"alpha": x, "beta": y, "gamma": z}
    mode: str
    n_oscillators: int

    # 原始特徵備份（調試用）
    brightness_arr: Optional[np.ndarray] = field(default=None, repr=False)
    edge_arr: Optional[np.ndarray] = field(default=None, repr=False)

    def to_ptcf_input(self) -> dict:
        """轉換為 PTCF IntentClassifier.classify() 所需格式

        Returns:
            dict with keys: R, S, band_power
            (text + semantic_labels 仍由文字模塊提供，圖像補充信號)
        """
        return {
            "R": round(self.R, 4),
            "S": round(self.S, 4),
            "band_power": {k: round(v, 4) for k, v in self.band_power.items()},
        }

    def summary(self) -> dict:
        return {
            "mode": self.mode,
            "n_oscillators": self.n_oscillators,
            "R": round(self.R, 4),
            "S": round(self.S, 4),
            "band_power": {k: round(v, 4) for k, v in self.band_power.items()},
            "phase_mean": round(float(self.phases.mean()), 4),
            "phase_std":  round(float(self.phases.std()),  4),
        }


class PhaseMapper:
    """特徵→Kuramoto相位映射器

    Usage:
        mapper = PhaseMapper(mode="combined", alpha=0.6, beta=0.4)
        phase_result = mapper.map(sampler_result)
        ptcf_input = phase_result.to_ptcf_input()
        # → 送入 IntentClassifier.classify(..., R=ptcf_input["R"], ...)
    """

    def __init__(
        self,
        mode: MappingMode = "combined",
        alpha: float = 0.6,    # brightness 權重（combined 模式）
        beta: float = 0.4,     # edge 權重（combined 模式）
        phase_offset: float = 0.0,  # 全局相位偏移 [0, 2π]
    ):
        self.mode = mode
        self.alpha = alpha
        self.beta = beta
        self.phase_offset = phase_offset

        # 確保 alpha + beta = 1（combined 模式）
        total = alpha + beta
        if total > 0:
            self.alpha /= total
            self.beta /= total

    def map(self, sampler_result: SamplerResult) -> PhaseMapResult:
        """執行特徵→相位映射

        Args:
            sampler_result: ImageSampler 輸出

        Returns:
            PhaseMapResult
        """
        fm = sampler_result.feature_matrix  # (N, 2): [brightness, edge]
        brightness = fm[:, 0]
        edge = fm[:, 1]
        contrast = np.array([b.contrast for b in sampler_result.blocks])

        phases = self._compute_phases(brightness, edge, contrast)

        # ── 計算 Kuramoto order parameter R ──
        # R = |mean(exp(iφ))| ∈ [0,1]
        # R≈1: 高同步（圖像語義集中）
        # R≈0: 低同步（圖像語義散亂）
        complex_mean = np.mean(np.exp(1j * phases))
        R = float(np.abs(complex_mean))

        # ── 計算語義張力代理 S ──
        # S = std(φ) / π，標準化到 [0,1]
        S = float(min(np.std(phases) / math.pi, 1.0))

        # ── 估算 band_power ──
        # 用相位差分頻率代理三個頻段
        band_power = self._estimate_band_power(phases)

        return PhaseMapResult(
            phases=phases,
            R=R,
            S=S,
            band_power=band_power,
            mode=self.mode,
            n_oscillators=len(phases),
            brightness_arr=brightness,
            edge_arr=edge,
        )

    def _compute_phases(
        self,
        brightness: np.ndarray,
        edge: np.ndarray,
        contrast: np.ndarray,
    ) -> np.ndarray:
        """核心映射邏輯"""
        TWO_PI = 2 * math.pi

        if self.mode == "brightness":
            phases = brightness * TWO_PI

        elif self.mode == "edge":
            phases = edge * TWO_PI

        elif self.mode == "combined":
            # 加權線性組合
            combined = self.alpha * brightness + self.beta * edge
            phases = combined * TWO_PI

        elif self.mode == "polar":
            # 幾何映射：atan2 → [−π, π] → normalize to [0, 2π]
            phases = np.arctan2(edge, brightness)
            phases = (phases + math.pi)  # → [0, 2π]

        elif self.mode == "contrast_mod":
            # 亮度決定基礎相位，對比度做相位調製
            base = brightness * TWO_PI
            modulation = contrast * math.pi  # 對比度調製幅度
            phases = base + modulation

        else:
            raise ValueError(f"Unknown mapping mode: {self.mode}")

        # 應用全局偏移並標準化到 [0, 2π]
        phases = (phases + self.phase_offset) % TWO_PI
        return phases.astype(np.float64)

    def _estimate_band_power(self, phases: np.ndarray) -> Dict[str, float]:
        """從相位分佈估算頻段功率

        方法：將 [0, 2π] 分三段，統計各段振子比例
          alpha [0, 2π/3)     — 低頻（慢振子，高亮區）
          beta  [2π/3, 4π/3)  — 中頻（中等振子）
          gamma [4π/3, 2π)    — 高頻（快振子，邊緣區）

        Returns:
            {"alpha": x, "beta": y, "gamma": z}，三者和=1
        """
        TWO_PI = 2 * math.pi
        n = len(phases)
        if n == 0:
            return {"alpha": 0.33, "beta": 0.33, "gamma": 0.34}

        alpha_count = float(np.sum(phases < TWO_PI / 3))
        beta_count  = float(np.sum((phases >= TWO_PI / 3) & (phases < 2 * TWO_PI / 3)))
        gamma_count = float(np.sum(phases >= 2 * TWO_PI / 3))

        total = alpha_count + beta_count + gamma_count
        return {
            "alpha": alpha_count / total,
            "beta":  beta_count  / total,
            "gamma": gamma_count / total,
        }

    def compare_modes(
        self,
        sampler_result: SamplerResult,
        modes: Optional[List[MappingMode]] = None,
    ) -> Dict[str, PhaseMapResult]:
        """對同一圖像用多種映射模式比較

        Returns:
            {mode_name: PhaseMapResult}
        """
        if modes is None:
            modes = ["brightness", "edge", "combined", "polar", "contrast_mod"]

        original_mode = self.mode
        results = {}
        for mode in modes:
            self.mode = mode
            results[mode] = self.map(sampler_result)
        self.mode = original_mode
        return results
