"""編碼層優化後 Benchmark — 海豚服從我指令 還原率對比"""
import sys
import os
import re
import json
import math

# 加入專案路徑
sys.path.insert(0, 'E:/hermes-visual-demo')
os.chdir('E:/hermes-visual-demo')

from config import PTCFConfig
from main import PTCFEngine
from ptcf_codec import nlp_tokenize
from collector import _compute_recovery, _detect_scene_tag, classify_sample

# ── 1. 建立引擎 ──
cfg = PTCFConfig.load()
engine = PTCFEngine()
cfg.apply(engine)
print(f"[config] 參數: kappa_0={cfg.kappa_0}, D0={cfg.D0}, threshold={cfg.threshold}, "
      f"position_weight={cfg.position_weight}, tail_boost_mid={cfg.tail_boost_mid}, "
      f"tail_boost_end={cfg.tail_boost_end}")

# ── 2. 跑 run_smart_segmented ──
input_text = "海豚服從我指令"
print(f"\n{'='*60}")
print(f"Benchmark: \"{input_text}\"")
print(f"{'='*60}")

output_text = engine.run_smart_segmented(
    input_text,
    max_segment=7,
    steps_per_segment=20,
)

# ── 3. Collector-style 還原率計算 ──
matched, total = _compute_recovery(input_text, output_text)
recovery_pct = (matched / total * 100.0) if total > 0 else 0.0

# ── 4. 擷取場序參量 ──
R_val = float(getattr(engine.state, 'R', 0.0))
S_val = float(getattr(engine.state, 'S', 0.0))
Delta_val = float(getattr(engine.state, 'Delta', 0.0))
confidence = float(getattr(engine, 'last_confidence', 0.0))

# ── 5. 矛盾數統計 ──
contradiction_count = output_text.count('矛盾')

# ── 6. 輸出完整對比表 ──
print(f"\n{'='*60}")
print(f"📊 編碼層優化後 Benchmark 結果")
print(f"{'='*60}")
print(f"  輸入: \"{input_text}\"")
print(f"  輸出: \"{output_text}\"")
print(f"  還原: {matched}/{total} = {recovery_pct:.1f}%")
print(f"  R(t): {R_val:.4f}")
print(f"  S(φ): {S_val:.4f}")
print(f"  Δ:    {Delta_val:.4f}")
print(f"  conf: {confidence:.4f}")
print(f"  矛盾: {contradiction_count}")

print(f"\n{'='*60}")
print(f"📊 對比表")
print(f"{'='*60}")
print(f"| 指標      | 優化前    | 優化後    |")
print(f"|-----------|:--------:|:--------:|")
print(f"| 還原率    | 14.3%    | {recovery_pct:.1f}%     |")
print(f"| R(t)      | 0.8823   | {R_val:.4f}  |")
print(f"| S(φ)      | 2.9924   | {S_val:.4f}  |")
print(f"| 矛盾數    | 2        | {contradiction_count}        |")

# ── 7. 標記 ──
if recovery_pct >= 97:
    tag = "黃金標準達成 🏆"
elif recovery_pct >= 80:
    tag = "接近黃金線 🎯"
elif recovery_pct >= 50:
    tag = "突破瓶頸 ✅"
else:
    tag = "仍需改進 ⚠️"

print(f"\n  ▶ 判定: {tag}")

# 保存結果
result = {
    "input": input_text,
    "output": output_text,
    "recovery": f"{matched}/{total}",
    "recovery_pct": round(recovery_pct, 1),
    "R": round(R_val, 4),
    "S": round(S_val, 4),
    "Delta": round(Delta_val, 4),
    "confidence": round(confidence, 4),
    "contradictions": contradiction_count,
    "tag": tag,
    "before": {
        "recovery_pct": 14.3,
        "R": 0.8823,
        "S": 2.9924,
        "contradictions": 2,
    }
}

out_path = 'E:/hermes-visual-demo/benchmark_encode_opt_result.json'
with open(out_path, 'w', encoding='utf-8') as f:
    json.dump(result, f, ensure_ascii=False, indent=2)
print(f"\n✅ 結果已儲存: {out_path}")
