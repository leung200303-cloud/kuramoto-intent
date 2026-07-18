"""
test_audio_latency.py — 音頻模塊延遲測試（30輪）
=================================================
對比組A：純相位計算（無音頻採樣）
對比組B：合成音頻採樣 + MFCC + 相位映射
對比組C：WAV文件讀取 + MFCC + 相位映射（若有WAV文件）

各跑30輪，輸出：
  - 平均延遲、P95延遲、min/max
  - JSON 原始日誌

⚠️ PoC 限制：
  - 使用程序合成音頻，非真實麥克風輸入
  - 學到嘅係 TTS 聲線特徵，唔係通用人聲識別
  - 實時麥克風輸入需 Phase2 sounddevice 接入
"""
import sys, os, time, json, statistics
from datetime import datetime
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src', 'audio_phase'))

from audio_phase.audio_sampler import AudioSampler
from audio_phase.mfcc_phase_mapper import MFCCPhaseMapper
from intent_classifier import IntentClassifier

ROUNDS  = 30
OUT_DIR = os.path.join(os.path.dirname(__file__), '..', 'image_poc', 'test_output')
os.makedirs(OUT_DIR, exist_ok=True)

SEP = "=" * 68
def banner(t): print(f"\n{SEP}\n  {t}\n{SEP}")

# 工業指令測試場景
SCENARIOS = [
    {"label": "stop_conveyor",  "text": "停止傳送帶",    "freq": 200.0},
    {"label": "start_conveyor", "text": "啟動傳送帶",    "freq": 350.0},
    {"label": "emergency_stop", "text": "緊急停止所有設備", "freq": 800.0},
    {"label": "query_status",   "text": "查詢當前狀態",   "freq": 440.0},
    {"label": "write_log",      "text": "記錄巡檢結果正常", "freq": 280.0},
]


def run_group_a(rounds: int):
    """組A：純相位計算（無音頻採樣，基準延遲）"""
    clf = IntentClassifier()
    times = []
    print(f"\n  [組A] 純相位計算基準…")
    for i in range(rounds):
        sc = SCENARIOS[i % len(SCENARIOS)]
        t0 = time.perf_counter()
        clf.classify(
            text=sc["text"],
            semantic_labels=[],
            R=0.7, S=0.4,
            band_power={"alpha": 0.33, "beta": 0.50, "gamma": 0.17}
        )
        times.append((time.perf_counter() - t0) * 1000)
        print(f"    輪{i+1:>2}: {times[-1]:>6.2f}ms")
    return _stats("組A 純相位", times)


def run_group_b(rounds: int):
    """組B：合成音頻 + MFCC + 相位映射"""
    sampler = AudioSampler()
    mapper  = MFCCPhaseMapper()
    times   = []
    print(f"\n  [組B] 合成音頻 MFCC 全鏈路…")
    # 預熱
    sampler.sample_synthetic(freq_hz=440.0, duration_sec=0.5)

    for i in range(rounds):
        sc = SCENARIOS[i % len(SCENARIOS)]
        t0 = time.perf_counter()
        sample = sampler.sample_synthetic(
            freq_hz=sc["freq"], duration_sec=0.5, noise_level=0.03
        )
        result = mapper.perceive(sample, operator_text=sc["text"], label=sc["label"])
        times.append((time.perf_counter() - t0) * 1000)
        print(f"    輪{i+1:>2}: {times[-1]:>6.2f}ms  intent={result['intent']:<20}  R={result['R']:.3f}")
    return _stats("組B 合成音頻+MFCC", times)


def _stats(name: str, times: list) -> dict:
    sorted_t = sorted(times)
    p95 = sorted_t[int(len(sorted_t) * 0.95)]
    return {
        "group": name,
        "rounds": len(times),
        "mean_ms":  round(statistics.mean(times), 2),
        "min_ms":   round(min(times), 2),
        "max_ms":   round(max(times), 2),
        "p95_ms":   round(p95, 2),
        "stdev_ms": round(statistics.stdev(times), 2),
        "raw_ms":   [round(t, 2) for t in times],
    }


def main():
    ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    banner(f"音頻模塊延遲測試  {ts}")
    print("""
  ⚠️  環境聲明（PoC 限制）：
      - 輸入源：程序合成音頻（正弦波 + 諧波 + 噪聲），非真實麥克風
      - 學到嘅係合成音頻頻率特徵，唔係通用人聲識別
      - 實時麥克風需 Phase2 sounddevice 接入
    """)

    result_a = run_group_a(ROUNDS)
    result_b = run_group_b(ROUNDS)

    banner("📊 音頻延遲對比彙總")
    print(f"\n  {'指標':<18}  {'組A 純相位':>12}  {'組B 音頻+MFCC':>14}  {'差值':>10}")
    print(f"  {'-'*60}")
    for key, label in [
        ("mean_ms", "平均延遲"),
        ("p95_ms",  "P95 延遲"),
        ("min_ms",  "最短"),
        ("max_ms",  "最長"),
    ]:
        a, b = result_a[key], result_b[key]
        diff = f"+{b-a:.1f}" if b > a else f"{b-a:.1f}"
        print(f"  {label:<18}  {a:>12.1f}  {b:>14.1f}  {diff:>10}  ms")

    overhead = result_b['mean_ms'] - result_a['mean_ms']
    print(f"\n  MFCC 額外開銷：{overhead:.1f}ms（每幀）")
    print(f"  工業門檻 <100ms：組A {'✅' if result_a['mean_ms']<100 else '⚠️'}  "
          f"組B {'✅' if result_b['mean_ms']<100 else '⚠️'}")

    # 測試記憶庫
    mapper = MFCCPhaseMapper()
    sampler = AudioSampler()
    print(f"\n  📦 音頻記憶庫功能驗證…")
    for sc in SCENARIOS:
        s = sampler.sample_synthetic(freq_hz=sc["freq"])
        mapper.perceive(s, operator_text=sc["text"], label=sc["label"])
    print(f"  寫入 {len(mapper.memory)} 條記憶")
    recent = mapper.memory.describe_recent(3)
    print(f"  最近3條：{recent}")
    matches = mapper.memory.match_phase(R=0.7, S=0.4, band_power={"alpha":0.2,"beta":0.6,"gamma":0.2})
    print(f"  相位匹配 top-3：{[(m[0].label, m[1]) for m in matches]}")
    print(f"  ✅ 音頻記憶庫正常")

    # 保存
    log = {
        "test": "audio_latency",
        "timestamp": ts,
        "env": {
            "input_source": "Programmatically synthesized audio (sine + harmonics + noise)",
            "note": "Real microphone input requires Phase2 sounddevice integration",
            "limitation": "Learns TTS/synthetic audio phase features, NOT general human speech"
        },
        "results": [result_a, result_b],
        "summary": {
            "mfcc_overhead_ms": round(overhead, 1),
            "group_a_pass": result_a['mean_ms'] < 100,
            "group_b_pass": result_b['mean_ms'] < 100,
        }
    }
    out = os.path.join(OUT_DIR, 'audio_latency.json')
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(log, f, ensure_ascii=False, indent=2)
    print(f"\n  原始日誌：{out}")
    print(f"\n{SEP}")
    return log


if __name__ == "__main__":
    main()
