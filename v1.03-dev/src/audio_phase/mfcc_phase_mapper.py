"""
mfcc_phase_mapper.py — 音頻特徵 → 振子相位場
=============================================
職責：
  AudioSampleResult → PhaseMapper → R/S/band_power → IntentClassifier

設計原則：
  - 複用現有 PhaseMapper（唔重複造輪子）
  - 音頻 band_power 直接注入相位場，與視覺/文字場同一套耦合機制
  - AudioMemoryStore：跨輪次音頻記憶（與 ImageMemoryStore 設計一致）

音頻相位映射邏輯：
  alpha（低頻基音）→ 低共振相位 → 對應靜態/記憶場景
  beta（中頻語音）→ 中等同步   → 對應主動控制場景
  gamma（高頻輔音）→ 高頻張力  → 對應緊急/告警場景
"""
from __future__ import annotations
import time
import hashlib
import json
from dataclasses import dataclass, field
from typing import List, Optional, Dict
import numpy as np

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from image_phase.phase_mapper import PhaseMapper, PhaseMapResult
from image_phase.multimodal_coupler import MultimodalCoupler, CoupledFieldState
from audio_phase.audio_sampler import AudioSampleResult


@dataclass
class AudioMemoryNode:
    """單條音頻記憶節點"""
    node_id:     str
    timestamp:   float
    duration_sec: float
    band_power:  Dict[str, float]
    R:           float
    S:           float
    intent:      str
    label:       str        # 人工標注標籤（指令名稱）
    rms:         float
    is_silent:   bool

    def to_dict(self) -> dict:
        return {
            "node_id":      self.node_id,
            "timestamp":    self.timestamp,
            "duration_sec": self.duration_sec,
            "band_power":   self.band_power,
            "R":            self.R,
            "S":            self.S,
            "intent":       self.intent,
            "label":        self.label,
            "rms":          self.rms,
            "is_silent":    self.is_silent,
        }


class AudioMemoryStore:
    """音頻記憶庫（與 ImageMemoryStore 接口一致）

    功能：
      write()         — 寫入一條音頻記憶
      read_recent()   — 讀取最近 N 條
      search_label()  — 按標籤查詢（如「停止傳送帶」）
      match_phase()   — 按相位相似度查詢（核心：唔靠文字，靠相位匹配）
    """

    def __init__(self, max_size: int = 500):
        self._store: List[AudioMemoryNode] = []
        self.max_size = max_size

    def write(self, node: AudioMemoryNode):
        self._store.append(node)
        if len(self._store) > self.max_size:
            self._store.pop(0)

    def read_recent(self, n: int = 5) -> List[AudioMemoryNode]:
        return self._store[-n:]

    def search_label(self, label: str) -> List[AudioMemoryNode]:
        return [n for n in self._store if label in n.label]

    def match_phase(
        self, R: float, S: float, band_power: dict, top_k: int = 3
    ) -> List[tuple]:
        """按相位相似度查最近 top_k 條記憶
        返回 [(node, similarity_score), ...]
        """
        if not self._store:
            return []

        results = []
        for node in self._store:
            # 相位距離：R/S + band_power 向量餘弦
            rs_sim = 1.0 - (abs(node.R - R) + abs(node.S - S)) / 2.0
            bp_vec_a = np.array([node.band_power.get(k, 0) for k in ["alpha","beta","gamma"]])
            bp_vec_b = np.array([band_power.get(k, 0) for k in ["alpha","beta","gamma"]])
            cos_sim  = float(np.dot(bp_vec_a, bp_vec_b) / (
                np.linalg.norm(bp_vec_a) * np.linalg.norm(bp_vec_b) + 1e-10
            ))
            score = 0.4 * rs_sim + 0.6 * cos_sim
            results.append((node, round(score, 4)))

        results.sort(key=lambda x: x[1], reverse=True)
        return results[:top_k]

    def describe_recent(self, n: int = 3) -> str:
        nodes = self.read_recent(n)
        if not nodes:
            return "（無音頻記憶）"
        parts = []
        for nd in nodes:
            dom = max(nd.band_power, key=nd.band_power.get)
            parts.append(f"{nd.label}(R={nd.R:.2f},{dom}帶主導)")
        return "、".join(parts)

    def __len__(self):
        return len(self._store)


class MFCCPhaseMapper:
    """音頻特徵 → 振子相位場 → 意圖決策

    完整鏈路：
      AudioSampleResult → band_power → PhaseMapper → CoupledPhase → IntentClassifier

    Usage:
        from audio_sampler import AudioSampler
        from mfcc_phase_mapper import MFCCPhaseMapper

        sampler = AudioSampler()
        mapper  = MFCCPhaseMapper()

        result  = sampler.sample_synthetic(freq_hz=220.0)
        phase   = mapper.map(result)

        print(phase.R, phase.S)
        print(phase.to_classify_kwargs())
    """

    def __init__(self, kappa: float = 0.3):
        """
        Args:
            kappa: 音頻場耦合強度（0=純文字，1=純音頻，0.3=文字主導）
        """
        self.kappa   = kappa
        self.mapper  = PhaseMapper()
        self.coupler = MultimodalCoupler(coupling_strength=kappa)
        self.memory  = AudioMemoryStore()

    def map(self, sample: AudioSampleResult) -> CoupledFieldState:
        """音頻特徵 → 耦合相位場（直接從 band_power 計算 R/S）"""
        bp = sample.band_power
        alpha = bp.get("alpha", 0.33)
        beta  = bp.get("beta",  0.33)
        gamma = bp.get("gamma", 0.34)

        # R：頻段平衡度（越平均越高同步）
        entropy = -(alpha * np.log(alpha + 1e-10) +
                    beta  * np.log(beta  + 1e-10) +
                    gamma * np.log(gamma + 1e-10)) / np.log(3)
        R = float(np.clip(0.3 + 0.7 * entropy, 0.0, 1.0))

        # S：語義張力（中頻 beta 主導時張力低，gamma 主導時張力高）
        S = float(np.clip(0.2 + 0.6 * gamma + 0.2 * (1 - beta), 0.0, 1.0))

        # 構造 n 個虛擬振子相位
        n_osc = 8
        phases = np.linspace(0, 2 * np.pi * R, n_osc)

        phase_result = PhaseMapResult(
            R=R, S=S,
            phases=phases,
            band_power=bp,
            mode="audio_direct",
            n_oscillators=n_osc,
        )
        coupled = self.coupler.couple(phase_result)
        return coupled

    def perceive(
        self,
        sample: AudioSampleResult,
        operator_text: str = "",
        label: str = "unknown",
    ) -> dict:
        """全鏈路：音頻 → 相位 → 意圖（與 FullPerceptionPipeline 接口一致）"""
        import time
        t0 = time.perf_counter()

        coupled = self.map(sample)
        kw      = coupled.to_classify_kwargs()

        # 引入文字分類器
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
        from intent_classifier import IntentClassifier
        clf    = IntentClassifier()
        result = clf.classify(
            text=operator_text,
            semantic_labels=[],
            **kw
        )
        ms = (time.perf_counter() - t0) * 1000

        # 寫入記憶樹
        node_id = hashlib.md5(f"{time.time()}{label}".encode()).hexdigest()[:8]
        node = AudioMemoryNode(
            node_id=node_id,
            timestamp=time.time(),
            duration_sec=sample.duration_sec,
            band_power=sample.band_power,
            R=round(coupled.R, 4),
            S=round(coupled.S, 4),
            intent=result.intent,
            label=label,
            rms=sample.rms,
            is_silent=sample.is_silent,
        )
        self.memory.write(node)

        return {
            "label":      label,
            "band_power": sample.band_power,
            "R":          round(coupled.R, 4),
            "S":          round(coupled.S, 4),
            "intent":     result.intent,
            "confidence": round(result.confidence, 4),
            "elapsed_ms": round(ms, 1),
            "is_silent":  sample.is_silent,
        }
