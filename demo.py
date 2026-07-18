"""
kuramoto-intent — Quick Start Demo
====================================
Runs text + audio + vision classification in one command.
No CLIP required (uses MockDetector for vision).

Usage:
    python demo.py
    python demo.py --full   # include batch regression (158 rounds)
"""
import sys, os, time, argparse
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'v1.03-dev', 'src'))

SEP = "=" * 60

def demo_text():
    from intent_classifier import IntentClassifier
    clf = IntentClassifier()

    cases = [
        # (text, lang_hint)
        ("啟動傳送帶",              "Cantonese"),
        ("顯示Kuramoto參數",        "Cantonese"),
        ("記錄巡檢結果正常",         "Cantonese"),
        ("同之前一樣啦",            "Cantonese"),
        ("stop the conveyor belt",  "English"),
        ("立即暫停所有设备",         "Mandarin"),
    ]

    print(f"\n{'─'*60}")
    print(f"  TEXT INTENT CLASSIFICATION")
    print(f"{'─'*60}")
    print(f"  {'Input':<32} {'Intent':<26} {'Conf':>5}  {'ms':>5}")
    print(f"  {'─'*56}")

    for text, lang in cases:
        t0 = time.perf_counter()
        r  = clf.classify(text, semantic_labels=[],
                          R=0.5, S=0.4,
                          band_power={"alpha":0.33,"beta":0.33,"gamma":0.34})
        ms = (time.perf_counter() - t0) * 1000
        print(f"  {text:<32} {r.intent:<26} {r.confidence:>5.3f}  {ms:>4.1f}ms")


def demo_audio():
    import numpy as np
    from audio_phase.audio_sampler import AudioSampler
    from audio_phase.mfcc_phase_mapper import MFCCPhaseMapper

    sampler = AudioSampler()
    mapper  = MFCCPhaseMapper(kappa=0.3)

    cases = [
        {"text": "啟動傳送帶",      "freq": 350.0, "noise": 0.003, "label": "clean (SNR~40dB)"},
        {"text": "緊急停止所有設備", "freq": 800.0, "noise": 0.05,  "label": "factory noise (SNR~15dB)"},
        {"text": "顯示Kuramoto參數", "freq": 420.0, "noise": 0.20,  "label": "far-field (SNR~5dB)"},
        {"text": "記錄巡檢結果",     "freq": 280.0, "noise": 0.003, "label": "clean (SNR~40dB)"},
    ]

    print(f"\n{'─'*60}")
    print(f"  AUDIO → MFCC → PHASE → INTENT  (synthesized audio, PoC)")
    print(f"{'─'*60}")
    print(f"  {'Text + Condition':<36} {'Intent':<20} {'ms':>5}")
    print(f"  {'─'*56}")

    # warm-up
    t = np.linspace(0, 0.4, int(22050 * 0.4))
    _ = sampler.sample_array(np.sin(2*np.pi*440*t).astype(np.float32))

    for c in cases:
        t_arr = np.linspace(0, 0.4, int(22050 * 0.4))
        audio = (
            np.sin(2 * np.pi * c["freq"] * t_arr) +
            0.4 * np.sin(2 * np.pi * c["freq"] * 2 * t_arr) +
            0.2 * np.sin(2 * np.pi * c["freq"] * 3 * t_arr)
        )
        if c["noise"] >= 0.05:
            audio += c["noise"] * 0.5 * np.sin(2*np.pi*50*t_arr)
        audio += c["noise"] * np.random.randn(len(t_arr))
        audio = (audio / (np.max(np.abs(audio)) + 1e-8)).astype(np.float32)

        t0     = time.perf_counter()
        sample = sampler.sample_array(audio, sample_rate=22050)
        result = mapper.perceive(sample, operator_text=c["text"])
        ms     = (time.perf_counter() - t0) * 1000

        label = f"{c['text']} [{c['label']}]"
        print(f"  {label:<36} {result['intent']:<20} {ms:>4.1f}ms")


def demo_vision():
    import numpy as np
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'v1.03-dev', 'src'))
    from image_phase.image_sampler import ImageSampler
    from image_phase.phase_mapper import PhaseMapper
    from image_phase.multimodal_coupler import MultimodalCoupler
    from intent_classifier import IntentClassifier

    sampler = ImageSampler()
    mapper  = PhaseMapper()
    coupler = MultimodalCoupler(coupling_strength=0.3)
    clf     = IntentClassifier()

    # Synthetic industrial scenes (no camera needed)
    def make_image(brightness: float, edge: float) -> "np.ndarray":
        img = np.full((64, 64, 3), int(brightness * 255), dtype=np.uint8)
        if edge > 0.5:
            img[20:25, :, :] = 0   # horizontal edge
            img[:, 20:25, :] = 0   # vertical edge
        return img

    cases = [
        {"img": make_image(0.8, 0.8), "text": "工件偏移需調整", "label": "bright + high-edge (obstacle)"},
        {"img": make_image(0.2, 0.1), "text": "查詢當前場狀態", "label": "dark + low-edge (idle)"},
        {"img": make_image(0.9, 0.9), "text": "啟動傳送帶",    "label": "bright + high-edge (active)"},
    ]

    print(f"\n{'─'*60}")
    print(f"  VISION → PHASE → INTENT  (synthetic images, κ=0.3)")
    print(f"{'─'*60}")
    print(f"  {'Text + Scene':<36} {'Intent':<20} {'ms':>5}")
    print(f"  {'─'*56}")

    for c in cases:
        from PIL import Image as PILImage
        pil_img = PILImage.fromarray(c["img"])

        t0      = time.perf_counter()
        sample  = sampler.sample(pil_img)
        phase   = mapper.map(sample)
        coupled = coupler.couple(phase)
        kw      = coupled.to_classify_kwargs()
        result  = clf.classify(c["text"], semantic_labels=[], **kw)
        ms      = (time.perf_counter() - t0) * 1000

        label = f"{c['text']} [{c['label']}]"
        print(f"  {label:<36} {result.intent:<20} {ms:>4.1f}ms")


def demo_batch():
    print(f"\n{'─'*60}")
    print(f"  BATCH REGRESSION  (P1 + noise boundary + closed-loop)")
    print(f"{'─'*60}")

    import subprocess
    script = os.path.join(os.path.dirname(__file__),
                          'v1.03-dev', 'test', 'run_all_tests.py')
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"

    result = subprocess.run(
        [sys.executable, script],
        capture_output=True, text=True, encoding="utf-8",
        cwd=os.path.join(os.path.dirname(__file__), 'v1.03-dev'),
        env=env
    )
    # Print summary lines only
    for line in result.stdout.splitlines():
        if any(k in line for k in ["Suite", "─", "總計", "Total", "✅", "❌", "REGRESSION", "Markdown"]):
            print(f"  {line.strip()}")
    if result.returncode == 0:
        print(f"\n  ✅ All suites passed baseline")
    else:
        print(f"\n  ⚠️  Regression detected — check REGRESSION_REPORT.md")


def main():
    parser = argparse.ArgumentParser(description="kuramoto-intent quick demo")
    parser.add_argument("--full", action="store_true",
                        help="Include batch regression (158 rounds, ~30s)")
    args = parser.parse_args()

    print(f"\n{SEP}")
    print(f"  kuramoto-intent  v1.03-dev")
    print(f"  Dual Kuramoto Multi-Modal Coupled Field Engine")
    print(f"{SEP}")
    print(f"  Text + Audio + Vision  |  CPU only  |  No GPU  |  No training")

    demo_text()
    demo_audio()

    try:
        demo_vision()
    except ImportError as e:
        print(f"\n  [Vision] Pillow not installed — skipping ({e})")

    if args.full:
        demo_batch()

    print(f"\n{SEP}")
    print(f"  All demos complete.")
    print(f"  Run  python test/run_all_tests.py  for full 338-round validation.")
    print(f"{SEP}\n")


if __name__ == "__main__":
    main()
