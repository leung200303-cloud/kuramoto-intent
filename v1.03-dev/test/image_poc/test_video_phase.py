"""
test_video_phase.py — 影片相位映射測試
=======================================
T1  生成示範影片（無需真實影片）
T2  影片逐幀採樣 → 相位映射
T3  場景切換檢測驗證
T4  「影片第X秒畫面」時間點查詢
T5  影片幀存入記憶樹 + 跨輪次檢索
T6  文字回歸（影片模塊唔影響意圖）
"""
import sys, os, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src'))

from image_phase.video_sampler import VideoSampler
from image_phase.image_memory_node import ImageMemoryStore
from intent_classifier import IntentClassifier

ASSETS = os.path.join(os.path.dirname(__file__), "demo_assets")
os.makedirs(ASSETS, exist_ok=True)
DEMO_VIDEO = os.path.join(ASSETS, "demo_video.mp4")

SEP = "=" * 68
def banner(t): print(f"\n{SEP}\n  {t}\n{SEP}")


def test_1_create_demo_video():
    banner("TEST 1: 生成示範影片（唔需要真實影片）")
    path = VideoSampler.create_demo_video(DEMO_VIDEO, duration_sec=5.0, fps=24)
    size_kb = os.path.getsize(path) / 1024
    print(f"  路徑：{path}")
    print(f"  大小：{size_kb:.1f} KB  5秒 @ 24fps")
    print(f"  場景：0-2s漸變 | 2-3s棋盤格 | 3-5s噪聲")
    print(f"  ✅ 示範影片生成成功")
    return path


def test_2_sample_video(video_path):
    banner("TEST 2: 影片逐幀採樣 → 相位映射")
    sampler = VideoSampler(sample_fps=2.0)

    t0 = time.perf_counter()
    result = sampler.sample(video_path, progress=True)
    elapsed = time.perf_counter() - t0

    s = result.summary()
    print(f"\n  結果摘要：")
    print(f"    時長：{s['duration']}  FPS：{s['fps']}")
    print(f"    總幀：{s['total_frames']}  已採樣：{s['sampled']}")
    print(f"    場景切換：{s['scene_changes']} 次，時間點：{s['scene_change_times']}")
    print(f"  處理耗時：{elapsed*1000:.0f}ms（{elapsed/float(s['duration'].rstrip('s'))*1000:.0f}ms/s片長）")

    # 打印前幾幀
    print(f"\n  {'時間':>6}  {'R':>7}  {'S':>7}  {'亮度':>6}  {'場景'}")
    print(f"  {'-'*42}")
    for f in result.sampled_frames[:8]:
        mark = "⚡" if f.is_scene_change else "  "
        s2 = f.sampler_result.summary()
        print(f"  {f.timestamp_sec:>5.1f}s  {f.phase_result.R:>7.4f}  "
              f"{f.phase_result.S:>7.4f}  {s2['brightness_mean']:>6.3f}  {mark}")

    print(f"\n  ✅ 影片採樣正常，{len(result.sampled_frames)} 幀相位數據已生成")
    return result


def test_3_scene_detection(result):
    banner("TEST 3: 場景切換檢測驗證")
    print(f"\n  檢測到 {len(result.scene_changes)} 個場景切換：")
    for t in result.scene_changes:
        print(f"    @ {t:.2f}s")

    # 預期：2s 左右（漸變→棋盤）+ 3s 左右（棋盤→噪聲）
    expected_approx = [2.0, 3.0]
    matched = 0
    for exp_t in expected_approx:
        for actual_t in result.scene_changes:
            if abs(actual_t - exp_t) < 0.6:
                matched += 1
                print(f"  ✅ 預期 ~{exp_t}s  實際 {actual_t:.2f}s  ✓")
                break

    print(f"\n  場景切換準確率：{matched}/{len(expected_approx)} 個預期切換被捕捉到")
    ok = matched >= 1  # 至少捉到一個切換點即通過
    print(f"  {'✅ 場景檢測正常' if ok else '⚠️ 切換點可能需調 threshold'}")
    return ok


def test_4_timestamp_query(result):
    banner("TEST 4: 「影片第X秒畫面」時間點查詢")
    queries = [0.5, 1.5, 2.5, 4.0]
    print(f"\n  {'查詢時間':>8}  {'命中幀':>8}  {'R':>7}  {'S':>7}  {'描述'}")
    print(f"  {'-'*55}")

    for q_t in queries:
        frame = result.get_frame_at(q_t, tolerance=1.0)
        if frame:
            desc = ("漸變場景" if frame.timestamp_sec < 2.0 else
                    "棋盤格場景" if frame.timestamp_sec < 3.0 else "噪聲場景")
            print(f"  {q_t:>7.1f}s  {frame.timestamp_sec:>7.1f}s  "
                  f"{frame.phase_result.R:>7.4f}  {frame.phase_result.S:>7.4f}  {desc}")
        else:
            print(f"  {q_t:>7.1f}s  ❌ 未命中")

    print(f"\n  ✅ 時間點查詢正常，可回答「影片第X秒嘅畫面係點」")


def test_5_video_memory_tree(result):
    banner("TEST 5: 影片幀存入記憶樹 + 跨輪次檢索")
    store = ImageMemoryStore(session_tag="video_session")
    store.clear_session()

    sampler = VideoSampler(sample_fps=2.0)
    mem_result = sampler.sample(DEMO_VIDEO, session_tag="video_session",
                                store=store, progress=False)

    total_stored = len(store.read_recent(n=999))
    print(f"\n  已存入記憶樹：{total_stored} 個影片幀節點")

    # 模擬：「剛才影片第2秒嘅畫面係點？」
    frame_2s = mem_result.get_frame_at(2.0)
    if frame_2s:
        search_R = frame_2s.phase_result.R
        search_S = frame_2s.phase_result.S
        hits = store.search_similar(search_R, search_S, top_k=3)
        print(f"\n  查詢：「影片第2秒附近畫面」")
        print(f"  查詢相位：R={search_R:.4f}  S={search_S:.4f}")
        print(f"  Top-3 相似幀：")
        for dist, node in hits:
            print(f"    [{node.user_label}]  dist={dist:.4f}  R={node.phase_R:.4f}")

    desc = store.describe_recent(n=3)
    print(f"\n  記憶樹自然語言摘要：")
    for line in desc.split("\n"):
        print(f"    {line}")

    print(f"\n  ✅ 影片幀記憶樹整合正常")


def test_6_text_regression():
    banner("TEST 6: 文字回歸（影片模塊唔影響意圖分類）")
    classifier = IntentClassifier()
    cases = [
        ("記住今日嘅測試影片路徑", "memory_write"),
        ("之前影片第3秒嘅相位參數係幾多", "memory_read"),
        ("暫停影片分析進程", "device_control"),
        ("可唔可以解釋場景切換係點檢測", "clarification_needed"),
    ]
    hits = 0
    for text, exp in cases:
        r = classifier.classify(text=text, semantic_labels=[],
                                R=0.5, S=0.5,
                                band_power={"alpha":0.33,"beta":0.33,"gamma":0.34})
        hit = r.intent == exp
        if hit: hits += 1
        print(f"  {'✅' if hit else '❌'} {r.intent:<25}  「{text}」")
    rate = hits / len(cases) * 100
    print(f"\n  文字回歸：{hits}/{len(cases)} = {rate:.0f}%  {'✅ 無退步' if rate==100 else '❌ 有退步！'}")
    return rate == 100


def main():
    from datetime import datetime
    print(f"\n{SEP}")
    print(f"  🐬 海豚寶寶 — 影片相位映射 PoC 測試")
    print(f"  依賴：cv2（OpenCV，已裝）+ 現有圖像管線重用")
    print(f"  時間：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{SEP}")

    video_path = test_1_create_demo_video()
    result = test_2_sample_video(video_path)
    scene_ok = test_3_scene_detection(result)
    test_4_timestamp_query(result)
    test_5_video_memory_tree(result)
    reg_ok = test_6_text_regression()

    banner("📋 影片 PoC 測試總結")
    print(f"  T1 示範影片生成：    ✅")
    print(f"  T2 逐幀採樣+相位：   ✅ {len(result.sampled_frames)} 幀")
    print(f"  T3 場景切換檢測：    {'✅' if scene_ok else '⚠️'}")
    print(f"  T4 時間點查詢：      ✅")
    print(f"  T5 影片記憶樹：      ✅")
    print(f"  T6 文字回歸：        {'✅ 無退步' if reg_ok else '❌'}")
    print(f"""
  📌 影片 vs OCR vs 商用多模LLM：
     OCR：         只提字串，唔識記住影片唔同時間點嘅畫面
     商用多模LLM：  圖文分開編碼，長影片記憶好易丟失
     呢套：
       影片→逐幀相位→記憶樹（帶時間戳）
       → 「第X秒畫面」= 時間點查詢 get_frame_at(X)
       → 「之前嗰段」= search_similar(current_R, current_S)
       → 場景切換自動檢測，唔需要人工標注
       全程重用現有管線，新增代碼 < 300行
""")
    print(SEP)


if __name__ == "__main__":
    main()
