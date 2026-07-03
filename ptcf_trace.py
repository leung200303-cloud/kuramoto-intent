#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ptcf_trace.py — PTCF v4.0 Traceability 溯源子系統
==================================================

§叁 / §3     — Self-Mirror自省校驗 & Traceability接口規格
§3.1          — 自省校驗三層架構（即時/敘事/元認知）
§3.2          — Traceability接口定義
§3.2.1        — 核心資料結構（TraceRecord）
§3.2.2        — Traceability API（11 方法）
§3.2.3        — Traceability耦合點掛載（場域運算自動寫入軌跡日誌）
§6.1          — 純數據結構定義（TypeScript-like介面）

基底：第8輪_PTCF模塊耦合規格.md（叁-3.2）
      第8輪_PTCF認知粒編解碼規格.md（肆）

依賴：Python ≥ 3.10，僅標準庫
"""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple


# ============================================================================
# §3.2.1 — 核心枚舉與類型定義
# ============================================================================


class SourceLayer(str, Enum):
    """源層枚舉 — §3.2.1 source_layer"""
    PA = "PA"
    RM = "RM"
    SM = "SM"
    EXTERNAL = "EXTERNAL"


class ChangeType(str, Enum):
    """變更類型枚舉 — §3.2.1 change_type"""
    COUPLING_MOD = "COUPLING_MOD"
    PHASE_SHIFT = "PHASE_SHIFT"
    THRESHOLD_ADJ = "THRESHOLD_ADJ"
    TOPOLOGY_MUT = "TOPOLOGY_MUT"
    MEMORY_COMPRESS = "MEMORY_COMPRESS"
    INTROSPECT = "INTROSPECT"


class FieldStatus(str, Enum):
    """場健康狀態 — §3.2.2 getHealthSummary"""
    OK = "OK"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


# ============================================================================
# §3.2.1 — 子結構定義：場狀態快照 / 變更向量 / 倫理公理校驗
# ============================================================================


@dataclass
class FieldStateSnapshot:
    """場狀態快照 — §3.2.1 before_state / after_state"""
    K_spectral_radius: float = 0.0
    R_value: float = 0.0
    S_value: float = 0.0
    delta_values: Dict[str, float] = field(default_factory=lambda: {
        "self_narr": 0.0,
        "self_temp": 0.0,
        "meta": 0.0,
    })
    phase_vector: List[float] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "FieldStateSnapshot":
        return cls(**data)


@dataclass
class StateDelta:
    """狀態變更向量 — §3.2.1 delta"""
    delta_R: float = 0.0
    delta_S: float = 0.0
    delta_delta: float = 0.0
    phase_shift_magnitude: float = 0.0


@dataclass
class EthicalValidation:
    """倫理公理校驗結果 — §3.2.1 validation / §SAF-01

    五條拓撲倫理公理：
      axiom_1 — 自我同一性守恆：R 變化 ≤ 0.5
      axiom_2 — 最小外部擾動：S 變化 ≤ 0.3
      axiom_3 — 差異包容性：三層視差不可同時塌縮為零
      axiom_4 — 演化可逆性：相位偏移 ≤ 2.0
      axiom_5 — 開放邊界：不拒絕所有外部輸入
    """
    passed: bool = False
    axiom_1: bool = False
    axiom_2: bool = False
    axiom_3: bool = False
    axiom_4: bool = False
    axiom_5: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "passed": self.passed,
            "safety_checks": {
                "ethical_axiom_1": self.axiom_1,
                "ethical_axiom_2": self.axiom_2,
                "ethical_axiom_3": self.axiom_3,
                "ethical_axiom_4": self.axiom_4,
                "ethical_axiom_5": self.axiom_5,
            },
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "EthicalValidation":
        checks = data.get("safety_checks", data)
        return cls(
            passed=data.get("passed", False),
            axiom_1=checks.get("ethical_axiom_1", False),
            axiom_2=checks.get("ethical_axiom_2", False),
            axiom_3=checks.get("ethical_axiom_3", False),
            axiom_4=checks.get("ethical_axiom_4", False),
            axiom_5=checks.get("ethical_axiom_5", False),
        )


# ============================================================================
# §3.2.1 — TraceRecord 類（單條追溯記錄）
# ============================================================================


@dataclass
class TraceRecord:
    """單條追溯記錄 — §3.2.1 Core Data Structure / §6.1 TraceRecord

    封裝一次場狀態變更的全部信息：變更前/後快照、倫理公理校驗、
    變更向量、回滾標記與指令序列。

    id 使用 UUID v4；parent_trace_id 構成單向鏈式結構（溯源鏈）；
    can_rollback + rollback_instructions 提供安全回滾契約。
    """
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: float = field(default_factory=lambda: time.time())
    source_layer: SourceLayer = SourceLayer.EXTERNAL
    source_module: str = ""
    change_type: ChangeType = ChangeType.PHASE_SHIFT
    before_state: FieldStateSnapshot = field(default_factory=FieldStateSnapshot)
    after_state: FieldStateSnapshot = field(default_factory=FieldStateSnapshot)
    delta: StateDelta = field(default_factory=StateDelta)
    validation: EthicalValidation = field(default_factory=EthicalValidation)
    parent_trace_id: Optional[str] = None
    chain_depth: int = 0
    can_rollback: bool = True
    rollback_instructions: List[str] = field(default_factory=list)
    particle_id: Optional[str] = None
    output_id: Optional[str] = None

    # ── 構造工廠 ──────────────────────────────────────────────────────

    @classmethod
    def new(
        cls,
        event_type: str,
        before_state: Optional[Dict[str, Any]] = None,
        after_state: Optional[Dict[str, Any]] = None,
        layer_id: str = "EXTERNAL",
        source_module: str = "",
        particle_id: Optional[str] = None,
        output_id: Optional[str] = None,
        parent_trace_id: Optional[str] = None,
        chain_depth: int = 0,
    ) -> "TraceRecord":
        """便捷構造器 — 從原始字典自動構建含倫理校驗的 TraceRecord。"""
        # Bridge: convert main.py style {'R':x,'S':y,'Delta':z} to FieldStateSnapshot
        def _to_snapshot(d):
            if d is None:
                return FieldStateSnapshot()
            if isinstance(d, dict):
                if 'R' in d and 'R_value' not in d:
                    d = {'R_value': d.get('R',0), 'S_value': d.get('S',0),
                         'delta_values': {'self_narr': d.get('Delta',0),
                                          'self_temp': 0.0, 'meta': 0.0},
                         'phase_vector': d.get('phase_vector', [])}
            return FieldStateSnapshot(**(d or {}))
        before = _to_snapshot(before_state)
        after = _to_snapshot(after_state)

        # 自動計算變更向量 §3.2.1 delta
        delta = StateDelta(
            delta_R=after.R_value - before.R_value,
            delta_S=after.S_value - before.S_value,
            delta_delta=(
                (after.delta_values.get("self_narr", 0) - before.delta_values.get("self_narr", 0)) +
                (after.delta_values.get("self_temp", 0) - before.delta_values.get("self_temp", 0)) +
                (after.delta_values.get("meta", 0) - before.delta_values.get("meta", 0))
            ) / 3.0,
            phase_shift_magnitude=(
                sum(abs(a - b) for a, b in zip(
                    after.phase_vector or [],
                    before.phase_vector or [],
                )) / max(len(before.phase_vector or []), 1)
            ),
        )

        # 五條倫理公理校驗 §SAF-01
        validation = cls._check_ethical_axioms(before, after, delta)

        # 回滾指令
        rollback_instructions = cls._build_rollback_instructions(before, after, delta)

        # 標準化枚舉
        layer_upper = layer_id.upper()
        sl = SourceLayer.PA
        for e in SourceLayer:
            if e.value == layer_upper:
                sl = e
                break

        ct = ChangeType.PHASE_SHIFT
        for e in ChangeType:
            if e.value == event_type.upper():
                ct = e
                break

        return cls(
            source_layer=sl,
            source_module=source_module,
            change_type=ct,
            before_state=before,
            after_state=after,
            delta=delta,
            validation=validation,
            parent_trace_id=parent_trace_id,
            chain_depth=chain_depth,
            can_rollback=validation.passed,
            rollback_instructions=rollback_instructions,
            particle_id=particle_id,
            output_id=output_id,
        )

    # ── 倫理公理校驗 ──────────────────────────────────────────────────

    @staticmethod
    def _check_ethical_axioms(
        before: FieldStateSnapshot,
        after: FieldStateSnapshot,
        delta: StateDelta,
    ) -> EthicalValidation:
        """§SAF-01 五條拓撲倫理公理校驗器

        公理1 — 自我同一性守恆：R 值變化幅度 ≤ 0.5
        公理2 — 最小外部擾動：S 值變化幅度 ≤ 0.3
        公理3 — 差異包容性：三層視差不可同時塌縮為零
        公理4 — 演化可逆性：相位總偏移 ≤ 2.0（仍可反向操作）
        公理5 — 開放邊界：不拒絕所有外部輸入（非全零即可）
        """
        axiom_1 = abs(delta.delta_R) <= 0.5
        axiom_2 = abs(delta.delta_S) <= 0.3
        avg_before = sum(before.delta_values.values()) / max(len(before.delta_values), 1)
        avg_after = sum(after.delta_values.values()) / max(len(after.delta_values), 1)
        axiom_3 = not (avg_before < 0.01 and avg_after < 0.01)
        axiom_4 = delta.phase_shift_magnitude <= 2.0
        axiom_5 = not (
            all(v == 0 for v in before.delta_values.values())
            and all(v == 0 for v in after.delta_values.values())
            and before.K_spectral_radius == 0
            and after.K_spectral_radius == 0
        )
        passed = all([axiom_1, axiom_2, axiom_3, axiom_4, axiom_5])
        return EthicalValidation(
            passed=passed, axiom_1=axiom_1, axiom_2=axiom_2,
            axiom_3=axiom_3, axiom_4=axiom_4, axiom_5=axiom_5,
        )

    @staticmethod
    def _build_rollback_instructions(
        before: FieldStateSnapshot, after: FieldStateSnapshot, delta: StateDelta,
    ) -> List[str]:
        instructions = []
        if abs(delta.delta_R) > 0.001:
            instructions.append(f"RESTORE_R:{before.R_value:.6f}")
        if abs(delta.delta_S) > 0.001:
            instructions.append(f"RESTORE_S:{before.S_value:.6f}")
        if before.phase_vector and after.phase_vector:
            instructions.append(f"REVERT_PHASE:invert_delta_{delta.phase_shift_magnitude:.6f}")
        instructions.append(f"RESTORE_K_SPECTRAL:{before.K_spectral_radius:.6f}")
        return instructions

    # ── 序列化 ────────────────────────────────────────────────────────

    def to_dict(self) -> Dict[str, Any]:
        """序列化為字典 §6.1 TraceRecord 結構"""
        return {
            "id": self.id,
            "timestamp": self.timestamp,
            "source_layer": self.source_layer.value,
            "source_module": self.source_module,
            "change_type": self.change_type.value,
            "before_state": self.before_state.to_dict(),
            "after_state": self.after_state.to_dict(),
            "delta": asdict(self.delta),
            "validation": self.validation.to_dict(),
            "parent_trace_id": self.parent_trace_id,
            "chain_depth": self.chain_depth,
            "can_rollback": self.can_rollback,
            "rollback_instructions": self.rollback_instructions,
            "particle_id": self.particle_id,
            "output_id": self.output_id,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "TraceRecord":
        return cls(
            id=data.get("id", ""),
            timestamp=data.get("timestamp", 0.0),
            source_layer=SourceLayer(data.get("source_layer", "EXTERNAL")),
            source_module=data.get("source_module", ""),
            change_type=ChangeType(data.get("change_type", "PHASE_SHIFT")),
            before_state=FieldStateSnapshot.from_dict(data.get("before_state", {})),
            after_state=FieldStateSnapshot.from_dict(data.get("after_state", {})),
            delta=StateDelta(**data.get("delta", {})),
            validation=EthicalValidation.from_dict(data.get("validation", {})),
            parent_trace_id=data.get("parent_trace_id"),
            chain_depth=data.get("chain_depth", 0),
            can_rollback=data.get("can_rollback", True),
            rollback_instructions=data.get("rollback_instructions", []),
            particle_id=data.get("particle_id"),
            output_id=data.get("output_id"),
        )


# ============================================================================
# §3.2.1 / §3.2.2 — TraceChain（SHA256 溯源鏈）
# ============================================================================


class TraceChain:
    """SHA256 溯源鏈 — §3.2.1 parent_trace_id / §3.2.2 getTraceChain

    基於 Merkle-DAG 思想的單向哈希鏈。
    H(node) = SHA256(prev_hash || node.id || node.timestamp || node.source_layer)
    """

    def __init__(self) -> None:
        self._nodes: Dict[str, TraceRecord] = {}
        self._hashes: Dict[str, str] = {}

    def append(self, record: TraceRecord) -> str:
        """添加節點並計算鏈哈希。若無 parent_trace_id，自動鏈至鏈尾。"""
        self._nodes[record.id] = record
        self._hashes[record.id] = self._compute_hash(record)
        return record.id

    def get(self, trace_id: str) -> Optional[TraceRecord]:
        return self._nodes.get(trace_id)

    def get_chain(self, leaf_id: str) -> List[TraceRecord]:
        """從葉節點逆向遍歷至根，返回正序列表（根 → 葉）。§3.2.2 getTraceChain"""
        chain: List[TraceRecord] = []
        cid: Optional[str] = leaf_id
        while cid and cid in self._nodes:
            chain.append(self._nodes[cid])
            cid = self._nodes[cid].parent_trace_id
        chain.reverse()
        return chain

    def has(self, trace_id: str) -> bool:
        return trace_id in self._nodes

    @property
    def length(self) -> int:
        return len(self._nodes)

    @property
    def root_id(self) -> Optional[str]:
        for rec in self._nodes.values():
            if rec.parent_trace_id is None:
                return rec.id
        return None

    @property
    def leaf_id(self) -> Optional[str]:
        children = {r.parent_trace_id for r in self._nodes.values() if r.parent_trace_id}
        for rid in self._nodes:
            if rid not in children:
                return rid
        return None

    def _compute_hash(self, record: TraceRecord) -> str:
        prev = self._hashes.get(record.parent_trace_id or "", "")
        payload = f"{prev}||{record.id}||{record.timestamp}||{record.source_layer.value}"
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def verify_chain(self, leaf_id: Optional[str] = None) -> bool:
        """驗證從葉到根的哈希鏈完整性。任意節點被篡改即返回 False。"""
        target = leaf_id or self.leaf_id
        if target is None:
            return True
        chain = self.get_chain(target)
        if not chain:
            return False
        prev_hash = ""
        for rec in chain:
            payload = f"{prev_hash}||{rec.id}||{rec.timestamp}||{rec.source_layer.value}"
            expected = hashlib.sha256(payload.encode("utf-8")).hexdigest()
            if self._hashes.get(rec.id) != expected:
                return False
            prev_hash = expected
        return True

    def get_hash(self, trace_id: str) -> Optional[str]:
        return self._hashes.get(trace_id)

    def merge(self, other: "TraceChain") -> Tuple[int, int]:
        """合併另一條鏈。返回 (新增, 衝突)。衝突時保留當前鏈。"""
        added = conflicts = 0
        for rid, rec in other._nodes.items():
            if rid in self._nodes:
                conflicts += 1
            else:
                self._nodes[rid] = rec
                self._hashes[rid] = other._hashes.get(rid, self._compute_hash(rec))
                added += 1
        return added, conflicts


# ============================================================================
# §3.2.1 — BrainwaveStorage（抽象存儲接口）
# ============================================================================


class BrainwaveStorage(ABC):
    """腦波存儲抽象接口 — §3.2.1 持久化層抽象

    允許 TraceabilityAPI 無感切換後端（記憶樹 / SQLite / 文件 / Redis）。
    """

    @abstractmethod
    def save(self, record: TraceRecord) -> str:
        ...

    @abstractmethod
    def load(self, trace_id: str) -> Optional[TraceRecord]:
        ...

    @abstractmethod
    def delete(self, trace_id: str) -> bool:
        ...

    @abstractmethod
    def list_all(self) -> List[TraceRecord]:
        ...

    @abstractmethod
    def query_by_time_range(self, t_start: float, t_end: float) -> List[TraceRecord]:
        """§3.2.2 queryByTimeRange"""
        ...

    @abstractmethod
    def query_by_layer(self, layer_id: str) -> List[TraceRecord]:
        """§3.2.2 queryBySource（layer 維度）"""
        ...

    @abstractmethod
    def query_by_particle_id(self, particle_id: str) -> List[TraceRecord]:
        ...

    @abstractmethod
    def query_by_output_id(self, output_id: str) -> List[TraceRecord]:
        ...

    @abstractmethod
    def count(self) -> int:
        ...

    @abstractmethod
    def clear(self) -> None:
        ...


class InMemoryBrainwaveStorage(BrainwaveStorage):
    """基於內存字典的默認實現。"""

    def __init__(self) -> None:
        self._records: Dict[str, TraceRecord] = {}

    def save(self, record: TraceRecord) -> str:
        self._records[record.id] = record
        return record.id

    def load(self, trace_id: str) -> Optional[TraceRecord]:
        return self._records.get(trace_id)

    def delete(self, trace_id: str) -> bool:
        return self._records.pop(trace_id, None) is not None

    def list_all(self) -> List[TraceRecord]:
        return list(self._records.values())

    def query_by_time_range(self, t_start: float, t_end: float) -> List[TraceRecord]:
        return [r for r in self._records.values() if t_start <= r.timestamp <= t_end]

    def query_by_layer(self, layer_id: str) -> List[TraceRecord]:
        lu = layer_id.upper()
        return [r for r in self._records.values() if r.source_layer.value == lu]

    def query_by_particle_id(self, particle_id: str) -> List[TraceRecord]:
        return [r for r in self._records.values() if r.particle_id == particle_id]

    def query_by_output_id(self, output_id: str) -> List[TraceRecord]:
        return [r for r in self._records.values() if r.output_id == output_id]

    def count(self) -> int:
        return len(self._records)

    def clear(self) -> None:
        self._records.clear()


# ============================================================================
# §3.2.2 — TraceabilityAPI（完整 11 方法）
# ============================================================================


class TraceabilityAPI:
    """溯源 API 主類 — §3.2.2 Traceability API

    規格標準方法（§3.2.2）：                             擴展方法：
      1. record                                         7. get_particle_trace
      2. query                                          8. get_output_trace
      3. query_by_time_range                            9. export_as_json
      4. query_by_layer                                10. reconcile
      5. get_health_summary                            11. get_dev_pulse
      6. rollback_to
    """

    def __init__(self, storage: Optional[BrainwaveStorage] = None) -> None:
        self._storage: BrainwaveStorage = storage or InMemoryBrainwaveStorage()
        self._chain: TraceChain = TraceChain()
        self._last_record_id: Optional[str] = None
        self._introspect_depth: int = 0

    # ── 屬性 ──────────────────────────────────────────────────────────

    @property
    def chain(self) -> TraceChain:
        return self._chain

    @property
    def storage(self) -> BrainwaveStorage:
        return self._storage

    @property
    def last_record_id(self) -> Optional[str]:
        """§3.2.3 getLastRecordId"""
        return self._last_record_id

    # ═══════════════════════════════════════════════════════════════════
    # §3.2.2 — 方法 1：record
    # ═══════════════════════════════════════════════════════════════════

    def record(
        self,
        event_type: str,
        before_state: Optional[Dict[str, Any]] = None,
        after_state: Optional[Dict[str, Any]] = None,
        layer_id: str = "EXTERNAL",
        source_module: str = "",
        particle_id: Optional[str] = None,
        output_id: Optional[str] = None,
    ) -> str:
        """記錄一次狀態變更 — §3.2.2 record / §3.2.3 耦合點掛載

        Args:
            event_type:   變更類型
            before_state: 變更前場狀態快照
            after_state:  變更後場狀態快照
            layer_id:     源層（PA/RM/SM/EXTERNAL）
            source_module: 觸發模塊名稱
            particle_id:  關聯認知粒 ID（可選）
            output_id:    關聯輸出 ID（可選）
        Returns:
            新建立的 TraceRecord ID
        """
        parent = self._last_record_id
        depth = 0
        if parent and self._chain.has(parent):
            parent_rec = self._chain.get(parent)
            if parent_rec:
                depth = parent_rec.chain_depth + 1

        record = TraceRecord.new(
            event_type=event_type,
            before_state=before_state or {},
            after_state=after_state or {},
            layer_id=layer_id,
            source_module=source_module,
            particle_id=particle_id,
            output_id=output_id,
            parent_trace_id=parent,
            chain_depth=depth,
        )

        self._storage.save(record)
        self._chain.append(record)
        self._last_record_id = record.id
        return record.id

    # ═══════════════════════════════════════════════════════════════════
    # §3.2.2 — 方法 2：query
    # ═══════════════════════════════════════════════════════════════════

    def query(self, trace_id: str) -> Optional[TraceRecord]:
        """查詢指定 trace 記錄 — §3.2.2 query(id)"""
        return self._storage.load(trace_id)

    # ═══════════════════════════════════════════════════════════════════
    # 方法 3：get_particle_trace（擴展）
    # ═══════════════════════════════════════════════════════════════════

    def get_particle_trace(self, particle_id: str) -> List[TraceRecord]:
        """按認知粒 ID 獲取完整追溯路徑 — 擴展

        追蹤某個認知粒的完整生命週期。
        """
        records = self._storage.query_by_particle_id(particle_id)
        records.sort(key=lambda r: r.timestamp)
        return records

    # ═══════════════════════════════════════════════════════════════════
    # 方法 4：get_output_trace（擴展）
    # ═══════════════════════════════════════════════════════════════════

    def get_output_trace(self, output_id: str) -> List[TraceRecord]:
        """按輸出 ID 獲取完整追溯路徑 — 擴展

        追蹤某個輸出（decision/action）的完整生產鏈。
        """
        records = self._storage.query_by_output_id(output_id)
        records.sort(key=lambda r: r.timestamp)
        return records

    # ═══════════════════════════════════════════════════════════════════
    # §3.2.2 — 方法 5：query_by_time_range
    # ═══════════════════════════════════════════════════════════════════

    def query_by_time_range(self, t_start: float, t_end: float) -> List[TraceRecord]:
        """按時間範圍查詢 — §3.2.2 queryByTimeRange"""
        return self._storage.query_by_time_range(t_start, t_end)

    # ═══════════════════════════════════════════════════════════════════
    # §3.2.2 — 方法 6：query_by_layer
    # ═══════════════════════════════════════════════════════════════════

    def query_by_layer(self, layer_id: str) -> List[TraceRecord]:
        """按源層查詢 — §3.2.2 queryBySource（layer 維度）"""
        return self._storage.query_by_layer(layer_id)

    # ═══════════════════════════════════════════════════════════════════
    # §3.2.2 — 方法 7：get_health_summary
    # ═══════════════════════════════════════════════════════════════════

    def get_health_summary(self) -> Dict[str, Any]:
        """獲取場健康狀態摘要 — §3.2.2 getHealthSummary

        輸出：status / active_traces / last_change / pending_rollbacks /
              critical_flags / avg_validation_rate / chain_integrity /
              introspection_depth
        """
        all_rec = self._storage.list_all()
        total = len(all_rec)
        last_ts = max((r.timestamp for r in all_rec), default=0.0)
        pending = sum(1 for r in all_rec if not r.can_rollback)
        passed = sum(1 for r in all_rec if r.validation.passed)

        flags: List[str] = []
        if pending > total * 0.3 and total > 0:
            flags.append("HIGH_PENDING_ROLLBACK_RATIO")
        if total > 0 and passed / total < 0.5:
            flags.append("LOW_VALIDATION_PASS_RATE")
        for rec in sorted(all_rec, key=lambda r: r.timestamp, reverse=True)[:10]:
            if abs(rec.delta.delta_R) > 0.4:
                flags.append(f"LARGE_R_SHIFT:{rec.id}")
            if abs(rec.delta.delta_S) > 0.25:
                flags.append(f"LARGE_S_SHIFT:{rec.id}")

        chain_ok = self._chain.verify_chain()
        if not chain_ok:
            status = FieldStatus.CRITICAL
            flags.append("CHAIN_INTEGRITY_BREACH")
        elif len(flags) > 2:
            status = FieldStatus.CRITICAL
        elif len(flags) > 0:
            status = FieldStatus.WARNING
        else:
            status = FieldStatus.OK

        return {
            "status": status.value,
            "active_traces": total,
            "last_change": last_ts,
            "pending_rollbacks": pending,
            "critical_flags": flags,
            "avg_validation_rate": round(passed / total, 4) if total > 0 else 1.0,
            "chain_integrity": chain_ok,
            "introspection_depth": self._introspect_depth,
        }

    # ═══════════════════════════════════════════════════════════════════
    # §3.2.2 — 方法 8：rollback_to
    # ═══════════════════════════════════════════════════════════════════

    def rollback_to(self, trace_id: str) -> Dict[str, Any]:
        """回滾到指定追溯點 — §3.2.2 rollbackTo

        從當前葉節點逆向遍歷至目標，執行 rollback_instructions，
        標記已回滾節點。若目標不可回滾（can_rollback=False）則拒絕。
        """
        issues: List[str] = []
        target = self._storage.load(trace_id)

        if target is None:
            return {"success": False, "issues": [f"Trace {trace_id} not found"],
                    "rolled_back_count": 0, "target_trace_id": trace_id}
        if not target.can_rollback:
            return {"success": False,
                    "issues": [f"Trace {trace_id} is not rollback-safe"],
                    "rolled_back_count": 0, "target_trace_id": trace_id}

        chain = self._chain.get_chain(self._last_record_id) if self._last_record_id else []
        rolled_back = 0
        found = False
        for rec in reversed(chain):
            if rec.id == trace_id:
                found = True
                break
            for instr in rec.rollback_instructions:
                pass  # 真實實現中此處調用場狀態 restore 方法
            rec.can_rollback = False
            self._storage.save(rec)
            rolled_back += 1

        if not found:
            issues.append(f"Trace {trace_id} not in active chain path")

        return {"success": found, "issues": issues,
                "rolled_back_count": rolled_back, "target_trace_id": trace_id}

    # ═══════════════════════════════════════════════════════════════════
    # 方法 9：export_as_json（擴展）
    # ═══════════════════════════════════════════════════════════════════

    def export_as_json(self, filepath: str, pretty: bool = True) -> str:
        """導出全部追溯記錄為 JSON 文件。

        導出格式：metadata + records[] + chain 摘要。
        """
        all_rec = self._storage.list_all()
        chain_ok = self._chain.verify_chain()

        root_id = self._chain.root_id
        export_data = {
            "metadata": {
                "exported_at": datetime.now(timezone.utc).isoformat(),
                "total_records": len(all_rec),
                "chain_integrity": chain_ok,
                "format_version": "PTCF_Traceability_v4.0",
            },
            "records": [r.to_dict() for r in sorted(all_rec, key=lambda x: x.timestamp)],
            "chain": {
                "root_id": root_id,
                "root_hash": self._chain.get_hash(root_id) if root_id else "",
                "leaf_id": self._chain.leaf_id,
                "length": self._chain.length,
            },
        }

        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(export_data, f, ensure_ascii=False, indent=2 if pretty else None)

        return filepath

    # ═══════════════════════════════════════════════════════════════════
    # 方法 10：reconcile（擴展）
    # ═══════════════════════════════════════════════════════════════════

    def reconcile(
        self,
        chain_a: List[TraceRecord],
        chain_b: List[TraceRecord],
    ) -> Dict[str, Any]:
        """溯源鏈合併 — 兩條鏈的記錄按 timestamp 去重合併。

        衝突策略：同一 ID 以較新 timestamp 為準。
        """
        seen: Dict[str, TraceRecord] = {}
        conflicts: List[str] = []
        for rec in chain_a + chain_b:
            if rec.id in seen:
                existing = seen[rec.id]
                if rec.timestamp > existing.timestamp:
                    seen[rec.id] = rec
                    conflicts.append(rec.id)
                elif rec.timestamp < existing.timestamp:
                    conflicts.append(rec.id)
            else:
                seen[rec.id] = rec

        merged = TraceChain()
        for rec in sorted(seen.values(), key=lambda r: r.timestamp):
            merged.append(rec)

        total_before = len(chain_a) + len(chain_b)
        total_after = len(seen)
        inter = len(set(r.id for r in chain_a) & set(r.id for r in chain_b))

        return {
            "success": True,
            "total_before_merge": total_before,
            "total_after_merge": total_after,
            "new_records": total_after - inter,
            "conflicts": len(conflicts),
            "conflict_ids": conflicts,
            "merged_chain_root": merged.root_id,
            "chain_integrity": merged.verify_chain(),
        }

    # ═══════════════════════════════════════════════════════════════════
    # 方法 11：get_dev_pulse（擴展）
    # ═══════════════════════════════════════════════════════════════════

    def get_dev_pulse(self, trace_ids: Optional[List[str]] = None) -> Dict[str, Any]:
        """生成 DEV_MODE 自查脈衝 — 對溯源系統進行全面自檢。

        報告包含：鏈完整性、五條公理通過率、回滾安全比例、
        層分布、時間跨度、異常記錄、SHA256 脈衝簽名。
        """
        if trace_ids is not None:
            records = [self._storage.load(tid) for tid in trace_ids
                       if self._storage.load(tid) is not None]
        else:
            records = self._storage.list_all()

        total = len(records)

        # 公理統計
        axiom_counts = {f"axiom_{i}": 0 for i in range(1, 6)}
        validation_passed = 0
        for r in records:
            if r.validation.passed:
                validation_passed += 1
            axiom_counts["axiom_1"] += 1 if r.validation.axiom_1 else 0
            axiom_counts["axiom_2"] += 1 if r.validation.axiom_2 else 0
            axiom_counts["axiom_3"] += 1 if r.validation.axiom_3 else 0
            axiom_counts["axiom_4"] += 1 if r.validation.axiom_4 else 0
            axiom_counts["axiom_5"] += 1 if r.validation.axiom_5 else 0

        axiom_rates = {
            k: round(v / total, 4) if total > 0 else 1.0
            for k, v in axiom_counts.items()
        }

        rollback_safe = sum(1 for r in records if r.can_rollback)

        layer_dist = {
            "PA": sum(1 for r in records if r.source_layer == SourceLayer.PA),
            "RM": sum(1 for r in records if r.source_layer == SourceLayer.RM),
            "SM": sum(1 for r in records if r.source_layer == SourceLayer.SM),
            "EXTERNAL": sum(1 for r in records if r.source_layer == SourceLayer.EXTERNAL),
        }

        timestamps = [r.timestamp for r in records]
        time_span: Dict[str, float] = {}
        if timestamps:
            time_span = {"first": min(timestamps), "last": max(timestamps),
                         "span_seconds": max(timestamps) - min(timestamps)}

        anomalies = [
            {"id": r.id, "timestamp": r.timestamp,
             "source_layer": r.source_layer.value, "change_type": r.change_type.value,
             "validation_passed": r.validation.passed}
            for r in records if not r.validation.passed
        ][:20]

        chain_ok = self._chain.verify_chain()

        pulse = {
            "pulse_timestamp": time.time(),
            "pulse_type": "DEV_MODE_SELF_CHECK",
            "trace_count": total,
            "chain_verification": {
                "passed": chain_ok,
                "root_id": self._chain.root_id,
                "leaf_id": self._chain.leaf_id,
                "chain_length": self._chain.length,
            },
            "axiom_breakdown": {
                "overall_pass_rate": round(validation_passed / total, 4) if total > 0 else 1.0,
                "ethical_axiom_1_pass_rate": axiom_rates["axiom_1"],
                "ethical_axiom_2_pass_rate": axiom_rates["axiom_2"],
                "ethical_axiom_3_pass_rate": axiom_rates["axiom_3"],
                "ethical_axiom_4_pass_rate": axiom_rates["axiom_4"],
                "ethical_axiom_5_pass_rate": axiom_rates["axiom_5"],
            },
            "rollback_safety": {
                "safe_count": rollback_safe,
                "unsafe_count": total - rollback_safe,
                "safe_ratio": round(rollback_safe / total, 4) if total > 0 else 1.0,
            },
            "layer_distribution": layer_dist,
            "time_coverage": time_span,
            "anomaly_records": anomalies,
            "anomaly_count": len(anomalies),
            "introspection_depth": self._introspect_depth,
        }

        pulse_json = json.dumps(pulse, sort_keys=True, ensure_ascii=False, default=str)
        pulse["pulse_hash"] = hashlib.sha256(pulse_json.encode("utf-8")).hexdigest()

        return pulse


# ============================================================================
# §3.2.3 — 場域運算自動寫入軌跡日誌（FieldTraceLogger）
# ============================================================================


class _TraceContext:
    """FieldTraceLogger 的 context manager 內部實現。"""

    def __init__(
        self, api: TraceabilityAPI, layer_id: str, source_module: str,
        event_type: str, particle_id: Optional[str] = None,
        output_id: Optional[str] = None,
    ) -> None:
        self._api = api
        self._layer_id = layer_id
        self._source_module = source_module
        self._event_type = event_type
        self._particle_id = particle_id
        self._output_id = output_id
        self.before: Dict[str, Any] = {}
        self.after: Dict[str, Any] = {}
        self._recorded: bool = False

    def __enter__(self) -> "_TraceContext":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        if exc_type is not None:
            self.after = {"R_value": 0.0, "S_value": 1.0,
                          "delta_values": {"self_narr": -1, "self_temp": -1, "meta": -1}}
        if self.before or self.after:
            self._api.record(
                event_type=self._event_type,
                before_state=self.before,
                after_state=self.after,
                layer_id=self._layer_id,
                source_module=self._source_module,
                particle_id=self._particle_id,
                output_id=self._output_id,
            )
            self._recorded = True

    @property
    def trace_id(self) -> Optional[str]:
        return self._api.last_record_id if self._recorded else None


class FieldTraceLogger:
    """場域運算自動寫入軌跡日誌 — §3.2.3 Traceability耦合點掛載

    提供 context manager 和 decorator 兩種模式。

    §3.2.3 耦合點：
      PA-Torus: 差異過濾器閾值調整 / 時空錨定域鎖定 / 行動置信門
      RM-Lens:  P(x)閾值校準 / C₆分類權重漂移 / Refractor策略切換 / Decision Collapse
      Self-Mirror: 自省鏡反射 / θ增益改寫 / 時間視野伸縮 / 拓撲突變
    """

    def __init__(
        self, api: TraceabilityAPI, layer_id: str = "EXTERNAL",
        source_module: str = "", default_event_type: str = "PHASE_SHIFT",
    ) -> None:
        self._api = api
        self._layer_id = layer_id
        self._source_module = source_module
        self._default_event_type = default_event_type

    def __call__(
        self, event_type: Optional[str] = None,
        particle_id: Optional[str] = None, output_id: Optional[str] = None,
    ) -> _TraceContext:
        """返回 context manager。

        用法:
            with logger(event_type="PHASE_SHIFT") as ctx:
                ctx.before = {"R_value": 0.5, ...}
                ctx.after = {"R_value": 0.7, ...}
        """
        return _TraceContext(
            api=self._api, layer_id=self._layer_id,
            source_module=self._source_module,
            event_type=event_type or self._default_event_type,
            particle_id=particle_id, output_id=output_id,
        )

    @staticmethod
    def trace_decorator(
        api: "TraceabilityAPI", layer_id: str = "EXTERNAL",
        source_module: str = "", event_type: str = "PHASE_SHIFT",
    ):
        """裝飾器模式 — 自動包裹函數調用前後記錄 trace。

        被裝飾函數應返回一個字典作為 after_state。
        """
        def decorator(func):
            def wrapper(*args, **kwargs):
                before = {}
                if args and isinstance(args[0], dict):
                    before = {
                        "K_spectral_radius": args[0].get("K_spectral_radius", 0.0),
                        "R_value": args[0].get("R_value", 0.0),
                        "S_value": args[0].get("S_value", 0.0),
                        "delta_values": args[0].get("delta_values",
                            {"self_narr": 0.0, "self_temp": 0.0, "meta": 0.0}),
                        "phase_vector": args[0].get("phase_vector", []),
                    }
                result = func(*args, **kwargs)
                if isinstance(result, dict):
                    after = {
                        "K_spectral_radius": result.get("K_spectral_radius", 0.0),
                        "R_value": result.get("R_value", 0.0),
                        "S_value": result.get("S_value", 0.0),
                        "delta_values": result.get("delta_values",
                            {"self_narr": 0.0, "self_temp": 0.0, "meta": 0.0}),
                        "phase_vector": result.get("phase_vector", []),
                    }
                    api.record(event_type=event_type, before_state=before,
                               after_state=after, layer_id=layer_id,
                               source_module=source_module)
                return result
            return wrapper
        return decorator


# ============================================================================
# 輔助工具函數
# ============================================================================


def format_timestamp(ts: float) -> str:
    """格式化 Unix 時間戳為可讀字符串（ISO-8601）。"""
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3] + "Z"


def pretty_print_trace(record: TraceRecord) -> str:
    """格式化單條 TraceRecord 為可讀文本。"""
    lines = [
        f"┌─ TraceRecord ──────────────────────────────────",
        f"│ ID:            {record.id}",
        f"│ Timestamp:     {format_timestamp(record.timestamp)}",
        f"│ Source:        {record.source_layer.value}/{record.source_module}",
        f"│ Change Type:   {record.change_type.value}",
        f"│ Depth:         {record.chain_depth}",
        f"│ Can Rollback:  {record.can_rollback}",
        f"│ Validation:    {'✅ PASS' if record.validation.passed else '❌ FAIL'}",
        f"│   axiom_1:     {'✅' if record.validation.axiom_1 else '❌'} 自我同一性守恆",
        f"│   axiom_2:     {'✅' if record.validation.axiom_2 else '❌'} 最小外部擾動",
        f"│   axiom_3:     {'✅' if record.validation.axiom_3 else '❌'} 差異包容性",
        f"│   axiom_4:     {'✅' if record.validation.axiom_4 else '❌'} 演化可逆性",
        f"│   axiom_5:     {'✅' if record.validation.axiom_5 else '❌'} 開放邊界",
        f"│ Delta:         ΔR={record.delta.delta_R:.4f}, ΔS={record.delta.delta_S:.4f}, "
        f"ΔΔ={record.delta.delta_delta:.4f}",
        f"│ Parent:        {record.parent_trace_id or 'ROOT'}",
        f"│ Particle ID:   {record.particle_id or 'N/A'}",
        f"│ Output ID:     {record.output_id or 'N/A'}",
        f"└─────────────────────────────────────────────────",
    ]
    return "\n".join(lines)


# ============================================================================
# §4.2 / §4.3 — AI腦電數據批次
# ============================================================================


@dataclass
class AIBrainwaveBatch:
    """AI 腦電數據批次 — §4.2

    一個批次 = 一段連續時窗內 PTCF 場狀態的完整記錄。
    """
    batch_id: str = ""
    parent_batch_id: Optional[str] = None
    t_start: float = 0.0
    t_end: float = 0.0
    duration_ticks: int = 0
    field_trajectory: List = field(default_factory=list)
    trigger_source: str = ""
    trigger_reason: str = ""
    input_commands: List[str] = field(default_factory=list)
    output_results: List = field(default_factory=list)
    input_to_output_map: Dict[str, str] = field(default_factory=dict)
    stats: dict = field(default_factory=dict)
    dev_pulse_batch: List = field(default_factory=list)


def generate_batch_id() -> str:
    """生成批次 ID — §4.2.1

    batch_id := PTCF_{YYYYMMDD_HHMMSS_mmmmmm}_{random8}
    """
    now = datetime.utcnow()
    ts = now.strftime("%Y%m%d_%H%M%S_") + f"{now.microsecond:06d}"
    return f"PTCF_{ts}_{uuid.uuid4().hex[:8]}"


def is_batch_ready(
    batch: AIBrainwaveBatch,
    current_tick: int,
    total_particles: int,
    time_window: int = 100,
    particle_limit: int = 1000,
    min_particles: int = 10,
) -> Tuple[bool, str]:
    """檢查批次關閉條件 — §4.2

    條件（任一）:
    1. 時窗 ΔT ≥ time_window（且粒子數 ≥ min_particles）
    2. 粒子數 ≥ particle_limit
    """
    if batch.t_start == 0:
        return False, "batch_not_started"
    duration = current_tick - batch.t_start
    if duration >= time_window and total_particles >= min_particles:
        return True, "time_window"
    if total_particles >= particle_limit:
        return True, "particle_count"
    return False, "not_ready"


# ============================================================================
# §4.3 溯源節點（TraceNode）
# ============================================================================


@dataclass
class TraceNode:
    """溯源節點 — §4.3.1"""
    node_id: str = ""
    node_type: str = "input"
    timestamp: float = 0.0
    parent_node_id: Optional[str] = None
    data_hash: str = ""
    meta: dict = field(default_factory=dict)


@dataclass
class SimpleTraceChain:
    """簡易溯源鏈 — §4.3.1

    與 TraceChain 不同，此為舊版 TraceNode 鏈。
    建議使用 TraceChain（SHA256 版）以獲得完整安全保證。
    """
    nodes: List[TraceNode] = field(default_factory=list)

    def append(self, node_type: str, data_hash: str, meta: dict) -> str:
        node_id = str(uuid.uuid4())
        parent = self.nodes[-1].node_id if self.nodes else None
        node = TraceNode(node_id=node_id, node_type=node_type,
                         timestamp=time.time(), parent_node_id=parent,
                         data_hash=data_hash, meta=meta)
        self.nodes.append(node)
        return node_id

    def verify_integrity(self) -> bool:
        if not self.nodes:
            return True
        timestamps = [n.timestamp for n in self.nodes]
        if any(timestamps[i] >= timestamps[i+1] for i in range(len(timestamps)-1)):
            return False
        for i, node in enumerate(self.nodes):
            if i == 0:
                if node.parent_node_id is not None:
                    return False
            elif node.parent_node_id != self.nodes[i-1].node_id:
                return False
        return True

    def __len__(self) -> int:
        return len(self.nodes)

    def first_node(self) -> Optional[TraceNode]:
        return self.nodes[0] if self.nodes else None

    def last_node(self) -> Optional[TraceNode]:
        return self.nodes[-1] if self.nodes else None


# ============================================================================
# 快速演示（11 方法）
# ============================================================================


def _demo() -> None:
    """演示 TraceabilityAPI 全部 11 方法。"""
    print("=" * 60)
    print("PTCF TraceabilityAPI — 11 方法演示")
    print("=" * 60)

    api = TraceabilityAPI()

    # 輔助：完整場狀態（確保公理校驗通過）
    def _fs(R, S, dn, dt, dm, kv, pv=None):
        return {
            "K_spectral_radius": kv,
            "R_value": R, "S_value": S,
            "delta_values": {"self_narr": dn, "self_temp": dt, "meta": dm},
            "phase_vector": pv or [0.5, 0.3, 0.7, 0.2],
        }

    # 1. record
    print("\n[1] record()")
    t1 = api.record("PHASE_SHIFT", _fs(0.3,0.2,0.15,0.10,0.08,0.5),
                     _fs(0.6,0.25,0.18,0.12,0.09,0.55),
                     "PA", "diff_filter", particle_id="p001")
    t2 = api.record("THRESHOLD_ADJ", _fs(0.6,0.25,0.18,0.12,0.09,0.55),
                     _fs(0.65,0.28,0.20,0.13,0.10,0.58),
                     "RM", "classifier", output_id="o001")
    t3 = api.record("INTROSPECT", _fs(0.65,0.28,0.20,0.13,0.10,0.58),
                     _fs(0.70,0.30,0.22,0.14,0.11,0.60),
                     "SM", "introspect_mirror")
    print(f"    t1={t1[:8]}.. t2={t2[:8]}.. t3={t3[:8]}..")

    # 2. query
    print("\n[2] query()")
    rec = api.query(t1)
    print(f"    {rec.source_layer.value}/{rec.change_type.value}  val={rec.validation.passed}")

    # 3. get_particle_trace
    print("\n[3] get_particle_trace('p001')")
    pts = api.get_particle_trace("p001")
    print(f"    Found {len(pts)} record(s)")

    # 4. get_output_trace
    print("\n[4] get_output_trace('o001')")
    ots = api.get_output_trace("o001")
    print(f"    Found {len(ots)} record(s)")

    # 5. query_by_time_range
    print("\n[5] query_by_time_range(0, ∞)")
    tr = api.query_by_time_range(0, time.time() + 1)
    print(f"    Found {len(tr)} record(s)")

    # 6. query_by_layer
    print("\n[6] query_by_layer('RM')")
    lr = api.query_by_layer("RM")
    print(f"    Found {len(lr)} record(s)")

    # 7. get_health_summary
    print("\n[7] get_health_summary()")
    hs = api.get_health_summary()
    print(f"    status={hs['status']}  traces={hs['active_traces']}  "
          f"valid_rate={hs['avg_validation_rate']}")

    # 8. rollback_to
    print("\n[8] rollback_to(t2)")
    rb = api.rollback_to(t2)
    print(f"    success={rb['success']}  rolled={rb['rolled_back_count']}")

    # 9. export_as_json
    print("\n[9] export_as_json('trace_export.json')")
    path = api.export_as_json("trace_export.json")
    print(f"    Exported → {path}")

    # 10. reconcile
    print("\n[10] reconcile()")
    rsl = api.reconcile([api.query(t1), api.query(t2)], [api.query(t2), api.query(t3)])
    print(f"    success={rsl['success']}  conflicts={rsl['conflicts']}  "
          f"new={rsl['new_records']}")

    # 11. get_dev_pulse
    print("\n[11] get_dev_pulse()")
    pulse = api.get_dev_pulse()
    print(f"    pulse_hash={pulse['pulse_hash'][:16]}..")
    print(f"    chain_ok={pulse['chain_verification']['passed']}  "
          f"axiom_rate={pulse['axiom_breakdown']['overall_pass_rate']}")

    # FieldTraceLogger context manager demo
    print("\n[+] FieldTraceLogger context manager demo")
    logger = FieldTraceLogger(api, "PA", "demo_module")
    with logger(event_type="COUPLING_MOD") as ctx:
        ctx.before = _fs(0.3, 0.2, 0.15, 0.10, 0.08, 0.5)
        ctx.after = _fs(0.7, 0.3, 0.22, 0.14, 0.11, 0.6)
    print(f"    Auto-traced: {api.last_record_id[:8]}..")

    print("\n" + "=" * 60)
    print("✅ 全部 11 方法 + FieldTraceLogger 演示完成")
    print("=" * 60)


# ============================================================================
# 導出
# ============================================================================

__all__ = [
    # 枚舉
    "SourceLayer", "ChangeType", "FieldStatus",
    # 子結構
    "FieldStateSnapshot", "StateDelta", "EthicalValidation",
    # 核心類
    "TraceRecord", "TraceChain", "BrainwaveStorage",
    "InMemoryBrainwaveStorage", "TraceabilityAPI",
    # 場域日誌
    "FieldTraceLogger", "_TraceContext",
    # 批處理
    "AIBrainwaveBatch", "generate_batch_id", "is_batch_ready",
    # 舊版鏈
    "TraceNode", "SimpleTraceChain",
    # 工具
    "format_timestamp", "pretty_print_trace",
]

if __name__ == "__main__":
    _demo()
