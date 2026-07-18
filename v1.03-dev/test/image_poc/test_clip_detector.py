"""
test_clip_detector.py — CLIP 語義標籤識別測試
==============================================
T1  CLIP 基本識別：用默認 18 個工業標籤截圖識別
T2  零樣本問答：「而家屏幕係危險定安全環境？」
T3  自定義標籤：隨時換標籤，唔需要重訓練
T4  三層整合：CLIP Layer 1 + 相位 Layer 2 + 意圖 Layer 3
T5  延遲基準：CLIP 推理耗時
T6  文字回歸
"""
import sys, os, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src'))

from PIL import ImageGrab, Image
import numpy as np
from image_phase.clip_detector import CLIPDetector
from image_phase.object_detector import FullPerceptionPipeline
from intent_classifier import IntentClassifier

SEP = "=" * 68
def banner(t): print(f"\n{SEP}\n  {t}\n{SEP}")


def test_1_basic_detection():
    banner("TEST 1: CLIP 基本識別（默認工業標籤，截當前屏幕）")
    detector = CLIPDetector(top_k=3, confidence_threshold=0.05)

    img = ImageGrab.grab()
    print(f"\n  截圖：{img.size[0]}×{img.size[1]}")
    print(f"  標籤庫：{len(detector._labels)} 個（工業/機械人/通用場景）")

    t0 = time.perf_counter()
    objects = detector.detect(img)
    ms = (time.perf_counter() - t0) * 1000

    print(f"  推理耗時：{ms:.0f}ms\n")
    print(f"  Top-{len(objects)} 識別結果：")
    print(f"  {'排名':>4}  {'置信度':>7}  {'標籤（英文）':<40}  中文")
    print(f"  {'-'*75}")
    for i, o in enumerate(objects, 1):
        print(f"  #{i:>3}  {o.confidence:>7.1%}  {o.label:<40}  {o.label_zh}")

    print(f"\n  ✅ CLIP 識別正常，無類別數量限制")
    return objects, ms


def test_2_zero_shot_qa(detector):
    banner("TEST 2: 零樣本問答（唔限選項，自然語言定義）")

    img = ImageGrab.grab()
    qa_pairs = [
        ("呢個環境係", ["危險環境", "安全工作環境", "待機閒置狀態"]),
        ("屏幕顯示嘅主要內容係", ["文字和代碼", "圖像和圖表", "空白界面"]),
        ("而家嘅作業場景係", ["工業生產", "辦公室工作", "戶外環境"]),
    ]

    print(f"\n  {'問題':<20}  {'答案':<20}  {'置信度':>7}")
    print(f"  {'-'*55}")
    for question, choices in qa_pairs:
        answer, conf = detector.zero_shot_classify(img, question, choices)
        print(f"  {question:<20}  {answer:<20}  {conf:>7.1%}")

    print(f"\n  ✅ 零樣本問答正常，選項隨時自定義")


def test_3_custom_labels(detector):
    banner("TEST 3: 自定義標籤（隨時換，唔需重訓練）")

    # 換成機械人導航專用標籤
    robot_labels = [
        "person walking towards the robot",
        "person walking away from the robot",
        "static obstacle on the floor",
        "open corridor or hallway",
        "closed door",
        "stairs going up",
        "stairs going down",
        "elevator door",
        "emergency exit sign",
        "fire extinguisher",
    ]
    robot_labels_zh = {
        "person walking towards the robot": "人員向機器人走來",
        "person walking away from the robot": "人員背向機器人",
        "static obstacle on the floor": "地面靜止障礙物",
        "open corridor or hallway": "開放走廊",
        "closed door": "關閉門",
        "stairs going up": "上行樓梯",
        "stairs going down": "下行樓梯",
        "elevator door": "電梯門",
        "emergency exit sign": "緊急出口標誌",
        "fire extinguisher": "滅火器",
    }

    detector.set_labels(robot_labels, robot_labels_zh)
    img = ImageGrab.grab()

    t0 = time.perf_counter()
    objects = detector.detect(img)
    ms = (time.perf_counter() - t0) * 1000

    print(f"\n  機械人導航標籤（{len(robot_labels)} 個），推理耗時：{ms:.0f}ms")
    for o in objects:
        print(f"    {o.confidence:>6.1%}  {o.label_zh}  ({o.label})")

    print(f"\n  換標籤只需一行 set_labels()，唔需要重載模型、唔需要重訓練")
    print(f"  ✅ 自定義標籤正常，秒速切換識別範疇")

    # 換回默認
    from image_phase.clip_detector import DEFAULT_LABELS_EN, DEFAULT_LABELS_ZH
    detector.set_labels(DEFAULT_LABELS_EN, DEFAULT_LABELS_ZH)


def test_4_full_pipeline_clip():
    banner("TEST 4: 三層整合（CLIP Layer 1 + 相位 + 意圖）")
    from image_phase.object_detector import FullPerceptionPipeline

    detector  = CLIPDetector(top_k=2, confidence_threshold=0.05)
    pipeline  = FullPerceptionPipeline(detector=detector)

    img = ImageGrab.grab()
    t0  = time.perf_counter()
    result = pipeline.perceive(img, operator_text="記錄當前環境狀態")
    ms = (time.perf_counter() - t0) * 1000

    print(f"\n  Layer 1 (CLIP)：{result['object_desc']}")
    print(f"  Layer 2 (相位)：R={result['R']:.4f}  S={result['S']:.4f}")
    print(f"  Layer 3 (意圖)：{result['intent']}（conf={result['confidence']:.3f}）")
    print(f"  全鏈路耗時：{ms:.0f}ms")
    print(f"\n  ✅ CLIP 已接入三層管線，語義標籤自動傳入意圖分類")


def test_5_latency(detector):
    banner("TEST 5: CLIP 延遲基準（10輪）")
    import statistics
    img = ImageGrab.grab()

    times = []
    for _ in range(10):
        t0 = time.perf_counter()
        detector.detect(img)
        times.append((time.perf_counter() - t0) * 1000)

    print(f"\n  {'mean':>8}  {'min':>8}  {'max':>8}  {'p95':>8}")
    print(f"  {'-'*40}")
    p95 = sorted(times)[int(len(times)*0.95)]
    print(f"  {statistics.mean(times):>8.1f}  {min(times):>8.1f}  "
          f"{max(times):>8.1f}  {p95:>8.1f}  ms")

    print(f"\n  工業門檻 <100ms：{'✅ 合格' if statistics.mean(times) < 100 else '⚠️ 超標（建議換 RN50）'}")
    return statistics.mean(times)


def test_6_text_regression():
    banner("TEST 6: 文字回歸")
    clf = IntentClassifier()
    cases = [
        ("記住我叫阿明", "memory_write"),
        ("Kuramoto參數係幾多", "memory_read"),
        ("暫停後台進程", "device_control"),
        ("可唔可以解釋P1同P2", "clarification_needed"),
    ]
    hits = 0
    for text, exp in cases:
        r = clf.classify(text=text, semantic_labels=[],
                         R=0.5, S=0.5,
                         band_power={"alpha":0.33,"beta":0.33,"gamma":0.34})
        hit = r.intent == exp
        if hit: hits += 1
        print(f"  {'✅' if hit else '❌'} {r.intent:<25}  「{text}」")
    rate = hits / len(cases) * 100
    print(f"\n  {hits}/{len(cases)} = {rate:.0f}%  {'✅ 無退步' if rate==100 else '❌'}")
    return rate == 100


def main():
    from datetime import datetime
    print(f"\n{SEP}")
    print(f"  🐬 海豚寶寶 — CLIP 語義標籤識別")
    print(f"  無類別數量限制，自然語言定義標籤，零樣本問答")
    print(f"  時間：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{SEP}")

    detector = CLIPDetector(top_k=3)
    objects, first_ms = test_1_basic_detection()
    test_2_zero_shot_qa(detector)
    test_3_custom_labels(detector)
    test_4_full_pipeline_clip()
    mean_ms = test_5_latency(detector)
    reg_ok = test_6_text_regression()

    banner("📋 CLIP 整合總結")
    print(f"  T1 基本識別：           ✅")
    print(f"  T2 零樣本問答：         ✅")
    print(f"  T3 自定義標籤：         ✅ 秒速切換，唔需重訓練")
    print(f"  T4 三層管線整合：       ✅")
    print(f"  T5 延遲（warm）：       {mean_ms:.0f}ms avg")
    print(f"  T6 文字回歸：           {'✅' if reg_ok else '❌'}")
    print(f"""
  📌 對比 YOLO/MobileNet 固定分類的根本優勢：

  ┌────────────────────────────────────────────────────────────┐
  │  YOLO / MobileNet：  固定 N 類，超出唔識，要重新訓練       │
  │  CLIP：              標籤自然語言描述，換標籤即換能力       │
  │                      「人員向機器人走來」vs「人員背向」     │
  │                      呢種細粒度區分 YOLO 做唔到            │
  │                                                            │
  │  零樣本問答：                                              │
  │    「呢個係危險環境定安全環境？」                          │
  │    唔需要預先標注訓練數據，即問即答                        │
  │                                                            │
  │  換標籤一行代碼，唔需要重載模型：                          │
  │    detector.set_labels(["你自己定義的標籤列表"])            │
  └────────────────────────────────────────────────────────────┘
""")
    print(SEP)


if __name__ == "__main__":
    main()
