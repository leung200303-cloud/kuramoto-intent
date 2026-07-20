# kuramoto-intent

**Dual Kuramoto Multi-Modal Coupled Field Engine — Industrial Intent Classification**

> **Version**: v1.0-alpha · Multi-Modal PoC (Public Trial 公開試驗樣機)

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.8+](https://img.shields.io/badge/python-3.8+-blue.svg)]()
[![Platform: CPU only](https://img.shields.io/badge/platform-CPU%20only-green.svg)]()
[![Status: Alpha PoC](https://img.shields.io/badge/status-alpha%20PoC-orange.svg)]()

---

## ⚠️ 先讀這裡 · Read This First

**This is an early-stage technical prototype, not a production-ready product.**

本項目為早期技術驗證原型，只完成工業場景文字／短音頻／靜態圖像三模態底層演算，**並非商業完備成品**，存在功能局限。歡迎下載測試、提交反饋協助迭代打磨。

In plain terms:
- ✅ The **architecture works** — Kuramoto oscillator fields classifying industrial intent at sub-2ms
- ✅ The **338 bundled test cases pass 100%** — within the specific industrial scenarios they cover
- ❌ It is **not a general-purpose NLU engine** — unknown classifications are expected outside the covered domain
- ❌ Audio uses **synthesized input only** — real microphone pipeline is Phase 2B
- ❌ **No hardware integration** yet — PC software layer only

---

## Why Kuramoto Oscillators Instead of Transformers

Transformers are the default. We chose not to use them — deliberately.

| Dimension | Transformer / LLM | This Engine (PTCF) |
|-----------|:-----------------:|:------------------:|
| Complexity | O(n²) attention | **O(n) linear** |
| Hardware | Multi-GPU cluster | **Any CPU, including Pi** |
| Inference latency | 300–2000ms (cloud) | **< 2ms on-device** |
| New domain adaptation | Full fine-tune required | **Zero retraining** |
| Explainability | Black box | **Phase trajectory is auditable** |
| Idle power | GPU VRAM always occupied | **Frozen when idle** |

The core insight: **language intent is a synchronization problem, not a prediction problem.**

We model it with Kuramoto oscillators — the same mathematics behind firefly synchrony, cardiac pacemaker coupling, and neural binding. When semantic "phases" lock together, intent emerges. No weights. No gradient descent. No GPU.

---

## Architecture: Three Coupled Oscillator Fields

```
┌─────────────────────────────────────────────────────────────────┐
│                    kuramoto-intent Engine                        │
│                                                                  │
│  ┌──────────────┐    ┌──────────────┐    ┌──────────────┐       │
│  │  Text Field  │    │  Reasoning   │    │ Visual/Audio │       │
│  │  (PTCF)      │◄──►│  Field       │◄──►│  Field       │       │
│  │              │    │  (Kuramoto)  │    │  (MFCC/CLIP) │       │
│  │  Semantic    │    │              │    │              │       │
│  │  Phase       │    │  R, S,       │    │  band_power  │       │
│  │  Clusters    │    │  band_power  │    │  → R, S      │       │
│  └──────────────┘    └──────────────┘    └──────────────┘       │
│         │                   │                   │               │
│         └───────────────────┴───────────────────┘               │
│                         κ = 0.3                                  │
│                   (text-dominant coupling)                       │
│                             │                                    │
│                             ▼                                    │
│              IntentClassifier (unified decision)                 │
│         { intent, confidence, fallback_mode, R, S }             │
└─────────────────────────────────────────────────────────────────┘
```

| Field | Module | Input | Output |
|-------|--------|-------|--------|
| Text Semantic Field | `IntentClassifier` + PTCF semantic phase clusters | Natural language | Intent label + confidence |
| Kuramoto Reasoning Field | `PhaseMapper` (8 virtual oscillators) | Feature vectors | R / S / band_power |
| Visual / Audio Field | `CLIPDetector` / `AudioSampler` + `MFCCPhaseMapper` | Image / Audio | band_power → phase injection |

**κ = 0.3**: visual/audio fields influence the reasoning field at 30% weight. Text dominates. Adjustable per deployment context.

---

## Environment Requirements

| Requirement | Details |
|-------------|---------|
| OS | **Windows 10/11** (primary tested platform) |
| Python | **3.8 – 3.11** (3.11 recommended) |
| GPU | ❌ Not required — CPU only |
| Cloud API | ❌ Not required — fully offline |
| Core dependency | `numpy` only (for text + audio modes) |
| Vision mode | `Pillow`, `opencv-python`, `clip-anytorch`, `torch` (optional) |

> ⚠️ macOS / Linux compatibility is untested. PRs welcome.

---

## Quick Start

```bash
git clone https://github.com/leung200303-cloud/kuramoto-intent
cd kuramoto-intent
pip install -e .
```

### Demo 1 — Text only (no extra dependencies)

```bash
python demo.py
```

### Demo 2 — Audio (numpy only)

```bash
python v1.03-dev/test/audio_poc/test_audio_mock_loop.py
```

### Demo 3 — Full multimodal (requires Pillow)

```bash
python demo.py --full
```

**Expected output (Demo 1):**
```
============================================================
  kuramoto-intent  v1.03-dev
  Dual Kuramoto Multi-Modal Coupled Field Engine
============================================================

  TEXT INTENT CLASSIFICATION
  Input                            Intent                   Conf    ms
  啟動傳送帶                         device_control          0.400   0.9ms
  顯示Kuramoto參數                   memory_read             0.280   0.5ms
  記錄巡檢結果正常                     memory_write            0.200   0.2ms
  同之前一樣啦                        clarification_needed    0.280   1.7ms
  stop the conveyor belt           device_control          0.280   0.2ms
  立即暫停所有设备                     device_control          0.400   0.2ms

  AUDIO → MFCC → PHASE → INTENT
  啟動傳送帶 [clean SNR~40dB]          device_control          1.2ms
  緊急停止所有設備 [factory SNR~15dB]   device_control          1.0ms
  顯示Kuramoto參數 [far-field SNR~5dB] memory_read             1.1ms
```

---

## What Works (Covered Scope)

✅ **Text intent classification — 4 industrial intent classes:**
- `device_control` — activate/stop/pause equipment
- `memory_read` — query parameters, logs, status
- `memory_write` — record inspection results, store configs
- `clarification_needed` — ambiguous or context-dependent requests

✅ **Trilingual input** — Cantonese / Mandarin / English (industrial vocabulary)

✅ **Audio noise robustness** — synthesized input at 3 SNR levels (SNR ~40dB clean / ~15dB factory / ~5dB far-field)

✅ **Vision coupling** — synthetic image → Kuramoto phase → intent modulation (κ=0.3)

✅ **Batch regression** — one command runs 338 test cases, outputs Markdown report:
```bash
python v1.03-dev/test/run_all_tests.py
```

---

## What Does NOT Work Yet (Known Limitations)

❌ **No adaptive learning** — patterns are hand-crafted rules. No automatic weight adjustment from samples.

❌ **Audio: synthesized only** — `AudioSampler` uses numpy-synthesized sine waves. Real microphone pipeline (sounddevice + multi-speaker ASR) is Phase 2B.

❌ **No embedded hardware** — ESP32 / PLC / robot arm integration deferred to Phase 3 (post-funding hardware procurement).

❌ **Narrow domain coverage** — optimized for industrial equipment commands. General conversation, long-form text, and out-of-domain queries will produce `unknown` or low-confidence outputs. This is expected behaviour, not a bug.

❌ **No production tooling** — no retry logic, no persistent logging, no monitoring dashboards.

❌ **macOS / Linux** — untested. Core text classification should work cross-platform; audio/vision may need path adjustments.

---

## Benchmark Results

> All numbers produced on a local Windows CPU. No GPU. No cloud. Reproducible with bundled test scripts.

### Text Intent (338 bundled industrial test cases)

| Test Suite | Score | Notes |
|-----------|:-----:|-------|
| P1 Standard 48-item | **48/48 = 100%** | Covers all 4 intent classes, 12 cases each |
| 30-round stress test | **27/30 = 90%** | Long multi-turn Cantonese dialogue |
| 28-round biz demo | **27/28 = 96.4%** | Mixed technical + operational queries |
| 25-round wild input | **25/25 = 100%** | Non-`unknown` rate; domain accuracy ~76% |
| Trilingual 20-round | **20/20 = 100%** | Cantonese / Mandarin / English |

### Audio (synthesized input — PoC only)

| Test Suite | Score | Latency |
|-----------|:-----:|:-------:|
| Noise boundary Cat A (SNR ~40dB) | **80/80 = 100%** | 1.0ms avg |
| Noise boundary Cat B (SNR ~15dB) | **80/80 = 100%** | 1.0ms avg |
| Noise boundary Cat C (SNR ~5dB) | **80/80 = 100%** | 1.0ms avg |
| 50-round closed-loop mock | **50/50 = 100%** | 1.0ms avg |
| Full MFCC chain latency | — | **2.0ms avg** |

> ⚠️ Audio input is programmatically synthesized (sine waves + harmonics + Gaussian noise). These numbers demonstrate that the Kuramoto field can learn semantic phase clusters from MFCC features — **not** that the system handles arbitrary real-world speech.

### Batch Regression (one command)

```
P1 Text Intent 48-item:        48/48   = 100.0% ✅
Audio Noise Boundary (A/B/C): 240/240  = 100.0% ✅
Audio Mock Closed-Loop 50-rd:  50/50   = 100.0% ✅
─────────────────────────────────────────────────
Total:                        338/338  = 100.0% ✅
```

**What "100%" means here:** these 338 cases cover a specific set of industrial equipment-control scenarios. It does **not** mean the engine handles all possible inputs correctly.

---

## Module Structure

```
kuramoto-intent/
├── demo.py                           ← Start here
├── pyproject.toml
├── v1.03-dev/
│   ├── src/
│   │   ├── intent_classifier.py      # Core: PTCF semantic phase clusters
│   │   ├── image_phase/
│   │   │   ├── clip_detector.py      # CLIP open-vocabulary detector
│   │   │   ├── image_sampler.py      # Image → Kuramoto features
│   │   │   ├── phase_mapper.py       # Features → R / S / band_power
│   │   │   ├── multimodal_coupler.py # κ-weighted field coupling
│   │   │   ├── object_detector.py    # 3-layer perception pipeline
│   │   │   ├── video_sampler.py      # Video frame sampling
│   │   │   └── image_memory_node.py  # Image memory tree
│   │   └── audio_phase/
│   │       ├── audio_sampler.py      # Pure numpy MFCC (no librosa)
│   │       └── mfcc_phase_mapper.py  # Audio → phase field → intent
│   └── test/
│       ├── run_all_tests.py          # Full regression (338 rounds)
│       ├── p1_intent_48_pure_test.py
│       ├── audio_poc/
│       │   ├── test_audio_latency.py
│       │   ├── test_audio_noise_boundary.py
│       │   └── test_audio_mock_loop.py
│       └── image_poc/
│           ├── test_closed_loop_mock.py
│           └── test_clip_boundary.py
└── docs/
    ├── AUDIO_TEST_REPORT.md          # Full audio PoC test report
    ├── VISION_TEST_REPORT.md         # Full vision PoC test report
    ├── MULTIMODAL_FUSION_TECHNICAL.md
    ├── BRANCH_COMMIT_HISTORY.md
    └── BIZ_DEMO_README.md
```

---

## Common Issues (Q&A)

**Q: I get `ModuleNotFoundError: No module named 'intent_classifier'`**
```bash
# Make sure you're running from the repo root, not from v1.03-dev/
cd kuramoto-intent
python demo.py          # ✅
# NOT: cd v1.03-dev && python ../demo.py
```

**Q: Vision demo crashes with CLIP model download error**
> CLIP downloads ViT-B/32 (~354MB) on first run to `~/.cache/clip/`. If download fails due to network, run text-only mode first: `python demo.py` (without `--full`).

**Q: Audio intent shows `unknown` on my custom text**
> Audio classification currently relies on the bundled industrial vocabulary. Out-of-domain text will return `unknown` or low-confidence — this is expected. Add patterns to `src/intent_classifier.py` semantic phase clusters to extend coverage.

**Q: `stop the machine` → `unknown`**
> English pattern coverage is limited to `stop/start/pause/activate + conveyor/belt/arm/robot/motor/device/machine`. Extend `_SEMANTIC_PHASE_CLUSTERS["設備控制相位簇"]["patterns"]` for additional vocabulary.

**Q: Results differ between runs**
> The engine is deterministic for pure text input. Audio results may vary slightly due to synthesized noise randomness (Gaussian `np.random`). Set `np.random.seed(42)` before your test loop for reproducible audio results.

---

## Roadmap

| Phase | Scope | Status |
|-------|-------|:------:|
| **1A** Text semantic field | PTCF, 4-intent, Cantonese/Mandarin/English | ✅ `495cdb3` |
| **1B** Visual field | CLIP, 3-layer pipeline, screenshot | ✅ `3936cd6` |
| **1C** Audio field | numpy MFCC, noise boundary, 50-round loop | ✅ `7ecec16` |
| **2A** Boundary hardening | 4 edge-case fixes, batch regression, full docs | ✅ `1fd71da` |
| **2B** Real speech | Mozilla Common Voice zh-HK, multi-speaker, sounddevice | 🔲 Planned |
| **2B** Adaptive learning | Auto pattern weight adjustment, sample-driven tuning | 🔲 Planned |
| **3** Hardware integration | Real camera/mic/PLC/robot arm (post-funding) | 🔲 Post-funding |

---

## Contributing

Issues and PRs welcome. Especially useful:
- Test cases from domains not currently covered (general conversation, non-Cantonese languages, out-of-domain)
- Audio results from real microphone input
- Embedded platform (Raspberry Pi, ESP32, Jetson Nano) compatibility reports
- macOS / Linux compatibility fixes

When filing an issue, please include:
1. OS + Python version
2. Which demo script you ran (`demo.py` / `test_audio_mock_loop.py` / etc.)
3. Full error output or screenshot
4. Input text / audio parameters if classification was unexpected

---

## Three Engineering Contributions Worth Noting

During audio PoC development, three boundary condition bugs in the multi-modal scoring system were identified and fixed. Documented in [`docs/MULTIMODAL_FUSION_TECHNICAL.md`](docs/MULTIMODAL_FUSION_TECHNICAL.md).

1. **Score Cap kills multi-pattern advantage** — `min(score, 1.0)` made 4 pattern hits equal to 2 hits. Fixed with semantic tiebreak.
2. **RS band-power boost cross-domain leak** — audio-domain beta-band boost leaked into pure-text classification via default `band_power={beta: 0.50}`. Fixed with `has_multimodal_labels` guard.
3. **Dict insertion order decides ties** — `max(scores, key=scores.get)` is non-deterministic on equal scores. Fixed by eliminating ties at the source.

---

## Locked Parameters (v1.03 sealed)

```python
threshold  = 0.3    # intent output confidence floor
gamma_tau  = 0.3    # PTCF time constant
kappa_0    = 7.5    # Kuramoto initial coupling strength
D0         = 0.005  # diffusion coefficient
k_S        = 4.0    # semantic tension amplification
kappa      = 0.3    # multimodal coupling coefficient
```

---

## License

MIT

---

## Citation

```bibtex
@software{kuramoto_intent_2026,
  title   = {kuramoto-intent: Dual Kuramoto Multi-Modal Coupled Field Engine},
  year    = {2026},
  note    = {https://github.com/leung200303-cloud/kuramoto-intent},
  version = {v1.0-alpha}
}
```

---

*Built on local CPU. No cloud. No GPU. No pre-trained weights for the core engine.*  
*The math is old. The application is new. The limitations are real.*
