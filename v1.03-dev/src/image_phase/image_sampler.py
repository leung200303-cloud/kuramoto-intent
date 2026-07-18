"""
image_sampler.py — 圖像分塊採樣模塊
=====================================
輸入：本地圖像路徑 / PIL Image / numpy array
輸出：每個分塊的 {brightness, edge_strength, x, y, w, h}

設計原則：
- 唔依賴大模型 API
- 純 CPU，家用電腦可跑
- 輸出值範圍標準化到 [0, 1]，直接送 phase mapper
- 完全隔離 ESP32 / 音頻 / 文字意圖分類模塊
"""
from __future__ import annotations
import math
from dataclasses import dataclass, field
from typing import List, Optional, Tuple, Union

import numpy as np
from PIL import Image, ImageFilter


@dataclass
class ImageBlock:
    """單個圖像分塊的特徵"""
    x: int           # 左上角 x（像素）
    y: int           # 左上角 y（像素）
    w: int           # 寬度
    h: int           # 高度
    brightness: float     # 平均亮度 [0,1]
    edge_strength: float  # 邊緣強度 [0,1]
    # 衍生特徵（可擴展）
    contrast: float = 0.0      # 塊內對比度 [0,1]
    block_idx: int = 0         # 線性索引

    @property
    def center(self) -> Tuple[float, float]:
        return (self.x + self.w / 2, self.y + self.h / 2)

    def to_dict(self) -> dict:
        return {
            "block_idx": self.block_idx,
            "x": self.x, "y": self.y, "w": self.w, "h": self.h,
            "brightness": round(self.brightness, 4),
            "edge_strength": round(self.edge_strength, 4),
            "contrast": round(self.contrast, 4),
        }


@dataclass
class SamplerResult:
    """採樣器完整輸出"""
    blocks: List[ImageBlock]
    image_width: int
    image_height: int
    grid_cols: int
    grid_rows: int
    block_w: int
    block_h: int

    @property
    def feature_matrix(self) -> np.ndarray:
        """返回 (N, 2) 特徵矩陣：[brightness, edge_strength]"""
        return np.array([[b.brightness, b.edge_strength] for b in self.blocks])

    @property
    def brightness_grid(self) -> np.ndarray:
        """返回 (rows, cols) 亮度網格"""
        arr = np.array([b.brightness for b in self.blocks])
        return arr.reshape(self.grid_rows, self.grid_cols)

    @property
    def edge_grid(self) -> np.ndarray:
        """返回 (rows, cols) 邊緣強度網格"""
        arr = np.array([b.edge_strength for b in self.blocks])
        return arr.reshape(self.grid_rows, self.grid_cols)

    def summary(self) -> dict:
        bf = self.feature_matrix
        return {
            "total_blocks": len(self.blocks),
            "grid": f"{self.grid_cols}x{self.grid_rows}",
            "image_size": f"{self.image_width}x{self.image_height}",
            "brightness_mean": round(float(bf[:, 0].mean()), 4),
            "brightness_std":  round(float(bf[:, 0].std()),  4),
            "edge_mean":       round(float(bf[:, 1].mean()), 4),
            "edge_std":        round(float(bf[:, 1].std()),  4),
        }


class ImageSampler:
    """圖像分塊採樣器

    Usage:
        sampler = ImageSampler(grid_cols=8, grid_rows=8)
        result = sampler.sample("screenshot.png")
        print(result.summary())
    """

    def __init__(
        self,
        grid_cols: int = 8,
        grid_rows: int = 8,
        edge_kernel: str = "FIND_EDGES",  # PIL filter name
    ):
        self.grid_cols = grid_cols
        self.grid_rows = grid_rows
        self.edge_kernel = edge_kernel

    def sample(
        self,
        source: Union[str, Image.Image, np.ndarray],
        resize_to: Optional[Tuple[int, int]] = None,
    ) -> SamplerResult:
        """執行採樣

        Args:
            source:    圖像來源（路徑、PIL Image 或 numpy array）
            resize_to: 可選，採樣前 resize（統一尺寸方便比較）

        Returns:
            SamplerResult
        """
        img = self._load(source)
        if resize_to:
            img = img.resize(resize_to, Image.LANCZOS)

        img_gray = img.convert("L")  # 轉灰度
        img_arr = np.array(img_gray, dtype=np.float32) / 255.0  # [0,1]

        # 邊緣圖（Sobel 近似）
        edge_img = img_gray.filter(ImageFilter.FIND_EDGES)
        edge_arr = np.array(edge_img, dtype=np.float32) / 255.0

        W, H = img_gray.size
        bw = W // self.grid_cols
        bh = H // self.grid_rows

        blocks: List[ImageBlock] = []
        idx = 0
        for row in range(self.grid_rows):
            for col in range(self.grid_cols):
                x0 = col * bw
                y0 = row * bh
                x1 = x0 + bw
                y1 = y0 + bh

                patch = img_arr[y0:y1, x0:x1]
                epatch = edge_arr[y0:y1, x0:x1]

                brightness = float(patch.mean())
                edge_strength = float(epatch.mean())
                contrast = float(patch.std())

                blocks.append(ImageBlock(
                    x=x0, y=y0, w=bw, h=bh,
                    brightness=brightness,
                    edge_strength=edge_strength,
                    contrast=contrast,
                    block_idx=idx,
                ))
                idx += 1

        return SamplerResult(
            blocks=blocks,
            image_width=W,
            image_height=H,
            grid_cols=self.grid_cols,
            grid_rows=self.grid_rows,
            block_w=bw,
            block_h=bh,
        )

    # ── 靜態方法：從 numpy array 生成示範圖 ──
    @staticmethod
    def create_demo_image(
        width: int = 256,
        height: int = 256,
        pattern: str = "gradient",
    ) -> Image.Image:
        """生成示範圖（唔需要真實截圖也可跑測試）

        Patterns:
            gradient  — 左→右亮度漸變
            checkers  — 棋盤格（高邊緣）
            mixed     — 左半漸變 + 右半棋盤
            noise     — 隨機噪聲
        """
        arr = np.zeros((height, width), dtype=np.uint8)
        if pattern == "gradient":
            for x in range(width):
                arr[:, x] = int(x / width * 255)
        elif pattern == "checkers":
            cell = 32
            for y in range(height):
                for x in range(width):
                    arr[y, x] = 255 if ((x // cell) + (y // cell)) % 2 == 0 else 0
        elif pattern == "mixed":
            half = width // 2
            for x in range(half):
                arr[:, x] = int(x / half * 255)
            cell = 32
            for y in range(height):
                for x in range(half, width):
                    arr[y, x] = 255 if ((x // cell) + (y // cell)) % 2 == 0 else 0
        elif pattern == "noise":
            arr = np.random.randint(0, 256, (height, width), dtype=np.uint8)
        return Image.fromarray(arr, mode="L")

    def _load(self, source: Union[str, Image.Image, np.ndarray]) -> Image.Image:
        if isinstance(source, str):
            return Image.open(source)
        if isinstance(source, np.ndarray):
            if source.dtype != np.uint8:
                source = (source * 255).clip(0, 255).astype(np.uint8)
            return Image.fromarray(source)
        if isinstance(source, Image.Image):
            return source
        raise TypeError(f"Unsupported source type: {type(source)}")
