"""
image_memory_node.py — 圖像記憶節點（記憶樹圖像接口）
======================================================
職責：
  將每一幀截圖嘅相位場結果，以標準節點格式存入記憶樹，
  供後續「之前截嘅圖」「上一幅配置面板」等前文參照句檢索。

設計原則：
  - 唔改動現有記憶樹核心代碼
  - 唔改動 intent_classifier.py
  - 以「追加 JSON 日誌」方式模擬記憶樹寫入（PoC 階段）
  - 節點格式對齊文字記憶節點 schema，用相位簇做 key

節點 Schema：
  {
    "node_id":     "img_<timestamp>_<frame_idx>",
    "node_type":   "image_phase",
    "timestamp":   <unix float>,
    "session_tag": <str>,          # 對話 session 標識
    "phase_R":     <float>,        # order parameter
    "phase_S":     <float>,        # 語義張力
    "band_power":  {alpha, beta, gamma},
    "brightness_mean": <float>,
    "edge_mean":       <float>,
    "image_size":      "WxH",
    "bbox":            [x,y,w,h] or null,   # 截圖區域
    "user_label":      <str or null>,       # 可選人工標注
    "raw_feature_hash": <str>,              # 特徵摘要（用於近似去重）
  }

前文參照句觸發路徑（設計文檔，代碼留 TODO 接入真實記憶樹）：
  用戶說「剛才幅圖嘅參數」
  → intent_classifier → memory_read
  → session_search(node_type="image_phase", last_N=5)
  → 返回最近 N 幀嘅 phase_R/S/band_power
  → 融合回復
"""
from __future__ import annotations
import hashlib
import json
import os
import time
from dataclasses import asdict, dataclass, field
from typing import Dict, List, Optional, Tuple

from .phase_mapper import PhaseMapResult
from .image_sampler import SamplerResult


@dataclass
class ImageMemoryNode:
    """圖像記憶節點（對齊記憶樹 schema）"""
    node_id: str
    node_type: str = "image_phase"
    timestamp: float = field(default_factory=time.time)
    session_tag: str = "default"

    # 相位場核心特徵
    phase_R: float = 0.0
    phase_S: float = 0.0
    band_power: Dict[str, float] = field(default_factory=lambda: {"alpha": 0.33, "beta": 0.33, "gamma": 0.34})

    # 圖像採樣摘要
    brightness_mean: float = 0.0
    edge_mean: float = 0.0
    image_size: str = "0x0"
    bbox: Optional[List[int]] = None

    # 可選標注
    user_label: Optional[str] = None
    raw_feature_hash: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


class ImageMemoryStore:
    """圖像記憶存儲（PoC：JSON 日誌，後期接入真實記憶樹）

    Usage:
        store = ImageMemoryStore(session_tag="demo_session")
        node = store.write(phase_result, sampler_result, bbox=None)
        recent = store.read_recent(n=5)
        matched = store.search_similar(query_R=0.9, query_S=0.1, top_k=3)
    """

    def __init__(
        self,
        store_path: str = None,
        session_tag: str = "default",
        max_nodes: int = 200,
    ):
        if store_path is None:
            store_path = os.path.join(
                os.path.dirname(__file__), "..", "..", "test", "image_poc",
                "demo_assets", "image_memory_store.json"
            )
        self.store_path = os.path.abspath(store_path)
        self.session_tag = session_tag
        self.max_nodes = max_nodes
        self._nodes: List[ImageMemoryNode] = []
        self._load()

    # ── 寫入 ──

    def write(
        self,
        phase_result: PhaseMapResult,
        sampler_result: SamplerResult,
        bbox: Optional[Tuple[int, int, int, int]] = None,
        user_label: Optional[str] = None,
    ) -> ImageMemoryNode:
        """將一幀截圖嘅相位結果寫入記憶樹

        Returns:
            ImageMemoryNode（已持久化）
        """
        ts = time.time()
        frame_idx = len(self._nodes)
        node_id = f"img_{int(ts)}_{frame_idx:04d}"

        s = sampler_result.summary()
        feature_hash = self._hash_features(phase_result.R, phase_result.S)

        node = ImageMemoryNode(
            node_id=node_id,
            session_tag=self.session_tag,
            timestamp=ts,
            phase_R=round(phase_result.R, 4),
            phase_S=round(phase_result.S, 4),
            band_power={k: round(v, 4) for k, v in phase_result.band_power.items()},
            brightness_mean=round(s["brightness_mean"], 4),
            edge_mean=round(s["edge_mean"], 4),
            image_size=s["image_size"],
            bbox=list(bbox) if bbox else None,
            user_label=user_label,
            raw_feature_hash=feature_hash,
        )

        self._nodes.append(node)

        # 超出上限時，丟棄最舊節點
        if len(self._nodes) > self.max_nodes:
            self._nodes = self._nodes[-self.max_nodes:]

        self._save()
        return node

    # ── 讀取 ──

    def read_recent(self, n: int = 5) -> List[ImageMemoryNode]:
        """返回最近 N 幀（按時間降序）"""
        return list(reversed(self._nodes[-n:]))

    def search_similar(
        self,
        query_R: float,
        query_S: float,
        top_k: int = 3,
        session_tag: Optional[str] = None,
    ) -> List[Tuple[float, ImageMemoryNode]]:
        """近似相位相似度檢索

        距離 = sqrt((R1-R2)² + (S1-S2)²)
        Returns:
            List of (distance, node) sorted by distance asc
        """
        pool = self._nodes
        if session_tag:
            pool = [n for n in pool if n.session_tag == session_tag]

        scored = []
        for node in pool:
            dist = ((node.phase_R - query_R) ** 2 + (node.phase_S - query_S) ** 2) ** 0.5
            scored.append((dist, node))

        scored.sort(key=lambda x: x[0])
        return scored[:top_k]

    def describe_recent(self, n: int = 3) -> str:
        """生成最近 N 幀嘅自然語言摘要（供 intent_classifier 回覆拼接用）

        Example output:
            「最近3幀截圖：
              #1 [2秒前] 亮度=0.91 邊緣=0.11 R=0.97（高同步，畫面穩定）
              #2 [5秒前] 亮度=0.45 邊緣=0.23 R=0.72（中等同步，有明顯邊緣變化）
              #3 [8秒前] 亮度=0.30 邊緣=0.40 R=0.45（低同步，視覺散亂）」
        """
        recent = self.read_recent(n)
        if not recent:
            return "（記憶樹無圖像記錄）"

        now = time.time()
        lines = [f"最近{len(recent)}幀截圖："]
        for i, node in enumerate(recent):
            age = int(now - node.timestamp)
            age_str = f"{age}秒前" if age < 60 else f"{age//60}分前"
            sync_desc = (
                "高同步，畫面集中" if node.phase_R >= 0.8 else
                "中等同步，有語義分散" if node.phase_R >= 0.5 else
                "低同步，視覺散亂"
            )
            label = f"[{node.user_label}] " if node.user_label else ""
            lines.append(
                f"  #{i+1} [{age_str}] {label}"
                f"亮度={node.brightness_mean:.2f} 邊緣={node.edge_mean:.2f} "
                f"R={node.phase_R:.3f}（{sync_desc}）"
            )
        return "\n".join(lines)

    def clear_session(self, session_tag: Optional[str] = None):
        """清除指定 session 的圖像記憶"""
        tag = session_tag or self.session_tag
        self._nodes = [n for n in self._nodes if n.session_tag != tag]
        self._save()

    # ── 持久化 ──

    def _save(self):
        os.makedirs(os.path.dirname(self.store_path), exist_ok=True)
        data = [n.to_dict() for n in self._nodes]
        with open(self.store_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def _load(self):
        if not os.path.exists(self.store_path):
            self._nodes = []
            return
        try:
            with open(self.store_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self._nodes = [ImageMemoryNode(**d) for d in data]
        except Exception:
            self._nodes = []

    @staticmethod
    def _hash_features(R: float, S: float) -> str:
        raw = f"{R:.3f}:{S:.3f}"
        return hashlib.md5(raw.encode()).hexdigest()[:8]
