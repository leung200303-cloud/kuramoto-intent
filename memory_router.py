#!/usr/bin/env python3
"""
memory_router.py — MemoryTree 語言隔離路由 (§4.3)
======================================================

切斷英文相位殘留串擾粵語解碼，建立 LanguageIsolatedMemoryTree。

問題：
  英文樣本相位殘留同粵語振子互相串擾，導致 awaken_by_resonance()
  喚醒錯誤記憶，7字短句「海豚服從我指令」還原率僅 14.3%。

解法：
  每段記憶附加 language_tag → 按照語言分樹存儲 → 共振/查詢/合併/
  壓縮全部語言隔離。

依賴：
  ptcf_coupling.py 中的 MemoryRootNode（須含 language_tag 字段）

Usability:
  >>> from memory_router import LanguageIsolatedMemoryTree, detect_language
  >>> tree = LanguageIsolatedMemoryTree()
  >>> root = MemoryRootNode(frequency_spectrum=[...], value_score=0.8)
  >>> tree.store(root, language="yue")
  >>> tree.awaken_by_resonance(spectrum, language="yue")
"""

from __future__ import annotations

import re
from typing import Any, Optional

from ptcf_coupling import MemoryRootNode, MemoryTree


# =====================================================================
# §4.3.1 — 語言偵測
# =====================================================================

# 粵語專用字範圍（常用於口語書寫，不屬標準書面中文）
_CANTONESE_CHARS: set[str] = set(
    "嘅唔乜哋佢係啲咗嚟咁睇吓啫嘢嗰唞叻\
冇噏唥惗谂冧搵嬲閪鳩撚柒"
)

# CJK 統合表意文字區塊範圍
_CJK_RANGES = [
    (0x4E00, 0x9FFF),   # CJK Unified Ideographs
    (0x3400, 0x4DBF),   # CJK Extension A
    (0x20000, 0x2A6DF), # CJK Extension B
    (0x2A700, 0x2B73F), # CJK Extension C
    (0x2B740, 0x2B81F), # CJK Extension D
    (0x2B820, 0x2CEAF), # CJK Extension E
    (0x30000, 0x3134F), # CJK Extension G
]


def _is_cjk_char(ch: str) -> bool:
    """檢查單個字元是否屬於 CJK 區塊"""
    cp = ord(ch)
    for lo, hi in _CJK_RANGES:
        if lo <= cp <= hi:
            return True
    return False


def detect_language(text: str) -> str:
    """偵測文字所屬語言。

    規則（§4.3.1 Language Detection）：
      1. 空字串或無文字 → "unknown"
      2. 含粵語專用字（嘅唔乜哋…）且 CJK 佔主導 → "yue"
      3. ASCII 字母佔可打印字元 > 50% → "en"
      4. CJK 與英文皆有顯著份量 → "mixed"
      5. 預設後備 → "unknown"

    Returns:
        "yue" | "en" | "mixed" | "unknown"
    """
    if not text or not text.strip():
        return "unknown"

    # 只分析可打印字元，跳過空白
    printable = [ch for ch in text if not ch.isspace()]
    if not printable:
        return "unknown"

    total = len(printable)

    # 計數
    cjk_count = sum(1 for ch in printable if _is_cjk_char(ch))
    canto_count = sum(1 for ch in printable if ch in _CANTONESE_CHARS)
    ascii_alpha = sum(1 for ch in printable if ch.isascii() and ch.isalpha())
    # ASCII 字母以外的拉丁延伸視為外文但不計入 en
    other = total - cjk_count - ascii_alpha

    # ── 粵語判定 ──
    # 只要有粵語專用字 + CJK 佔主導 → yue
    if canto_count > 0 and cjk_count > 0:
        # 即使有少量英文，只要 CJK >= 30% 仍視為粵語
        if cjk_count >= total * 0.30:
            return "yue"

    # 純 CJK（無粵語專用字、無英文）→ yue（預設：中文語境當粵語）
    if cjk_count > 0 and ascii_alpha == 0:
        return "yue"

    # ── 英文判定 ──
    if ascii_alpha > 0 and ascii_alpha >= total * 0.50:
        # 若仍有顯著 CJK → mixed
        if cjk_count >= total * 0.20:
            return "mixed"
        return "en"

    # ── 混合判定 ──
    if cjk_count > 0 and ascii_alpha > 0:
        return "mixed"

    # ── 後備 ──
    if cjk_count > 0:
        return "yue"
    if ascii_alpha > 0:
        return "en"

    return "unknown"


# =====================================================================
# §4.3.2 — LanguageIsolatedMemoryTree
# =====================================================================

class LanguageIsolatedMemoryTree:
    """語言隔離記憶樹 — §4.3

    內部維護多棵語言樹（dict[str, MemoryTree]），所有操作自動
    按語言路由。不同語言的記憶永不互相共振、永不互相排序、永不
    互相合併。

    設計原則（§4.3.0）:
      - 隔離共振匹配：awaken_by_resonance() 只查對應語言的子樹
      - 隔離記憶查詢：get_relevant_memories() 只返回同語言記憶
      - 跨樹禁止合併：merge_roots() 若語言不同直接拒絕
      - 克利因壓縮按語言分組：compress() 只壓縮同一語言內的低價值根
      - 保留原有 MemoryTree 完整相容：用包裝而非繼承，不改現有 API
    """

    def __init__(self, capacity_max: int = 100):
        self.capacity_max = capacity_max
        # 內部：language → MemoryTree
        self._trees: dict[str, MemoryTree] = {}

    # ── 內部輔助 ────────────────────────────────────────────

    def _get_tree(self, language: str) -> MemoryTree:
        """取得（必要時建立）指定語言的底層 MemoryTree"""
        if language not in self._trees:
            self._trees[language] = MemoryTree(capacity_max=self.capacity_max)
        return self._trees[language]

    @property
    def languages(self) -> list[str]:
        """當前所有語言的清單"""
        return list(self._trees.keys())

    @property
    def total_roots(self) -> int:
        """全部語言樹的根節點總數"""
        return sum(len(t.roots) for t in self._trees.values())

    def root_count_by_language(self, language: str) -> int:
        """指定語言的根節點數量"""
        tree = self._trees.get(language)
        return len(tree.roots) if tree else 0

    # ── 記憶儲存 ────────────────────────────────────────────

    def store(self, root: MemoryRootNode, language: str | None = None) -> None:
        """存入一條記憶，自動標記語言並路由到對應子樹。

        Args:
            root: 要存入的 MemoryRootNode
            language: 語言標籤；若為 None 則使用 root.language_tag，
                      若 root.language_tag 也是 "unknown" 則強制設為 "unknown"
        """
        if language is not None:
            root.language_tag = language
        # 確保 language_tag 不為空
        if not root.language_tag:
            root.language_tag = "unknown"
        self._get_tree(root.language_tag).roots.append(root)

    def store_text(self, text: str, root: MemoryRootNode) -> None:
        """自動偵測文字語言後存入記憶。

        Args:
            text: 觸發這段記憶的原始文字（用於語言偵測）
            root: 要存入的 MemoryRootNode
        """
        lang = detect_language(text)
        self.store(root, language=lang)

    # ── 隔離共振匹配 ────────────────────────────────────────

    def awaken_by_resonance(
        self,
        percept_spectrum: list[float],
        language: str = "unknown",
        tau_resonance: float = 0.5,
    ) -> list[MemoryRootNode]:
        """喚醒記憶：只查指定語言的子樹（§4.3.3）

        Args:
            percept_spectrum: 感知頻率譜
            language: 語言標籤；預設 "unknown"
            tau_resonance: 共振門檻

        Returns:
            僅該語言喚醒的記憶列表
        """
        tree = self._trees.get(language)
        if tree is None:
            return []
        return tree.awaken_by_resonance(percept_spectrum, tau_resonance)

    def awaken_by_resonance_text(
        self,
        percept_spectrum: list[float],
        text: str = "",
        tau_resonance: float = 0.5,
    ) -> list[MemoryRootNode]:
        """文字驅動的共振喚醒：自動偵測語言後查詢對應子樹。

        Args:
            percept_spectrum: 感知頻率譜
            text: 觸發文字（用於語言偵測）
            tau_resonance: 共振門檻
        """
        lang = detect_language(text) if text else "unknown"
        return self.awaken_by_resonance(percept_spectrum, lang, tau_resonance)

    # ── 隔離記憶查詢 ────────────────────────────────────────

    def get_relevant_memories(
        self,
        field_phases: list[float],
        language: str = "unknown",
        k: int = 5,
    ) -> list[MemoryRootNode]:
        """獲取與當前場狀態最相關的記憶：只返回同語言記憶（§4.3.4）

        Args:
            field_phases: 當前場相位狀態
            language: 語言標籤
            k: 返回數量上限

        Returns:
            僅該語言的 top-k 記憶
        """
        tree = self._trees.get(language)
        if tree is None:
            return []
        return tree.get_relevant_memories(field_phases, k)

    def get_relevant_memories_text(
        self,
        field_phases: list[float],
        text: str = "",
        k: int = 5,
    ) -> list[MemoryRootNode]:
        """文字驅動的記憶查詢：自動偵測語言"""
        lang = detect_language(text) if text else "unknown"
        return self.get_relevant_memories(field_phases, lang, k)

    def get_roots_by_value(
        self,
        language: str = "unknown",
        ascending: bool = False,
        limit: int = 10,
    ) -> list[MemoryRootNode]:
        """按記憶價值排序：只操作指定語言的子樹"""
        tree = self._trees.get(language)
        if tree is None:
            return []
        return tree.get_roots_by_value(ascending, limit)

    # ── 跨樹禁止合併 ────────────────────────────────────────

    def merge_roots(
        self,
        root_a_id: str,
        root_b_id: str,
        language: str = "unknown",
    ) -> Optional[MemoryRootNode]:
        """合併兩條根（概括化）— 只允許同語言合併（§4.3.5）

        Args:
            root_a_id: 根A的ID
            root_b_id: 根B的ID
            language: 兩條根所屬語言

        Returns:
            合併後的根節點，若語言不同或找不到則返回 None
        """
        tree = self._trees.get(language)
        if tree is None:
            return None
        return tree.merge_roots(root_a_id, root_b_id)

    def merge_roots_safe(
        self,
        root_a_id: str,
        root_b_id: str,
    ) -> Optional[MemoryRootNode]:
        """安全合併：自動檢測兩條根的語言，語言不同時拒絕。

        Returns:
            合併後的根節點；語言不同時返回 None 並記錄警告。
        """
        # 在所有語言樹中查找兩條根
        root_a: Optional[MemoryRootNode] = None
        root_b: Optional[MemoryRootNode] = None
        lang_a: str = ""
        lang_b: str = ""

        for lang, tree in self._trees.items():
            for r in tree.roots:
                if r.root_id == root_a_id:
                    root_a = r
                    lang_a = lang
                if r.root_id == root_b_id:
                    root_b = r
                    lang_b = lang

        if not root_a or not root_b:
            return None

        if lang_a != lang_b:
            # 跨語言合併拒絕
            import warnings
            warnings.warn(
                f"跨語言合併拒絕: root_a={root_a_id!r} ({lang_a}) "
                f"≠ root_b={root_b_id!r} ({lang_b})"
            )
            return None

        return self._trees[lang_a].merge_roots(root_a_id, root_b_id)

    # ── 克利因壓縮按語言分組 ────────────────────────────────

    def compress(
        self,
        root_ids: list[str],
        language: str = "unknown",
    ) -> dict[str, Any]:
        """克利因壓縮 — 只壓縮同一語言內的低價值根（§4.3.6）

        Args:
            root_ids: 要壓縮的根ID列表
            language: 這些根所屬語言

        Returns:
            壓縮結果 dict（同 MemoryTree.compress 格式）
        """
        tree = self._trees.get(language)
        if tree is None:
            return {
                "compressed_ids": [],
                "released_capacity": 0,
                "new_curvature_field": [],
                "estimated_influence": 0,
            }
        return tree.compress(root_ids)

    def compress_low_value(
        self,
        language: str = "unknown",
        value_threshold: float = 0.1,
        max_to_compress: int = 20,
    ) -> dict[str, Any]:
        """壓縮指定語言內低於 value_threshold 的根節點。

        Args:
            language: 目標語言
            value_threshold: 價值門檻，低於此值的根將被壓縮
            max_to_compress: 單次最大壓縮數量

        Returns:
            壓縮結果 dict
        """
        tree = self._trees.get(language)
        if tree is None:
            return {
                "compressed_ids": [],
                "released_capacity": 0,
                "new_curvature_field": [],
                "estimated_influence": 0,
            }
        low_value_ids = [
            r.root_id for r in tree.roots
            if r.value_score < value_threshold
        ][:max_to_compress]
        if not low_value_ids:
            return {
                "compressed_ids": [],
                "released_capacity": 0,
                "new_curvature_field": [],
                "estimated_influence": 0,
            }
        return self.compress(low_value_ids, language)

    # ── 解壓縮 ──────────────────────────────────────────────

    def decompress_by_resonance(
        self,
        trigger_spectrum: list[float],
        language: str = "unknown",
    ) -> Optional[MemoryRootNode]:
        """解壓縮（觸景生情）— 僅操作指定語言樹"""
        tree = self._trees.get(language)
        if tree is None:
            return None
        return tree.decompress_by_resonance(trigger_spectrum)

    # ── 狀態查詢 ────────────────────────────────────────────

    def get_all_roots(self, language: str | None = None) -> list[MemoryRootNode]:
        """取得全部或指定語言的根節點清單（唯讀拷貝）。"""
        if language is not None:
            tree = self._trees.get(language)
            return list(tree.roots) if tree else []
        all_roots: list[MemoryRootNode] = []
        for t in self._trees.values():
            all_roots.extend(t.roots)
        return all_roots

    def summary(self) -> dict[str, Any]:
        """列印每種語言的記憶樹統計"""
        stats: dict[str, Any] = {}
        for lang, tree in sorted(self._trees.items()):
            stats[lang] = {
                "total_roots": tree.total_roots,
                "compression_count": tree.compression_count,
                "capacity": tree.capacity_max,
            }
        stats["_total_roots"] = self.total_roots
        return stats

    def __repr__(self) -> str:
        langs = ", ".join(
            f"{lang}={len(t.roots)}"
            for lang, t in sorted(self._trees.items())
        )
        return f"LanguageIsolatedMemoryTree({langs})"
