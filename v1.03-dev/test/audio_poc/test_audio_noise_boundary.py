"""
test_audio_noise_boundary.py — 音頻噪音邊界測試
================================================
三類場景（對應視覺 Cat A/B/C 格式）：
  Cat A：清靜環境（低噪聲，SNR ~40dB）
  Cat B：廠房背景噪音（中等噪聲，SNR ~15dB）
  Cat C：遠距採集（信號弱 + 高噪聲，SNR ~5dB）

各跑 20 輪，統計：
  - band_power 穩定性（標準差）
  - R/S 相位一致性
  - 靜音誤判率
  - 意圖正確率

⚠️ PoC 限制：
  - 全部使用程序合成音頻（正弦波 + 諧波 + 添加高斯噪聲模擬環境）
  - 「廠房雜音」= 寬頻白噪聲，非真實機台電磁噪音頻譜
  - 真實環境需 Phase2 現場採集數據
"""
import sys, os, json, statistics, time
from datetime import datetime
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src'))

from audio_phase.audio_sampler import AudioSampler
from audio_phase.mfcc_phase_mapper import MFCCPhaseMapper

import numpy as np

ROUNDS  = 20
OUT_DIR = os.path.join(os.path.dirname(__file__), '..', 'image_poc', 'test_output')
os.makedirs(OUT_DIR, exist_ok=True)

SEP = "=" * 68
def banner(t): print(f"\n{SEP}\n  {t}\n{SEP}")

# 工業指令測試集
SCENARIOS = [
    {"label": "stop_conveyor",  "text": "停止傳送帶",      "freq": 200.0, "intent": "device_control"},
    {"label": "start_conveyor", "text": "啟動傳送帶",      "freq": 350.0, "intent": "device_control"},
    {"label": "query_status",   "text": "查詢當前狀態",    "freq": 440.0, "intent": "memory_read"},
    {"label": "write_log",      "text": "記錄巡檢結果正常", "freq": 280.0, "intent": "memory_write"},
    {"label": "emergency_stop", "text": "緊急停止所有設備", "freq": 800.0, "intent": "device_control"},
]

# 噪聲場景定義
NOISE_CATS = {
    "Cat_A_clean":    {"noise_level": 0.005, "amplitude": 1.0,  "label": "清靜環境（SNR~40dB）"},
    "Cat_B_factory":  {"noise_level": 0.15,  "amplitude": 1.0,  "label": "廠房背景噪音（SNR~15dB）"},
    "Cat_C_far_field":{"noise_level": 0.45,  "amplitude": 0.2,  "label": "遠距採集弱信號（SNR~5dB）"},
}


def run_category(cat_key: str, cat_cfg: dict, rounds: int):
    """單類別測試"""
    sampler = AudioSampler()
    mapper  = MFCCPhaseMapper()
    noise   = cat_cfg["noise_level"]
    amp     = cat_cfg["amplitude"]

    R_list, S_list = [], []
    bp_beta_list   = []
    silent_count   = 0
    intent_results = []
    times          = []

    print(f"\n  [{cat_key}] {cat_cfg['label']}…")
    print(f"  {'輪次':<6} {'R':>6} {'S':>6} {'beta':>7} {'silent':>7} {'intent':<22} {'ms':>6}")
    print(f"  {'-'*65}")

    for i in range(rounds):
        sc = SCENARIOS[i % len(SCENARIOS)]

        # 合成信號：目標音 + 環境噪聲
        t     = np.linspace(0, 0.5, int(22050 * 0.5))
        audio = amp * (
            np.sin(2 * np.pi * sc["freq"] * t) +
            0.5 * np.sin(2 * np.pi * sc["freq"] * 2 * t) +
            0.3 * np.sin(2 * np.pi * sc["freq"] * 3 * t)
        )
        # 廠房噪音加入低頻機台振動模擬（50Hz + 100Hz）
        if cat_key == "Cat_B_factory":
            audio += 0.3 * amp * np.sin(2 * np.pi * 50 * t)
            audio += 0.2 * amp * np.sin(2 * np.pi * 100 * t)
        audio += noise * np.random.randn(len(t))
        audio = (audio / (np.max(np.abs(audio)) + 1e-8)).astype(np.float32)

        t0     = time.perf_counter()
        sample = sampler.sample_array(audio, sample_rate=22050)
        result = mapper.perceive(sample, operator_text=sc["text"], label=sc["label"])
        ms     = (time.perf_counter() - t0) * 1000

        R_list.append(result["R"])
        S_list.append(result["S"])
        bp_beta_list.append(result["band_power"].get("beta", 0))
        times.append(ms)
        if sample.is_silent:
            silent_count += 1
        intent_results.append({
            "round": i + 1,
            "expected": sc["intent"],
            "got": result["intent"],
            "correct": result["intent"] == sc["intent"],
        })

        sil = "⚠️静音" if sample.is_silent else "      "
        correct_mark = "✅" if result["intent"] == sc["intent"] else "❌"
        print(f"  輪{i+1:>2}   {result['R']:>6.3f} {result['S']:>6.3f} {result['band_power'].get('beta',0):>7.3f} "
              f"  {sil}  {result['intent']:<20} {correct_mark}  {ms:>5.1f}ms")

    correct  = sum(1 for r in intent_results if r["correct"])
    accuracy = correct / rounds * 100

    stats = {
        "category":       cat_key,
        "label":          cat_cfg["label"],
        "rounds":         rounds,
        "accuracy_pct":   round(accuracy, 1),
        "correct":        correct,
        "silent_count":   silent_count,
        "silent_rate_pct": round(silent_count / rounds * 100, 1),
        "R_mean":         round(statistics.mean(R_list), 4),
        "R_stdev":        round(statistics.stdev(R_list), 4),
        "S_mean":         round(statistics.mean(S_list), 4),
        "beta_mean":      round(statistics.mean(bp_beta_list), 4),
        "beta_stdev":     round(statistics.stdev(bp_beta_list), 4),
        "mean_ms":        round(statistics.mean(times), 2),
        "intent_results": intent_results,
    }

    verdict = "✅ 合格" if accuracy >= 80 and silent_count == 0 else "⚠️ 需優化"
    print(f"\n  → {cat_key} 結果：{correct}/{rounds} = {accuracy:.1f}%  靜音誤判:{silent_count}輪  {verdict}")
    return stats


def main():
    ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    banner(f"音頻噪音邊界測試  {ts}")
    print("""
  ⚠️  環境聲明（PoC 限制）：
      - 全部合成音頻（正弦波+諧波+高斯噪聲），唔係真實採集
      - 廠房噪音 = 低頻機台振動模擬，唔係真實電磁噪音頻譜
      - 真實邊界測試需 Phase2 現場麥克風採集
    """)

    all_stats = {}
    for cat_key, cat_cfg in NOISE_CATS.items():
        all_stats[cat_key] = run_category(cat_key, cat_cfg, ROUNDS)

    banner("📊 噪音邊界測試彙總")
    print(f"\n  {'類別':<30} {'正確率':>8} {'靜音誤判':>9} {'R穩定性(σ)':>12} {'判定':>6}")
    print(f"  {'-'*70}")
    for cat_key, s in all_stats.items():
        verdict = "✅" if s["accuracy_pct"] >= 80 and s["silent_count"] == 0 else "⚠️"
        print(f"  {s['label']:<30} {s['accuracy_pct']:>7.1f}%  {s['silent_count']:>8}輪  "
              f"  σ={s['R_stdev']:.4f}   {verdict}")

    # 對比視覺模塊分類
    print(f"""
  對比視覺模塊邊界測試分類：
    Cat A（標準場景）→ 音頻 Cat A（清靜）：     {all_stats['Cat_A_clean']['accuracy_pct']}%
    Cat B（混合）→ 音頻 Cat B（廠房噪音）：      {all_stats['Cat_B_factory']['accuracy_pct']}%
    Cat C（惡劣光線）→ 音頻 Cat C（遠距弱信號）：{all_stats['Cat_C_far_field']['accuracy_pct']}%
    """)

    # 輸出JSON
    log = {
        "test": "audio_noise_boundary",
        "timestamp": ts,
        "env": {
            "input_source": "Synthesized audio with Gaussian noise injection",
            "factory_noise": "Low-freq machine vibration simulation (50Hz + 100Hz)",
            "limitation": "Not real field recording; Phase2 requires on-site microphone capture",
        },
        "results": all_stats,
    }
    out = os.path.join(OUT_DIR, 'audio_noise_boundary.json')
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(log, f, ensure_ascii=False, indent=2)
    print(f"  原始日誌：{out}")
    print(f"\n{SEP}")
    return log


if __name__ == "__main__":
    main()
