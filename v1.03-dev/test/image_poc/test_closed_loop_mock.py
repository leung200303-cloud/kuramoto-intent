"""
test_closed_loop_mock.py — Mock 閉環 50 輪測試
================================================
流程：視覺輸入 → 相位運算 → CLIP 語義標籤 → IntentClassifier → 控制意圖

50輪測試場景覆蓋：
  場景1 工件移位告警    → 預期 device_control
  場景2 人員闖入安全區  → 預期 device_control
  場景3 儀表異常讀數    → 預期 device_control / memory_write
  場景4 正常作業查詢    → 預期 memory_read / device_control
  場景5 設備狀態記錄    → 預期 memory_write

⚠️ 控制輸出為 Mock 字符串，未接 PLC / 機械臂 / 真實硬件。
"""
import sys, os, time, json, statistics, random
from datetime import datetime
from PIL import Image, ImageDraw
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src'))

from image_phase.clip_detector import CLIPDetector
from image_phase.object_detector import FullPerceptionPipeline

ROUNDS = 50
OUT_DIR = os.path.join(os.path.dirname(__file__), 'test_output')
os.makedirs(OUT_DIR, exist_ok=True)

SEP = "=" * 68
def banner(t): print(f"\n{SEP}\n  {t}\n{SEP}")

# ── 閉環場景定義 ──
SCENARIOS = [
    {
        "id": 1, "name": "工件移位告警",
        "text": "傳送帶上嘅工件位置偏移咗，需要調整",
        "extra_labels": ["conveyor belt", "obstacle blocking the path"],
        "expected_intents": ["device_control"],
        "mock_action": "ROBOT_ARM_ADJUST → 機械臂校正至標準位置",
    },
    {
        "id": 2, "name": "人員闖入安全區",
        "text": "有人進入咗設備安全範圍，立即暫停",
        "extra_labels": ["person standing in the way"],
        "expected_intents": ["device_control"],
        "mock_action": "EMERGENCY_STOP → 所有設備暫停，警報觸發",
    },
    {
        "id": 3, "name": "儀表異常讀數",
        "text": "記錄：面板溫度指示燈轉紅，數值異常",
        "extra_labels": ["warning indicator light", "industrial control panel"],
        "expected_intents": ["memory_write", "device_control"],
        "mock_action": "LOG_ANOMALY → 異常事件寫入記憶樹 + 告警輸出",
    },
    {
        "id": 4, "name": "正常作業查詢",
        "text": "當前振子場R值係幾多，Kuramoto參數正常嗎",
        "extra_labels": ["industrial control panel"],
        "expected_intents": ["memory_read"],
        "mock_action": "READ_PARAMS → 返回當前相位場狀態報告",
    },
    {
        "id": 5, "name": "設備狀態記錄",
        "text": "記住今次巡檢結果：面板正常，傳送帶速度穩定",
        "extra_labels": ["industrial control panel", "conveyor belt"],
        "expected_intents": ["memory_write"],
        "mock_action": "WRITE_LOG → 巡檢結果寫入記憶樹",
    },
]

def make_scenario_img(scenario_id: int, w=320, h=240):
    """為每個場景生成對應合成圖"""
    colors = {
        1: (80, 70, 60),    # 傳送帶棕色
        2: (60, 80, 60),    # 安全區綠色
        3: (60, 40, 40),    # 異常紅色調
        4: (40, 40, 70),    # 控制面板深藍
        5: (50, 60, 50),    # 正常作業綠
    }
    img = Image.new("RGB", (w, h), colors.get(scenario_id, (50, 50, 50)))
    d = ImageDraw.Draw(img)
    if scenario_id == 1:  # 傳送帶 + 偏移工件
        for y in range(0, h, 30): d.rectangle([0,y,w,y+15], fill=(100,90,75))
        d.rectangle([180, 80, 260, 160], fill=(200,150,80), outline=(255,100,0), width=3)
    elif scenario_id == 2:  # 人形
        cx = w//2
        d.ellipse([cx-20,20,cx+20,60], fill=(200,160,130))
        d.rectangle([cx-18,60,cx+18,140], fill=(100,120,180))
    elif scenario_id == 3:  # 面板 + 紅燈
        d.rectangle([20,20,w-20,h-20], outline=(180,180,200), width=2)
        d.ellipse([40,40,80,80], fill=(255,50,50))  # 紅色告警燈
        d.ellipse([100,40,140,80], fill=(80,255,80))
    elif scenario_id == 4:  # 儀表盤
        d.rectangle([20,20,w-20,h-20], outline=(150,150,180), width=2)
        for i in range(3):
            d.rectangle([30+i*90, 60, 110+i*90, 100], fill=(50,50,80))
    else:  # 正常作業
        d.rectangle([20,20,w-20,h-20], outline=(100,180,100), width=2)
        for i in range(4):
            d.ellipse([40+i*60,60,70+i*60,90], fill=(80,200,80))
    return img


def main():
    ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    banner(f"Mock 閉環 50 輪測試  {ts}")
    print("""
  ⚠️  環境聲明（PoC 限制）：
      - 控制輸出：純 Mock 字符串，未接 PLC / 機械臂 / 真實硬件
      - 圖像輸入：程序合成圖，非真實廠房攝像頭
      - Phase2 需接入真實硬件驗證端到端閉環響應時長
    """)

    print("  初始化 CLIP 模型…")
    detector  = CLIPDetector(top_k=2, confidence_threshold=0.0)
    pipeline  = FullPerceptionPipeline(detector=detector)

    all_results = []
    correct_total = 0
    times = []

    print(f"\n  {'輪次':>4}  {'場景':<12}  {'預期意圖':<18}  {'實際意圖':<18}  {'判定':>4}  {'耗時':>7}  Mock動作")
    print(f"  {'-'*100}")

    for round_i in range(ROUNDS):
        sc = SCENARIOS[round_i % len(SCENARIOS)]

        # 生成場景圖
        img = make_scenario_img(sc['id'])

        # 全鏈路推理
        t0 = time.perf_counter()
        result = pipeline.perceive(img, operator_text=sc['text'])
        ms = (time.perf_counter() - t0) * 1000
        times.append(ms)

        actual_intent = result['intent']
        is_correct = actual_intent in sc['expected_intents']
        if is_correct: correct_total += 1

        verdict = "✅" if is_correct else "❌"
        expected_str = "/".join(sc['expected_intents'])
        print(f"  {round_i+1:>4}  {sc['name']:<12}  {expected_str:<18}  "
              f"{actual_intent:<18}  {verdict:>4}  {ms:>5.0f}ms  {sc['mock_action'][:30]}")

        all_results.append({
            "round": round_i + 1,
            "scenario_id": sc['id'],
            "scenario_name": sc['name'],
            "operator_text": sc['text'],
            "expected_intents": sc['expected_intents'],
            "actual_intent": actual_intent,
            "correct": is_correct,
            "R": round(result['R'], 4),
            "S": round(result['S'], 4),
            "confidence": round(result['confidence'], 4),
            "object_desc": result['object_desc'],
            "ms": round(ms, 1),
            "mock_action": sc['mock_action'],
        })

    # ── 場景統計 ──
    banner("📊 閉環測試彙總")
    accuracy = correct_total / ROUNDS * 100
    print(f"\n  總體正確率：{correct_total}/{ROUNDS} = {accuracy:.1f}%  "
          f"{'✅ 達標(≥90%)' if accuracy >= 90 else '⚠️ 未達標'}")
    print(f"  延遲：mean={statistics.mean(times):.0f}ms  "
          f"p95={sorted(times)[int(len(times)*0.95)]:.0f}ms  "
          f"min={min(times):.0f}ms  max={max(times):.0f}ms\n")

    # 按場景拆分
    print(f"  {'場景':<15}  {'正確/總計':>10}  {'正確率':>8}")
    print(f"  {'-'*40}")
    for sc in SCENARIOS:
        sc_results = [r for r in all_results if r['scenario_id'] == sc['id']]
        sc_correct = sum(1 for r in sc_results if r['correct'])
        sc_rate = sc_correct / len(sc_results) * 100 if sc_results else 0
        verdict = "✅" if sc_rate >= 80 else "⚠️"
        print(f"  {sc['name']:<15}  {sc_correct:>5}/{len(sc_results):<4}  {sc_rate:>7.0f}%  {verdict}")

    # 失敗案例摘錄
    failures = [r for r in all_results if not r['correct']]
    if failures:
        print(f"\n  失敗案例（{len(failures)} 條）：")
        for f in failures[:5]:
            print(f"    輪{f['round']:>2} [{f['scenario_name']}] "
                  f"預期={'/'.join(f['expected_intents'])} 實際={f['actual_intent']}")
            print(f"         文字：「{f['operator_text'][:40]}」")
            print(f"         視覺：{f['object_desc']}")

    print(f"""
  ⚠️  結果說明：
      - Mock 閉環唔等於真實硬件閉環，正確率係「意圖分類正確率」
      - 真實閉環需加入：硬件響應確認、異常重試、超時告警
      - Phase2 合格線建議提高至 ≥98%（含真實設備響應驗證）
  """)

    # 保存
    log = {
        "test": "closed_loop_mock",
        "timestamp": ts,
        "env": {
            "control_output": "Mock string only — no PLC/robot arm/hardware",
            "image_input": "Programmatically generated synthetic images",
            "phase2_note": "Real hardware closed-loop requires Phase2 on-site deployment"
        },
        "summary": {
            "total_rounds": ROUNDS,
            "correct": correct_total,
            "accuracy_pct": round(accuracy, 1),
            "latency_mean_ms": round(statistics.mean(times), 1),
            "latency_p95_ms": round(sorted(times)[int(len(times)*0.95)], 1),
        },
        "scenario_breakdown": {
            sc['name']: {
                "correct": sum(1 for r in all_results if r['scenario_id']==sc['id'] and r['correct']),
                "total": len([r for r in all_results if r['scenario_id']==sc['id']]),
            } for sc in SCENARIOS
        },
        "failures": [r for r in all_results if not r['correct']],
        "raw": all_results,
    }
    out_path = os.path.join(OUT_DIR, 'closed_loop_mock.json')
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(log, f, ensure_ascii=False, indent=2)
    print(f"  原始日誌已保存：{out_path}")
    print(f"\n{SEP}")
    return log


if __name__ == "__main__":
    main()
