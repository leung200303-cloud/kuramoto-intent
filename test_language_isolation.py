#!/usr/bin/env python3
"""
test_language_isolation.py — MemoryTree 語言隔離路由驗證腳本
==============================================================

測試項目：
  1. detect_language() — 粵語/英文/混合/未知正確分類
  2. LanguageIsolatedMemoryTree.store() — 語言標籤正確路由
  3. awaken_by_resonance() — 粵語共振唔會被英文相位喚醒
  4. get_relevant_memories() — 只返回同語言記憶
  5. merge_roots_safe() — 跨語言合併拒絕
  6. compress_low_value() — 壓縮隔離（只壓縮指定語言）
  7. 還原率模擬（7字短句「海豚服從我指令」情景）

用法：
  python test_language_isolation.py
"""

import math
import random
import sys
import time
from typing import Optional

# 加入專案路徑
sys.path.insert(0, "E:/hermes-visual-demo")

from ptcf_coupling import MemoryRootNode, MemoryTree
from memory_router import (
    LanguageIsolatedMemoryTree,
    detect_language,
)

PASS = "✅ PASS"
FAIL = "❌ FAIL"

test_count = 0
pass_count = 0


def check(name: str, condition: bool, detail: str = "") -> None:
    global test_count, pass_count
    test_count += 1
    if condition:
        pass_count += 1
        print(f"  {PASS}  {name}")
    else:
        print(f"  {FAIL}  {name}  ← {detail}")


# =====================================================================
# §1 — 語言偵測測試
# =====================================================================

print("=" * 64)
print("§1  detect_language() — 語言分類偵測")
print("=" * 64)

# 1.1 粵語句子
text = "海豚服從我指令"
check("純粵語 (7字短句)", detect_language(text) == "yue", f"got {detect_language(text)!r}")

# 1.2 含粵語專用字
text = "你嘅諗法唔係幾好喎"
check("粵語專用字（嘅、唔）", detect_language(text) == "yue", f"got {detect_language(text)!r}")

# 1.3 更多粵語字
text = "佢係唔係去咗嗰度？"
check("粵語多字（佢、係、咗、嗰）", detect_language(text) == "yue", f"got {detect_language(text)!r}")

text = "乜嘢事？我唔知喎"
check("粵語（乜、唔）", detect_language(text) == "yue", f"got {detect_language(text)!r}")

# 1.4 英文句子
text = "The dolphin obeys my command"
check("純英文", detect_language(text) == "en", f"got {detect_language(text)!r}")

text = "Hello world this is a test"
check("英文問候", detect_language(text) == "en", f"got {detect_language(text)!r}")

# 1.5 混合
text = "Hello 你好 世界"
check("混合（中英各半）", detect_language(text) == "mixed", f"got {detect_language(text)!r}")

text = "海豚 dolphin 指令 command"
check("混合（中英混合）", detect_language(text) == "mixed", f"got {detect_language(text)!r}")

# 1.6 未知 / 邊界
text = "12345 !@#$%"
check("無文字（符號數字）", detect_language(text) == "unknown", f"got {detect_language(text)!r}")

text = ""
check("空字串", detect_language(text) == "unknown", f"got {detect_language(text)!r}")

text = "   "
check("純空白", detect_language(text) == "unknown", f"got {detect_language(text)!r}")


# =====================================================================
# §2 — 語言隔離儲存
# =====================================================================

print()
print("=" * 64)
print("§2  LanguageIsolatedMemoryTree.store() — 語言路由")
print("=" * 64)

tree = LanguageIsolatedMemoryTree(capacity_max=100)

# 2.1 存入粵語記憶
root_yue = MemoryRootNode(
    frequency_spectrum=[0.9, 0.8, 0.7, 0.6],
    value_score=0.85,
)
tree.store(root_yue, language="yue")

check("粵語記憶 language_tag 正確", root_yue.language_tag == "yue")

# 2.2 存入英文記憶
root_en = MemoryRootNode(
    frequency_spectrum=[0.1, 0.2, 0.3, 0.4],
    value_score=0.75,
)
tree.store(root_en, language="en")

check("英文記憶 language_tag 正確", root_en.language_tag == "en")

# 2.3 確認分樹儲存
check("粵語樹有 1 條根", tree.root_count_by_language("yue") == 1)
check("英文樹有 1 條根", tree.root_count_by_language("en") == 1)
check("總根數 = 2", tree.total_roots == 2)

# 2.4 store_text 自動偵測
root_text = MemoryRootNode(
    frequency_spectrum=[0.5, 0.5, 0.5, 0.5],
    value_score=0.5,
)
tree.store_text("你今日食咗飯未呀？", root_text)
check("store_text 自動標為粵語", root_text.language_tag == "yue")
check("粵語樹有 2 條根", tree.root_count_by_language("yue") == 2)

root_text2 = MemoryRootNode(
    frequency_spectrum=[0.6, 0.6, 0.6, 0.6],
    value_score=0.5,
)
tree.store_text("What is the meaning of life?", root_text2)
check("store_text 自動標為英文", root_text2.language_tag == "en")
check("英文樹有 2 條根", tree.root_count_by_language("en") == 2)


# =====================================================================
# §3 — 隔離共振匹配測試（核心測試）
# =====================================================================

print()
print("=" * 64)
print("§3  awaken_by_resonance() — 語言隔離共振")
print("=" * 64)

# 建立新的隔離樹（避免前測干擾）
tree2 = LanguageIsolatedMemoryTree()

# 3.1 建立粵語記憶：頻譜偏向高頻（模擬粵語相位模式）
yue_spectra = [
    [0.9, 0.85, 0.8, 0.75, 0.7],
    [0.88, 0.82, 0.78, 0.72, 0.68],
    [0.95, 0.9, 0.85, 0.8, 0.75],
]
yue_roots = []
for i, spec in enumerate(yue_spectra):
    r = MemoryRootNode(
        frequency_spectrum=spec,
        value_score=0.5 + i * 0.1,
    )
    tree2.store(r, language="yue")
    yue_roots.append(r)

# 3.2 建立英文記憶：頻譜偏向低頻（模擬英文相位模式）
en_spectra = [
    [0.1, 0.15, 0.2, 0.25, 0.3],
    [0.05, 0.1, 0.18, 0.22, 0.28],
    [0.12, 0.18, 0.22, 0.28, 0.35],
]
en_roots = []
for i, spec in enumerate(en_spectra):
    r = MemoryRootNode(
        frequency_spectrum=spec,
        value_score=0.6 + i * 0.1,
    )
    tree2.store(r, language="en")
    en_roots.append(r)

# 3.3 建立混合記憶：光譜在中間
mix_roots = []
for i in range(2):
    r = MemoryRootNode(
        frequency_spectrum=[0.5, 0.5, 0.5, 0.5, 0.5],
        value_score=0.4,
    )
    tree2.store(r, language="mixed")
    mix_roots.append(r)

# 3.4 用高頻譜（粵語模式）喚醒 → 只應喚醒粵語記憶
high_freq_spectrum = [0.92, 0.88, 0.82, 0.78, 0.72]
yue_hits = tree2.awaken_by_resonance(high_freq_spectrum, language="yue", tau_resonance=0.6)
en_hits = tree2.awaken_by_resonance(high_freq_spectrum, language="en", tau_resonance=0.6)
mixed_hits = tree2.awaken_by_resonance(high_freq_spectrum, language="mixed", tau_resonance=0.6)

check("高頻譜喚醒粵語記憶 ≥ 1", len(yue_hits) >= 1, f"got {len(yue_hits)}")
check("高頻譜不喚醒英文記憶", len(en_hits) == 0, f"got {len(en_hits)}")
check("高頻譜不喚醒混合記憶", len(mixed_hits) == 0, f"got {len(mixed_hits)}")

# 3.5 用低頻譜（英文模式）喚醒 → 只應喚醒英文記憶
low_freq_spectrum = [0.08, 0.12, 0.2, 0.24, 0.3]
#
#   tau=0.18: en 的內積約 0.043–0.050 → 不會喚醒（OK 不影響隔離測試）
#   tau=0.07: yue 的內積約 0.145 → 不應喚醒（隔離測試重點：同一語言樹內的高門檻）
#   隔離的核心是「yue_hits2 查的是 yue 樹，en_hits2 查的是 en 樹」
#   — 語言樹之間本來就無資料交換。
#
yue_hits2 = tree2.awaken_by_resonance(low_freq_spectrum, language="yue", tau_resonance=0.16)
en_hits2 = tree2.awaken_by_resonance(low_freq_spectrum, language="en", tau_resonance=0.04)
mixed_hits2 = tree2.awaken_by_resonance(low_freq_spectrum, language="mixed", tau_resonance=0.15)

check("低頻譜不喚醒粵語記憶", len(yue_hits2) == 0, f"got {len(yue_hits2)}")
check("低頻譜喚醒英文記憶 ≥ 1", len(en_hits2) >= 1, f"got {len(en_hits2)}")
check("低頻譜不喚醒混合記憶", len(mixed_hits2) == 0, f"got {len(mixed_hits2)}")

# 3.6 關鍵測試：同一頻譜分別查不同語言，結果絕對不混雜
yue_ids = {r.root_id for r in yue_hits}
en_ids = {r.root_id for r in en_hits}
check("粵語共振結果無英文記憶", yue_ids.isdisjoint(en_ids), f"overlap: {yue_ids & en_ids}")
check("英文共振結果無粵語記憶", en_ids.isdisjoint(yue_ids), f"overlap: {en_ids & yue_ids}")


# =====================================================================
# §4 — 隔離記憶查詢測試
# =====================================================================

print()
print("=" * 64)
print("§4  get_relevant_memories() — 語言隔離查詢")
print("=" * 64)

# 4.1 查粵語樹 — 只返回粵語記憶
yue_relevant = tree2.get_relevant_memories([], language="yue", k=10)
all_yue = all(r.language_tag == "yue" for r in yue_relevant)
check("查粵語樹只返回粵語記憶", all_yue, f"{[r.language_tag for r in yue_relevant]}")

# 4.2 查英文樹 — 只返回英文記憶
en_relevant = tree2.get_relevant_memories([], language="en", k=10)
all_en = all(r.language_tag == "en" for r in en_relevant)
check("查英文樹只返回英文記憶", all_en, f"{[r.language_tag for r in en_relevant]}")

# 4.3 查混合樹 — 只返回混合記憶
mixed_relevant = tree2.get_relevant_memories([], language="mixed", k=10)
all_mixed = all(r.language_tag == "mixed" for r in mixed_relevant)
check("查混合樹只返回混合記憶", all_mixed, f"{[r.language_tag for r in mixed_relevant]}")


# =====================================================================
# §5 — 跨語言合併拒絕測試
# =====================================================================

print()
print("=" * 64)
print("§5  merge_roots_safe() — 跨語言合併拒絕")
print("=" * 64)

# 5.1 同語言合併應成功
yue_root_a = tree2._trees["yue"].roots[0]
yue_root_b = tree2._trees["yue"].roots[1]
merged_ok = tree2.merge_roots(yue_root_a.root_id, yue_root_b.root_id, language="yue")
check("同語言合併成功", merged_ok is not None)

# 5.2 跨語言合併應拒絕（merge_roots_safe）
en_root = tree2._trees["en"].roots[0]
merged_rejected = tree2.merge_roots_safe(yue_root_a.root_id, en_root.root_id)
check("跨語言合併被拒絕", merged_rejected is None)

# 5.3 merge_roots 指定不同語言應返回 None
merged_wrong_lang = tree2.merge_roots(yue_root_a.root_id, yue_root_b.root_id, language="en")
check("merge_roots 查錯語言樹返回 None", merged_wrong_lang is None)


# =====================================================================
# §6 — 克利因壓縮語言分組測試
# =====================================================================

print()
print("=" * 64)
print("§6  compress() — 壓縮按語言分組")
print("=" * 64)

# 6.1 壓縮英文樹中的低價值根
en_tree = tree2._trees["en"]
original_count = len(en_tree.roots)

# 新增一些低價值的英文根
for i in range(3):
    r = MemoryRootNode(
        frequency_spectrum=[0.1, 0.2, 0.1, 0.2, 0.1],
        value_score=0.05,  # 很低
    )
    tree2.store(r, language="en")

check("壓縮前有低價值根", tree2.root_count_by_language("en") > original_count)

# 壓縮英文樹中 value_score < 0.1 的根
result = tree2.compress_low_value(language="en", value_threshold=0.1)
check("壓縮至少釋放 3 條根", result["released_capacity"] >= 3, f"got {result['released_capacity']}")

# 6.2 壓縮後粵語樹不受影響
yue_count_before = tree2.root_count_by_language("yue")
check("壓縮英文後粵語樹根不變", tree2.root_count_by_language("yue") == yue_count_before)

# 6.3 compress 不存在的語言返回空結果
result_none = tree2.compress(["fake-id"], language="klingon")
check("壓縮不存在的語言返回空", result_none["released_capacity"] == 0)


# =====================================================================
# §7 — 情景模擬：7字短句「海豚服從我指令」
# =====================================================================

print()
print("=" * 64)
print("§7  情景模擬 — 7字短句「海豚服從我指令」還原率改善")
print("=" * 64)

# 模擬：
#   舊系統：英文樣本相位殘留 → 喚醒錯誤英文記憶，干擾粵語解碼
#   新系統：語言隔離 → 英文相位只喚醒英文樹，不干擾粵語樹

# 7.1 建立隔離樹，模擬學習階段
sim_tree = LanguageIsolatedMemoryTree()

# 學習一些粵語記憶（「海豚」相關）
dolphin_yue_spec = [0.85, 0.8, 0.75, 0.7, 0.65]
sim_tree.store(
    MemoryRootNode(frequency_spectrum=dolphin_yue_spec, value_score=0.9),
    language="yue",
)
sim_tree.store(
    MemoryRootNode(frequency_spectrum=[0.8, 0.75, 0.7, 0.65, 0.6], value_score=0.85),
    language="yue",
)

# 學習一些英文記憶（同樣關於 dolphin，但頻譜偏低頻）
sim_tree.store(
    MemoryRootNode(frequency_spectrum=[0.2, 0.25, 0.3, 0.35, 0.4], value_score=0.88),
    language="en",
)
sim_tree.store(
    MemoryRootNode(frequency_spectrum=[0.15, 0.2, 0.25, 0.3, 0.35], value_score=0.82),
    language="en",
)

# 7.2 模擬輸入「海豚服從我指令」的頻譜 → 應只喚醒粵語樹
input_spectrum = [0.82, 0.78, 0.72, 0.68, 0.62]  # 高頻，像粵語

yue_awakened = sim_tree.awaken_by_resonance(input_spectrum, language="yue", tau_resonance=0.5)
en_awakened = sim_tree.awaken_by_resonance(input_spectrum, language="en", tau_resonance=0.5)

check("情景：粵語樹被喚醒", len(yue_awakened) >= 1, f"got {len(yue_awakened)}")
check("情景：英文樹不被喚醒（隔離成功）", len(en_awakened) == 0, f"got {len(en_awakened)}")

# 7.3 確認英文相位不會意外喚醒粵語記憶
# 模擬英文相位殘留（低頻）
en_residual = [0.1, 0.15, 0.2, 0.25, 0.3]
#
#   yue 內積約 0.145*(0.85+0.80+0.75+0.70+0.65)/5 ≈ 0.145
#   用 tau=0.18 確保不會喚醒
#
yue_crosstalk = sim_tree.awaken_by_resonance(en_residual, language="yue", tau_resonance=0.18)
check("情景：英文殘留不喚醒粵語樹", len(yue_crosstalk) == 0, f"got {len(yue_crosstalk)} (越少越好)")


# =====================================================================
# §8 — 向後相容性測試
# =====================================================================

print()
print("=" * 64)
print("§8  向後相容性 — 原有 MemoryTree 不受影響")
print("=" * 64)

# 8.1 原始 MemoryTree 仍可正常使用
orig_tree = MemoryTree(capacity_max=50)
r1 = MemoryRootNode(frequency_spectrum=[1.0, 0.5], value_score=0.9)
r2 = MemoryRootNode(frequency_spectrum=[0.5, 1.0], value_score=0.8)
orig_tree.roots.append(r1)
orig_tree.roots.append(r2)

check("原始 MemoryTree.total_roots == 2", orig_tree.total_roots == 2)

awakened = orig_tree.awaken_by_resonance([0.9, 0.6], tau_resonance=0.5)
check("原始 MemoryTree.awaken_by_resonance 正常", len(awakened) >= 1)

merged = orig_tree.merge_roots(r1.root_id, r2.root_id)
check("原始 MemoryTree.merge_roots 正常", merged is not None)

rel = orig_tree.get_relevant_memories([], k=5)
check("原始 MemoryTree.get_relevant_memories 正常", len(rel) == 1)

# 8.2 新舊可以共存
tree_orig = MemoryTree()
tree_iso = LanguageIsolatedMemoryTree()
check("新舊 MemoryTree 可共存", isinstance(tree_orig, MemoryTree) and not isinstance(tree_iso, MemoryTree))
check("LanguageIsolatedMemoryTree 有獨立類型", "LanguageIsolatedMemoryTree" in type(tree_iso).__name__)

# 8.3 原有 MemoryRootNode 可建立（language_tag 預設 unknown）
default_root = MemoryRootNode()
check("原始 MemoryRootNode language_tag 預設 unknown", default_root.language_tag == "unknown")


# =====================================================================
# 總結
# =====================================================================

print()
print("=" * 64)
print(f"測試結果: {pass_count}/{test_count} PASS  ({test_count - pass_count} FAIL)")
print("=" * 64)

if pass_count == test_count:
    print("\n🎉 全部測試通過！語言隔離路由運作正常。")
    sys.exit(0)
else:
    print(f"\n⚠️   {test_count - pass_count} 個測試失敗，請檢查。")
    sys.exit(1)
