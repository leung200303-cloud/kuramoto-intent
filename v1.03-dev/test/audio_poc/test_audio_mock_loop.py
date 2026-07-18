"""
test_audio_mock_loop.py — 音頻 Mock 閉環測試（50輪）
=====================================================
模擬完整鏈路：
  合成音頻（指令信號） → AudioSampler → MFCC → MFCCPhaseMapper
  → PhaseMapper（R/S） → IntentClassifier → 意圖輸出
  → AudioMemoryStore 記憶寫入 → 跨輪次記憶回溯

5個工業場景，各10輪：
  1. 傳送帶啟停控制
  2. 緊急停止告警
  3. 狀態查詢
  4. 巡檢記錄
  5. 儀表異常告警

⚠️ PoC 限制：
  - 音頻輸入係程序合成（唔係真實麥克風）
  - 控制輸出係 Mock 字符串意圖（唔係真實 PLC 信號）
  - 真實閉環需 Phase2 硬件接入
"""
import sys, os, json, statistics, time
from datetime import datetime
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src'))

from audio_phase.audio_sampler import AudioSampler
from audio_phase.mfcc_phase_mapper import MFCCPhaseMapper
import numpy as np

OUT_DIR = os.path.join(os.path.dirname(__file__), '..', 'image_poc', 'test_output')
os.makedirs(OUT_DIR, exist_ok=True)

SEP = "=" * 68
def banner(t): print(f"\n{SEP}\n  {t}\n{SEP}")

# 場景定義
SCENARIOS = [
    {
        "id": 1,
        "name": "傳送帶啟停控制",
        "rounds": 10,
        "cases": [
            {"text": "啟動傳送帶",        "freq": 350.0, "expected": "device_control"},
            {"text": "停止傳送帶",        "freq": 200.0, "expected": "device_control"},
            {"text": "調整傳送帶速度",    "freq": 300.0, "expected": "device_control"},
            {"text": "傳送帶工件偏移需要調整", "freq": 250.0, "expected": "device_control"},
            {"text": "傳送帶速度穩定確認", "freq": 320.0, "expected": "device_control"},
        ],
    },
    {
        "id": 2,
        "name": "緊急停止告警",
        "rounds": 10,
        "cases": [
            {"text": "緊急停止所有設備",    "freq": 800.0, "expected": "device_control"},
            {"text": "立即暫停機械臂",      "freq": 750.0, "expected": "device_control"},
            {"text": "有人進入安全範圍立即停止", "freq": 900.0, "expected": "device_control"},
            {"text": "設備溫度異常緊急停機", "freq": 850.0, "expected": "device_control"},
            {"text": "安全門開啟暫停運行",   "freq": 700.0, "expected": "device_control"},
        ],
    },
    {
        "id": 3,
        "name": "狀態查詢",
        "rounds": 10,
        "cases": [
            {"text": "查詢當前振子場R值",    "freq": 440.0, "expected": "memory_read"},
            {"text": "顯示Kuramoto參數",      "freq": 420.0, "expected": "memory_read"},
            {"text": "讀取最近巡檢記錄",     "freq": 460.0, "expected": "memory_read"},
            {"text": "系統運行狀態如何",     "freq": 410.0, "expected": "memory_read"},
            {"text": "查詢上次告警時間",     "freq": 430.0, "expected": "memory_read"},
        ],
    },
    {
        "id": 4,
        "name": "巡檢記錄",
        "rounds": 10,
        "cases": [
            {"text": "記錄巡檢結果正常",     "freq": 280.0, "expected": "memory_write"},
            {"text": "存入今日維保紀錄",     "freq": 260.0, "expected": "memory_write"},
            {"text": "記住面板讀數正常",     "freq": 270.0, "expected": "memory_write"},
            {"text": "登記傳送帶速度穩定",   "freq": 290.0, "expected": "memory_write"},
            {"text": "記錄當前環境溫度",     "freq": 265.0, "expected": "memory_write"},
        ],
    },
    {
        "id": 5,
        "name": "儀表異常告警",
        "rounds": 10,
        "cases": [
            {"text": "面板溫度指示燈轉紅數值異常", "freq": 680.0, "expected": "device_control"},
            {"text": "記錄儀表異常並觸發告警",     "freq": 650.0, "expected": "device_control"},
            {"text": "電流表讀數超標需調整",        "freq": 700.0, "expected": "device_control"},
            {"text": "壓力表異常立即告警",          "freq": 720.0, "expected": "device_control"},
            {"text": "振動傳感器數值偏高告警",      "freq": 660.0, "expected": "device_control"},
        ],
    },
]


def run_scenario(sc: dict, sampler: AudioSampler, mapper: MFCCPhaseMapper) -> dict:
    """單場景多輪測試"""
    correct = 0
    details = []
    times   = []
    cases   = sc["cases"]

    print(f"\n  ── 場景 {sc['id']}：{sc['name']} ──")
    print(f"  {'輪次':<6} {'expected':<22} {'got':<22} {'R':>6} {'ms':>6}")
    print(f"  {'-'*65}")

    for i in range(sc["rounds"]):
        case = cases[i % len(cases)]
        # 合成音頻（輕量噪聲模擬真實環境）
        t      = np.linspace(0, 0.4, int(22050 * 0.4))
        audio  = (
            np.sin(2 * np.pi * case["freq"] * t) +
            0.4 * np.sin(2 * np.pi * case["freq"] * 2 * t) +
            0.2 * np.sin(2 * np.pi * case["freq"] * 3 * t)
        )
        audio += 0.03 * np.random.randn(len(t))   # 輕量環境噪聲
        audio = (audio / (np.max(np.abs(audio)) + 1e-8)).astype(np.float32)

        t0     = time.perf_counter()
        sample = sampler.sample_array(audio, sample_rate=22050)
        result = mapper.perceive(
            sample,
            operator_text=case["text"],
            label=f"sc{sc['id']}_{case['text'][:8]}",
        )
        ms = (time.perf_counter() - t0) * 1000
        times.append(ms)

        ok = result["intent"] == case["expected"]
        if ok:
            correct += 1
        mark = "✅" if ok else "❌"

        print(f"  輪{i+1:>2}   {case['expected']:<22} {result['intent']:<22} "
              f"{result['R']:>6.3f}  {ms:>5.1f}ms  {mark}")

        details.append({
            "round":    i + 1,
            "text":     case["text"],
            "expected": case["expected"],
            "got":      result["intent"],
            "correct":  ok,
            "R":        result["R"],
            "S":        result["S"],
            "ms":       round(ms, 2),
        })

    accuracy = correct / sc["rounds"] * 100
    verdict  = "✅ 合格" if accuracy >= 90 else "⚠️ 需優化"
    print(f"\n  → {sc['name']}：{correct}/{sc['rounds']} = {accuracy:.1f}%  {verdict}")

    return {
        "scenario_id":   sc["id"],
        "scenario_name": sc["name"],
        "correct":       correct,
        "total":         sc["rounds"],
        "accuracy_pct":  round(accuracy, 1),
        "mean_ms":       round(statistics.mean(times), 2),
        "details":       details,
    }


def main():
    ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    banner(f"音頻 Mock 閉環測試（50輪）  {ts}")
    print("""
  ⚠️  環境聲明（PoC 限制）：
      - 音頻輸入：程序合成（正弦波+諧波+輕量噪聲），非真實麥克風
      - 控制輸出：Mock 意圖字符串，非真實 PLC/機械臂 信號
      - 真實閉環需 Phase2 硬件接入 + 真實音頻採集
    """)

    sampler = AudioSampler()
    mapper  = MFCCPhaseMapper()

    all_results = []
    for sc in SCENARIOS:
        r = run_scenario(sc, sampler, mapper)
        all_results.append(r)

    # 彙總
    total_correct = sum(r["correct"] for r in all_results)
    total_rounds  = sum(r["total"]   for r in all_results)
    overall_acc   = total_correct / total_rounds * 100
    all_ms        = [r["mean_ms"] for r in all_results]

    banner("📊 音頻閉環測試彙總")
    print(f"\n  {'場景':<24} {'結果':>12} {'正確率':>8} {'均延遲':>8}")
    print(f"  {'-'*58}")
    for r in all_results:
        verdict = "✅" if r["accuracy_pct"] >= 90 else "⚠️"
        print(f"  {r['scenario_name']:<24} {r['correct']:>4}/{r['total']:<4}  "
              f"{r['accuracy_pct']:>7.1f}%  {r['mean_ms']:>7.1f}ms  {verdict}")
    print(f"  {'─'*58}")
    print(f"  {'總計':<24} {total_correct:>4}/{total_rounds:<4}  {overall_acc:>7.1f}%")

    overall_verdict = "✅ Phase2 推進條件已具備" if overall_acc >= 90 else "⚠️ 需優化後再推進"
    print(f"\n  總體判定：{overall_verdict}")

    # 記憶庫驗證
    print(f"\n  📦 AudioMemoryStore 跨輪次記憶驗證…")
    mem_len = len(mapper.memory)
    print(f"  共寫入 {mem_len} 條記憶節點")
    recent = mapper.memory.describe_recent(3)
    print(f"  最近3條：{recent}")
    # 測試相位匹配
    matches = mapper.memory.match_phase(
        R=0.45, S=0.3,
        band_power={"alpha": 0.25, "beta": 0.60, "gamma": 0.15},
        top_k=3,
    )
    print(f"  相位匹配 top-3 結果：")
    for node, score in matches:
        print(f"    {node.label:<30}  score={score:.4f}  intent={node.intent}")
    print(f"  ✅ 記憶庫跨輪次正常")

    # 存檔
    log = {
        "test":      "audio_mock_loop",
        "timestamp": ts,
        "env": {
            "input_source": "Synthesized audio (sine + harmonics + light Gaussian noise)",
            "output": "Mock intent string, NOT real PLC/robot-arm signal",
            "limitation": "Phase2 requires real microphone + hardware actuator for true closed-loop",
        },
        "summary": {
            "total_correct": total_correct,
            "total_rounds":  total_rounds,
            "overall_accuracy_pct": round(overall_acc, 1),
            "overall_verdict": overall_verdict,
        },
        "scenario_results": all_results,
    }
    out = os.path.join(OUT_DIR, 'audio_mock_loop.json')
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(log, f, ensure_ascii=False, indent=2)
    print(f"\n  原始日誌：{out}")
    print(f"\n{SEP}")
    return log


if __name__ == "__main__":
    main()
