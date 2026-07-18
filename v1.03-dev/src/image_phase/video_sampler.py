"""
video_sampler.py — 影片逐幀採樣模塊
=====================================
輸入：本地影片檔路徑（mp4/avi/mov/mkv 等 cv2 支持格式）
輸出：每個抽樣幀的 ImageMemoryNode（存入記憶樹）

設計原則：
  - 重用現有 ImageSampler + PhaseMapper + ImageMemoryStore
  - 按幀率抽樣（默認每秒 2 幀），唔需要處理每一幀
  - 場景切換檢測：相鄰幀 R/S 差值超過閾值 = 場景變化
  - 完全隔離 ESP32 / 音頻 / 文字意圖分類模塊

依賴：cv2（OpenCV，已裝）
"""
from __future__ import annotations
import os
import time
from dataclasses import dataclass, field
from typing import Iterator, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image

from .image_sampler import ImageSampler, SamplerResult
from .phase_mapper import PhaseMapper, PhaseMapResult
from .image_memory_node import ImageMemoryStore, ImageMemoryNode


@dataclass
class VideoFrame:
    """單一影片幀的完整數據"""
    frame_idx: int          # 原始幀索引
    timestamp_sec: float    # 時間位置（秒）
    phase_result: PhaseMapResult
    sampler_result: SamplerResult
    memory_node: Optional[ImageMemoryNode] = None
    is_scene_change: bool = False


@dataclass
class VideoSampleResult:
    """影片採樣完整結果"""
    video_path: str
    total_frames: int       # 影片總幀數
    fps: float              # 原始幀率
    duration_sec: float     # 影片時長（秒）
    sampled_frames: List[VideoFrame]
    scene_changes: List[float]  # 場景切換時間點（秒）

    def summary(self) -> dict:
        return {
            "video": os.path.basename(self.video_path),
            "duration": f"{self.duration_sec:.1f}s",
            "fps": round(self.fps, 1),
            "total_frames": self.total_frames,
            "sampled": len(self.sampled_frames),
            "scene_changes": len(self.scene_changes),
            "scene_change_times": [round(t, 2) for t in self.scene_changes],
        }

    def get_frame_at(self, target_sec: float, tolerance: float = 1.0) -> Optional[VideoFrame]:
        """取最接近指定時間點的幀（用於「影片第X秒畫面」查詢）"""
        best = None
        best_diff = float("inf")
        for f in self.sampled_frames:
            diff = abs(f.timestamp_sec - target_sec)
            if diff < best_diff:
                best_diff = diff
                best = f
        if best and best_diff <= tolerance:
            return best
        return None


class VideoSampler:
    """影片逐幀採樣器

    Usage:
        sampler = VideoSampler(sample_fps=2.0)
        result = sampler.sample("demo.mp4", session_tag="video_session")
        print(result.summary())

        # 查詢第15秒畫面
        frame = result.get_frame_at(15.0)
        print(f"第15秒：R={frame.phase_result.R:.4f}")
    """

    def __init__(
        self,
        sample_fps: float = 2.0,          # 每秒抽幾幀
        scene_change_threshold: float = 0.08,  # R/S 差值超過此值 = 場景切換（主）
        edge_change_threshold: float = 0.05,   # edge_mean 跳變閾值（補充，用於高R場景）
        grid_cols: int = 8,
        grid_rows: int = 8,
        resize_to: Tuple[int, int] = (256, 256),
        mapping_mode: str = "combined",
    ):
        self.sample_fps = sample_fps
        self.scene_change_threshold = scene_change_threshold
        self.edge_change_threshold = edge_change_threshold
        self.resize_to = resize_to

        self._img_sampler = ImageSampler(grid_cols=grid_cols, grid_rows=grid_rows)
        self._phase_mapper = PhaseMapper(mode=mapping_mode, alpha=0.6, beta=0.4)

    def sample(
        self,
        video_path: str,
        session_tag: str = "video_default",
        store: Optional[ImageMemoryStore] = None,
        max_frames: Optional[int] = None,
        progress: bool = True,
    ) -> VideoSampleResult:
        """採樣影片

        Args:
            video_path:   影片路徑
            session_tag:  記憶樹 session 標識
            store:        ImageMemoryStore，None 則唔寫記憶樹
            max_frames:   最多採樣幀數（None = 全片）
            progress:     打印進度

        Returns:
            VideoSampleResult
        """
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            raise IOError(f"無法打開影片：{video_path}")

        fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        duration_sec = total_frames / fps

        # 計算抽樣間隔（幀數）
        frame_interval = max(1, int(fps / self.sample_fps))

        sampled: List[VideoFrame] = []
        scene_changes: List[float] = []
        prev_R, prev_S, prev_edge = None, None, None
        frame_idx = 0
        sampled_count = 0

        if progress:
            print(f"  影片：{os.path.basename(video_path)}")
            print(f"  時長：{duration_sec:.1f}s  FPS：{fps:.1f}  "
                  f"總幀：{total_frames}  抽樣間隔：每{frame_interval}幀")

        while True:
            ret, bgr_frame = cap.read()
            if not ret:
                break

            if frame_idx % frame_interval == 0:
                timestamp_sec = frame_idx / fps

                # BGR → RGB → PIL Image
                rgb = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2RGB)
                pil_img = Image.fromarray(rgb)

                # 走現有相位映射管線
                sr = self._img_sampler.sample(pil_img, resize_to=self.resize_to)
                pr = self._phase_mapper.map(sr)
                s_summary = sr.summary()

                # 場景切換檢測（雙訊號：R/S 跳變 OR edge_mean 跳變）
                cur_edge = s_summary["edge_mean"]
                is_scene = False
                if prev_R is not None:
                    rs_delta = ((pr.R - prev_R) ** 2 + (pr.S - prev_S) ** 2) ** 0.5
                    edge_delta = abs(cur_edge - prev_edge) if prev_edge is not None else 0.0
                    if rs_delta > self.scene_change_threshold or edge_delta > self.edge_change_threshold:
                        is_scene = True
                        scene_changes.append(timestamp_sec)
                prev_R, prev_S = pr.R, pr.S
                prev_edge = cur_edge

                # 存入記憶樹（如果提供）
                memory_node = None
                if store is not None:
                    label = f"vid_{timestamp_sec:.1f}s{'_scene' if is_scene else ''}"
                    memory_node = store.write(
                        pr, sr,
                        bbox=None,
                        user_label=label,
                    )
                    # 覆寫 timestamp 為影片時間（唔係 wall clock）
                    memory_node.timestamp = timestamp_sec

                vf = VideoFrame(
                    frame_idx=frame_idx,
                    timestamp_sec=timestamp_sec,
                    phase_result=pr,
                    sampler_result=sr,
                    memory_node=memory_node,
                    is_scene_change=is_scene,
                )
                sampled.append(vf)
                sampled_count += 1

                if progress and sampled_count % 10 == 0:
                    pct = timestamp_sec / duration_sec * 100 if duration_sec > 0 else 0
                    print(f"    進度 {pct:.0f}%  [{timestamp_sec:.1f}s]  "
                          f"R={pr.R:.3f}  S={pr.S:.3f}  edge={cur_edge:.3f}"
                          + ("  ⚡場景切換" if is_scene else ""))

                if max_frames and sampled_count >= max_frames:
                    break

            frame_idx += 1

        cap.release()

        if progress:
            print(f"  採樣完成：{sampled_count} 幀  場景切換：{len(scene_changes)} 次")

        return VideoSampleResult(
            video_path=video_path,
            total_frames=total_frames,
            fps=fps,
            duration_sec=duration_sec,
            sampled_frames=sampled,
            scene_changes=scene_changes,
        )

    def iter_frames(
        self,
        video_path: str,
        max_frames: Optional[int] = None,
    ) -> Iterator[Tuple[float, PhaseMapResult]]:
        """生成器模式：逐幀返回 (timestamp_sec, PhaseMapResult)

        適合大影片流式處理，唔需要全部載入記憶
        """
        cap = cv2.VideoCapture(video_path)
        fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        frame_interval = max(1, int(fps / self.sample_fps))
        frame_idx = 0
        yielded = 0

        while True:
            ret, bgr_frame = cap.read()
            if not ret:
                break
            if frame_idx % frame_interval == 0:
                ts = frame_idx / fps
                rgb = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2RGB)
                pil_img = Image.fromarray(rgb)
                sr = self._img_sampler.sample(pil_img, resize_to=self.resize_to)
                pr = self._phase_mapper.map(sr)
                yield ts, pr
                yielded += 1
                if max_frames and yielded >= max_frames:
                    break
            frame_idx += 1

        cap.release()

    @staticmethod
    def create_demo_video(
        output_path: str,
        duration_sec: float = 5.0,
        fps: int = 24,
        width: int = 320,
        height: int = 240,
    ) -> str:
        """生成示範影片（唔需要真實影片檔都可以跑測試）

        場景：
          0-2s：漸變（亮度由暗→亮）
          2-3s：棋盤格高邊緣（模擬場景切換）
          3-5s：噪聲（複雜視覺）
        """
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        out = cv2.VideoWriter(output_path, fourcc, fps, (width, height))

        total = int(duration_sec * fps)
        for i in range(total):
            t = i / fps
            frame = np.zeros((height, width, 3), dtype=np.uint8)

            if t < 2.0:
                # 漸變：亮度隨時間增加
                val = int(t / 2.0 * 255)
                frame[:, :] = val

            elif t < 3.0:
                # 棋盤格（高邊緣）
                cell = 20
                for y in range(height):
                    for x in range(width):
                        frame[y, x] = 255 if ((x // cell) + (y // cell)) % 2 == 0 else 0

            else:
                # 隨機噪聲
                frame = np.random.randint(0, 256, (height, width, 3), dtype=np.uint8)

            out.write(frame)

        out.release()
        return output_path
