"""
test_latency_comparison.py — 延遲對比測試
==========================================
對比組A：無CLIP（PhaseMapper + IntentClassifier）
對比組B：有CLIP（CLIPDetector + PhaseMapper + IntentClassifier）

各跑30輪，輸出：
  - 平均延遲、P95延遲、min/max
  - CPU 平均佔用（psutil，若未安裝自動跳過）
  - JSON 原始日誌（供報告引用）

環境聲明：桌面截圖（PIL.ImageGrab），含 GDI 開銷，非工業攝像頭。
"""
import sys, os, time, json, statistics
from datetime import datetime
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src'))

from PIL import ImageGrab
from image_phase.object_detector import MockDetector, FullPerceptionPipeline
from image_phase.clip_detector import CLIPDetector

ROUNDS = 30
OUT_DIR = os.path.join(os.path.dirname(__file__), 'test_output')
os.makedirs(OUT_DIR, exist_ok=True)

SEP = "=" * 68
def banner(t): print(f"\n{SEP}\n  {t}\n{SEP}")

# ── CPU 監測（可選）──
try:
    import psutil
    _proc = psutil.Process()
    def cpu_pct(): return _proc.cpu_percent(interval=None)
    HAS_PSUTIL = True
except ImportError:
    def cpu_pct(): return float('nan')
    HAS_PSUTIL = False


def run_group(name: str, pipeline: FullPerceptionPipeline, rounds: int):
    """跑一組測試，返回 dict 結果"""
    print(f"\n  [{name}] 預熱中…")
    img = ImageGrab.grab()
    pipeline.perceive(img, operator_text="測試預熱")  # 預熱

    times, cpus = [], []
    print(f"  [{name}] 正式跑 {rounds} 輪…")
    for i in range(rounds):
        img = ImageGrab.grab()
        cpu_before = cpu_pct()
        t0 = time.perf_counter()
        result = pipeline.perceive(img, operator_text="工件係咪正常")
        elapsed = (time.perf_counter() - t0) * 1000
        cpu_after = cpu_pct()
        times.append(elapsed)
        cpus.append((cpu_before + cpu_after) / 2)
        print(f"    輪{i+1:>2}: {elapsed:>7.1f}ms  intent={result['intent']}")

    sorted_t = sorted(times)
    p95 = sorted_t[int(len(sorted_t) * 0.95)]
    return {
        "group": name,
        "rounds": rounds,
        "mean_ms": round(statistics.mean(times), 1),
        "min_ms":  round(min(times), 1),
        "max_ms":  round(max(times), 1),
        "p95_ms":  round(p95, 1),
        "stdev_ms": round(statistics.stdev(times), 1),
        "cpu_mean_pct": round(statistics.mean([c for c in cpus if c == c]), 1) if HAS_PSUTIL else "N/A",
        "raw_ms": [round(t, 1) for t in times],
    }


def main():
    ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    banner(f"延遲對比測試  {ts}")
    print("""
  ⚠️  環境聲明（PoC 限制）：
      - 輸入源：桌面截圖（PIL.ImageGrab），含 Windows GDI 開銷
      - 控制輸出：純 Mock 字符串意圖，未接 PLC / 機械臂
      - 真實工業攝像頭理論延遲可壓至 ~25ms（待 Phase2 實測）
    """)

    # 組A：無 CLIP
    banner("組A：無 CLIP（MockDetector + Phase + Intent）")
    pipeline_a = FullPerceptionPipeline(detector=MockDetector())
    result_a = run_group("無CLIP", pipeline_a, ROUNDS)

    # 組B：有 CLIP
    banner("組B：有 CLIP（CLIPDetector + Phase + Intent）")
    print("  首次加載 CLIP 模型，請稍候…")
    pipeline_b = FullPerceptionPipeline(detector=CLIPDetector(top_k=2))
    result_b = run_group("有CLIP", pipeline_b, ROUNDS)

    # ── 彙總表 ──
    banner("📊 延遲對比彙總")
    print(f"\n  {'指標':<20}  {'組A 無CLIP':>12}  {'組B 有CLIP':>12}  {'差值':>10}")
    print(f"  {'-'*60}")
    metrics = [
        ("平均延遲 mean_ms",  "mean_ms"),
        ("P95 延遲 p95_ms",   "p95_ms"),
        ("最短 min_ms",       "min_ms"),
        ("最長 max_ms",       "max_ms"),
        ("標準差 stdev_ms",   "stdev_ms"),
        ("CPU 平均佔用 %",    "cpu_mean_pct"),
    ]
    for label, key in metrics:
        a = result_a[key]
        b = result_b[key]
        if isinstance(a, float) and isinstance(b, float):
            diff = f"+{b-a:.1f}" if b > a else f"{b-a:.1f}"
        else:
            diff = "—"
        print(f"  {label:<20}  {str(a):>12}  {str(b):>12}  {diff:>10}")

    overhead = result_b['mean_ms'] - result_a['mean_ms']
    print(f"\n  CLIP 額外開銷：{overhead:.1f}ms（每幀）")
    print(f"  工業門檻 <100ms：組A {'✅' if result_a['mean_ms']<100 else '⚠️'}  "
          f"組B {'✅' if result_b['mean_ms']<100 else '⚠️'}")
    if not HAS_PSUTIL:
        print("\n  💡 安裝 psutil 可獲取 CPU 佔用數據：pip install psutil")

    # ── 保存 JSON 原始日誌 ──
    log = {
        "test": "latency_comparison",
        "timestamp": ts,
        "env": {
            "input_source": "PIL.ImageGrab desktop screenshot (GDI overhead included)",
            "control_output": "Mock string intent only, no PLC/hardware",
            "note": "Real industrial camera expected ~25ms (Phase2 to verify)"
        },
        "results": [result_a, result_b],
        "summary": {
            "clip_overhead_ms": round(overhead, 1),
            "group_a_pass_100ms": result_a['mean_ms'] < 100,
            "group_b_pass_100ms": result_b['mean_ms'] < 100,
        }
    }
    out_path = os.path.join(OUT_DIR, 'latency_comparison.json')
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(log, f, ensure_ascii=False, indent=2)
    print(f"\n  原始日誌已保存：{out_path}")
    print(f"\n{SEP}")
    return log


if __name__ == "__main__":
    main()
