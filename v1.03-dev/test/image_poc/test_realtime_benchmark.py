"""
test_realtime_benchmark.py — 實時性能基準測試
=============================================
工業機械人實時門檻：< 100ms / 輪
測試目標：量化整套管線各環節耗時，給出對比數據

對比基準：
  雲端大模型：       500ms～2000ms  ❌ 唔符合機械人實時
  邊緣輕量多模模型：  100ms～300ms  ⚠️ 勉強合格
  海豚寶寶整套管線：  ?ms           → 實測
"""
import sys, os, time, statistics
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'src'))

from PIL import ImageGrab
from image_phase import ImageSampler, PhaseMapper, MultimodalCoupler
from image_phase.image_memory_node import ImageMemoryStore
from intent_classifier import IntentClassifier

SEP = "=" * 68
def banner(t): print(f"\n{SEP}\n  {t}\n{SEP}")


def bench(fn, rounds=20):
    """執行 N 輪，返回 (mean_ms, min_ms, max_ms, p95_ms)"""
    times = []
    for _ in range(rounds):
        t0 = time.perf_counter()
        fn()
        times.append((time.perf_counter() - t0) * 1000)
    times.sort()
    p95_idx = int(len(times) * 0.95)
    return statistics.mean(times), min(times), max(times), times[p95_idx]


def main():
    print(f"\n{SEP}")
    print(f"  🐬 海豚寶寶 — 實時性能基準測試")
    print(f"  工業機械人實時門檻：< 100ms / 輪")
    print(f"{SEP}")

    sampler   = ImageSampler(grid_cols=8, grid_rows=8)
    mapper    = PhaseMapper(mode="combined", alpha=0.6, beta=0.4)
    coupler   = MultimodalCoupler(coupling_strength=0.3)
    store     = ImageMemoryStore(session_tag="bench")
    clf       = IntentClassifier()

    # 預熱
    img = ImageGrab.grab()
    sr  = sampler.sample(img, resize_to=(256, 256))
    pr  = mapper.map(sr)

    banner("各環節單獨計時（20輪平均）")

    # ① 截圖
    mean, lo, hi, p95 = bench(lambda: ImageGrab.grab(), 20)
    print(f"  截圖 (ImageGrab)     : mean={mean:6.1f}ms  min={lo:5.1f}  max={hi:5.1f}  p95={p95:5.1f}")
    grab_mean = mean

    # ② 採樣（含 resize）
    cached_img = ImageGrab.grab()
    mean, lo, hi, p95 = bench(lambda: sampler.sample(cached_img, resize_to=(256,256)), 20)
    print(f"  圖像採樣 (Sampler)   : mean={mean:6.1f}ms  min={lo:5.1f}  max={hi:5.1f}  p95={p95:5.1f}")
    sample_mean = mean

    # ③ 相位映射
    cached_sr = sampler.sample(cached_img, resize_to=(256,256))
    mean, lo, hi, p95 = bench(lambda: mapper.map(cached_sr), 20)
    print(f"  相位映射 (Mapper)    : mean={mean:6.1f}ms  min={lo:5.1f}  max={hi:5.1f}  p95={p95:5.1f}")
    map_mean = mean

    # ④ 場耦合
    cached_pr = mapper.map(cached_sr)
    mean, lo, hi, p95 = bench(lambda: coupler.couple(cached_pr), 20)
    print(f"  場耦合 (Coupler)     : mean={mean:6.1f}ms  min={lo:5.1f}  max={hi:5.1f}  p95={p95:5.1f}")
    couple_mean = mean

    # ⑤ 意圖分類
    fused = coupler.couple(cached_pr)
    kw = fused.to_classify_kwargs()
    mean, lo, hi, p95 = bench(
        lambda: clf.classify(text="暫停後台進程", semantic_labels=[], **kw), 20)
    print(f"  意圖分類 (IntentCLF) : mean={mean:6.1f}ms  min={lo:5.1f}  max={hi:5.1f}  p95={p95:5.1f}")
    clf_mean = mean

    # ⑥ 記憶樹寫入
    mean, lo, hi, p95 = bench(lambda: store.write(cached_pr, cached_sr), 20)
    print(f"  記憶樹寫入 (Store)   : mean={mean:6.1f}ms  min={lo:5.1f}  max={hi:5.1f}  p95={p95:5.1f}")
    store_mean = mean

    banner("完整單輪管線：截圖→採樣→映射→耦合→分類（20輪）")

    def full_pipeline():
        img = ImageGrab.grab()
        sr  = sampler.sample(img, resize_to=(256, 256))
        pr  = mapper.map(sr)
        fused = coupler.couple(pr)
        kw  = fused.to_classify_kwargs()
        clf.classify(text="暫停後台進程", semantic_labels=[], **kw)

    mean, lo, hi, p95 = bench(full_pipeline, 20)
    print(f"  全管線 (無記憶寫入)  : mean={mean:6.1f}ms  min={lo:5.1f}  max={hi:5.1f}  p95={p95:5.1f}")
    full_mean = mean

    def full_pipeline_with_mem():
        img = ImageGrab.grab()
        sr  = sampler.sample(img, resize_to=(256, 256))
        pr  = mapper.map(sr)
        fused = coupler.couple(pr)
        kw  = fused.to_classify_kwargs()
        clf.classify(text="暫停後台進程", semantic_labels=[], **kw)
        store.write(pr, sr)

    mean2, lo2, hi2, p95_2 = bench(full_pipeline_with_mem, 20)
    print(f"  全管線 (含記憶寫入)  : mean={mean2:6.1f}ms  min={lo2:5.1f}  max={hi2:5.1f}  p95={p95_2:5.1f}")

    banner("📊 實時性能對比表")
    print(f"""
  {"方案":<28} {"平均延遲":>10}  {"機械人實時合格"}
  {"-"*55}
  {"雲端大模型（GPT-4V等）":<28} {"500-2000ms":>10}  ❌ 完全不符合
  {"邊緣輕量多模模型":<28} {"100-300ms":>10}  ⚠️  勉強合格
  {"──────────────────────────────────────────────────"}
  {"海豚寶寶 全管線(含截圖)":<28} {f"{mean:.1f}ms":>10}  {"✅ 高級實時" if mean < 100 else "⚠️"}
  {"海豚寶寶 全管線+記憶寫入":<28} {f"{mean2:.1f}ms":>10}  {"✅ 高級實時" if mean2 < 100 else "⚠️"}
  {"──────────────────────────────────────────────────"}
  工業硬門檻：< 100ms
  海豚寶寶優勢倍數：{500/mean:.0f}x ～ {2000/mean:.0f}x 快過雲端大模型
""")

    banner("🤖 機械人場景：電費取舍結論")
    print(f"""
  伺服馬達功耗（典型6軸）：  ~200W
  視覺處理增量功耗（估算）：  ~5-15W（CPU 運行視覺管線）
  比例：視覺功耗 ÷ 馬達功耗 ≈ {15/200*100:.0f}% 以下

  結論：
  ✅ 機械人正常工作：維持高頻抽幀，唔需要節能邏輯
     拉長抽幀間隔 → 物件移動捕捉延遲 → 操作失誤風險
     設備損毀成本 >> 省下嘅幾W電費，取舍冇意義

  ✅ 僅休眠待機：暫停視覺採樣，降至最低功耗

  節能邏輯（自適應抽幀）用途：
  → 電腦演示長時間空轉場景（靜態畫面唔需要每秒2幀）
  → 邊緣設備電池供電場景（手持設備、無人機）
  → 唔適用於工業機械人正常工作狀態
""")
    print(SEP)

    # 返回機器可讀結果
    return {
        "full_pipeline_mean_ms": round(mean, 2),
        "full_pipeline_p95_ms": round(p95, 2),
        "full_with_memory_mean_ms": round(mean2, 2),
        "realtime_qualified": mean < 100,
        "speedup_vs_cloud_min": round(500 / mean, 1),
        "speedup_vs_cloud_max": round(2000 / mean, 1),
    }


if __name__ == "__main__":
    result = main()
    print(f"  機器可讀結果：{result}")
