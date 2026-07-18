"""
image_phase — 圖像相位映射子包
================================
提供圖像→Kuramoto相位場的完整轉換鏈：

  ImageSampler   → 圖像分塊採樣（亮度/邊緣特徵）
  PhaseMapper    → 特徵→相位映射（多種映射模式）
  MultimodalCoupler → 圖像場 ↔ 文字場耦合

新分支：feat/image-phase-mapping
完全隔離文字意圖分類、記憶樹、ESP32 硬體模塊。
"""
from .image_sampler import ImageSampler, ImageBlock, SamplerResult
from .phase_mapper import PhaseMapper, PhaseMapResult
from .multimodal_coupler import MultimodalCoupler, CoupledFieldState

__all__ = [
    "ImageSampler", "ImageBlock", "SamplerResult",
    "PhaseMapper", "PhaseMapResult",
    "MultimodalCoupler", "CoupledFieldState",
]
