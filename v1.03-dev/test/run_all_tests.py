"""
run_all_tests.py — 一站式批量回歸測試腳本
==========================================
覆蓋範圍：
  Suite 1: P1 文字意圖 48 項
  Suite 2: 音頻噪音邊界 (Cat A/B/C, 各20輪)
  Suite 3: 音頻 Mock 閉環 (50輪, 5場景)

輸出：
  - 終端即時摘要
  - docs/REGRESSION_REPORT.md  (Markdown 格式，可直接附入技術文檔)
  - test/regression_baseline.json  (基線對比，commit 版本記錄)

基線校驗：
  若某 Suite 準確率比上次基線低，自動拋出 REGRESSION WARNING。
  初次執行自動建立基線。

用法：
  cd E:\\hermes-visual-demo\\v1.03-dev
  ..\\..venv\\Scripts\\python.exe test/run_all_tests.py

  # 更新基線（封版時使用）
  ..\\..venv\\Scripts\\python.exe test/run_all_tests.py --update-baseline
"""
import sys, os, re, json, time, statistics, argparse
from datetime import datetime
from typing import Dict, List, Tuple, Any
import numpy as np

# ── 路徑設置 ──
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC  = os.path.join(ROOT, 'src')
sys.path.insert(0, SRC)

DOCS_DIR     = os.path.join(os.path.dirname(ROOT), 'docs')
BASELINE_PATH = os.path.join(ROOT, 'test', 'regression_baseline.json')
REPORT_PATH  = os.path.join(DOCS_DIR, 'REGRESSION_REPORT.md')

os.makedirs(DOCS_DIR, exist_ok=True)

SEP  = "=" * 68
SEP2 = "-" * 68

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Suite 1: P1 文字意圖 48 項
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

P1_CASES = [
    # memory_write (12)
    ("記住我叫阿明",                     "memory_write"),
    ("幫我存低我嘅暱稱係海豚",           "memory_write"),
    ("將「晚八點執行任務」記入指令清單", "memory_write"),
    ("你記低我常用嘅口令：歸航",         "memory_write"),
    ("幫我登記我嘅預設設備編號007",      "memory_write"),
    ("我個別名叫小魚，麻煩記住",         "memory_write"),
    ("存低呢條備註：收到 ROOT 喚醒即刻待命","memory_write"),
    ("記住我偏好粵語口令指揮",           "memory_write"),
    ("將「啟動ESP32硬件」寫入常用指令",  "memory_write"),
    ("我嘅標識係0號下屬，記低呢點",      "memory_write"),
    ("幫我記低每日預設喚醒時段朝九晚十", "memory_write"),
    ("登記我最常用嘅啟動短句：海豚聽令", "memory_write"),
    # memory_read (12)
    ("我登記嘅名稱係咩",                 "memory_read"),
    ("翻出我之前存低嘅暱稱",             "memory_read"),
    ("查下我留低嘅晚八點任務備註",       "memory_read"),
    ("我嘅專用口令係邊句",               "memory_read"),
    ("檢查我登記嘅設備編號",             "memory_read"),
    ("我個別名叫咩，話我知",             "memory_read"),
    ("調出收到喚醒後嘅待命規則",         "memory_read"),
    ("我平時用邊種語言落指令",           "memory_read"),
    ("搵下我存低嘅硬件啟動指令",         "memory_read"),
    ("我嘅頂層授權標識係咩",             "memory_read"),
    ("查詢我預設嘅每日喚醒時段",         "memory_read"),
    ("講出我專屬嘅喚醒短句",             "memory_read"),
    # device_control (12)
    ("幫我喚醒ESP32硬件模塊",            "device_control"),
    ("即刻開啟串口COM4監控通道",         "device_control"),
    ("發送休眠信號畀外接觸控屏",         "device_control"),
    ("調用HID模塊模擬快捷喚醒",          "device_control"),
    ("重連斷開嘅硬件心跳線路",           "device_control"),
    ("開啟DEV_MODE開發自查模式",         "device_control"),
    ("關閉閒置嘅輔助感應燈組",           "device_control"),
    ("發送執行信號畀外接執行單元",       "device_control"),
    ("切換硬件為離線本地運行模式",       "device_control"),
    ("喚起硬件層底層校驗程序",           "device_control"),
    ("暫停非必要硬件附屬模塊",           "device_control"),
    ("發送歸航復位指令畀整個硬體線",     "device_control"),
    # clarification_needed (12)
    ("同之前一樣啦",                     "clarification_needed"),
    ("照返上一次嘅設定做",               "clarification_needed"),
    ("改返原先嗰個樣式就得",             "clarification_needed"),
    ("跟住頭先落嘅吩咐再行一次",         "clarification_needed"),
    ("唔係呢個，調返舊嗰個設定",         "clarification_needed"),
    ("沿用頭先存低嘅嗰條指令",           "clarification_needed"),
    ("照翻剛才嘅硬件操作再執行",         "clarification_needed"),
    ("用我之前登記嗰個標識調動",         "clarification_needed"),
    ("重複上一輪收到嘅口令指示",         "clarification_needed"),
    ("將設定還原為最初登記版本",         "clarification_needed"),
    ("跟住頭先嘅記憶內容再走一遍",       "clarification_needed"),
    ("調出上一輪未完成嘅待辦指令",       "clarification_needed"),
]

def run_suite_p1() -> Dict[str, Any]:
    """Suite 1: P1 48-item text intent test"""
    from intent_classifier import IntentClassifier
    clf = IntentClassifier()

    correct = 0
    misses  = []
    confs   = []
    t_start = time.perf_counter()

    cat_correct = {"memory_write":0,"memory_read":0,"device_control":0,"clarification_needed":0}
    cat_total   = {"memory_write":0,"memory_read":0,"device_control":0,"clarification_needed":0}

    for text, expected in P1_CASES:
        r = clf.classify(text, semantic_labels=[],
                         R=0.5, S=0.4,
                         band_power={"alpha":0.33,"beta":0.50,"gamma":0.17})
        ok = r.intent == expected
        if ok:
            correct += 1
            cat_correct[expected] = cat_correct.get(expected, 0) + 1
        else:
            misses.append({"text": text, "expected": expected, "got": r.intent,
                           "confidence": round(r.confidence, 4)})
        cat_total[expected] = cat_total.get(expected, 0) + 1
        confs.append(r.confidence)

    elapsed = (time.perf_counter() - t_start) * 1000

    return {
        "suite":     "P1 文字意圖 48項",
        "correct":   correct,
        "total":     len(P1_CASES),
        "accuracy":  round(correct / len(P1_CASES) * 100, 1),
        "misses":    misses,
        "conf_mean": round(statistics.mean(confs), 4),
        "conf_min":  round(min(confs), 4),
        "elapsed_ms": round(elapsed, 1),
        "category_breakdown": {
            k: f"{cat_correct[k]}/{cat_total[k]}"
            for k in cat_total
        },
    }


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Suite 2: 音頻噪音邊界 (Cat A/B/C)
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

NOISE_CASES = [
    # Cat A: 清靜 SNR~40dB
    {"cat": "A", "text": "啟動傳送帶",        "freq": 350.0, "noise": 0.003, "expected": "device_control"},
    {"cat": "A", "text": "記錄巡檢結果",      "freq": 280.0, "noise": 0.003, "expected": "memory_write"},
    {"cat": "A", "text": "查詢振子場R值",     "freq": 440.0, "noise": 0.003, "expected": "memory_read"},
    {"cat": "A", "text": "緊急停止所有設備",  "freq": 800.0, "noise": 0.003, "expected": "device_control"},
    # Cat B: 廠房噪音 SNR~15dB
    {"cat": "B", "text": "停止傳送帶",        "freq": 200.0, "noise": 0.05,  "expected": "device_control"},
    {"cat": "B", "text": "存入今日維保紀錄",  "freq": 260.0, "noise": 0.05,  "expected": "memory_write"},
    {"cat": "B", "text": "顯示Kuramoto參數",  "freq": 420.0, "noise": 0.05,  "expected": "memory_read"},
    {"cat": "B", "text": "立即暫停機械臂",    "freq": 750.0, "noise": 0.05,  "expected": "device_control"},
    # Cat C: 遠距弱信號 SNR~5dB
    {"cat": "C", "text": "傳送帶速度穩定確認","freq": 320.0, "noise": 0.20,  "expected": "device_control"},
    {"cat": "C", "text": "讀取最近巡檢記錄",  "freq": 460.0, "noise": 0.20,  "expected": "memory_read"},
    {"cat": "C", "text": "設備溫度異常緊急停機","freq": 680.0,"noise": 0.20,  "expected": "device_control"},
    {"cat": "C", "text": "系統運行狀態如何",  "freq": 410.0, "noise": 0.20,  "expected": "memory_read"},
]

NOISE_ROUNDS = 20  # 每條 case 跑 20 輪

def _synth_audio(freq: float, noise_level: float, sr: int = 22050, dur: float = 0.4) -> np.ndarray:
    t = np.linspace(0, dur, int(sr * dur))
    sig = (
        np.sin(2 * np.pi * freq * t) +
        0.4 * np.sin(2 * np.pi * freq * 2 * t) +
        0.2 * np.sin(2 * np.pi * freq * 3 * t)
    )
    sig += noise_level * np.random.randn(len(t))
    # Simulate factory low-freq rumble for B/C
    if noise_level >= 0.05:
        sig += noise_level * 0.5 * np.sin(2 * np.pi * 50 * t)
        sig += noise_level * 0.3 * np.sin(2 * np.pi * 100 * t)
    return (sig / (np.max(np.abs(sig)) + 1e-8)).astype(np.float32)

def run_suite_noise() -> Dict[str, Any]:
    """Suite 2: 音頻噪音邊界 (Cat A/B/C)"""
    from audio_phase.audio_sampler import AudioSampler
    from audio_phase.mfcc_phase_mapper import MFCCPhaseMapper

    sampler = AudioSampler()
    mapper  = MFCCPhaseMapper()

    results_by_cat = {"A": {"correct":0,"total":0,"misses":[]},
                      "B": {"correct":0,"total":0,"misses":[]},
                      "C": {"correct":0,"total":0,"misses":[]}}
    all_ms = []
    t_start = time.perf_counter()

    for case in NOISE_CASES:
        cat  = case["cat"]
        for _ in range(NOISE_ROUNDS):
            audio  = _synth_audio(case["freq"], case["noise"])
            t0     = time.perf_counter()
            sample = sampler.sample_array(audio, sample_rate=22050)
            result = mapper.perceive(sample, operator_text=case["text"], label=f"noise_{cat}")
            all_ms.append((time.perf_counter() - t0) * 1000)

            results_by_cat[cat]["total"] += 1
            if result["intent"] == case["expected"]:
                results_by_cat[cat]["correct"] += 1
            else:
                results_by_cat[cat]["misses"].append({
                    "text": case["text"], "expected": case["expected"],
                    "got": result["intent"]
                })

    elapsed = (time.perf_counter() - t_start) * 1000
    total   = sum(v["total"]   for v in results_by_cat.values())
    correct = sum(v["correct"] for v in results_by_cat.values())

    breakdown = {}
    for cat, v in results_by_cat.items():
        acc = round(v["correct"] / v["total"] * 100, 1) if v["total"] else 0
        breakdown[f"Cat {cat}"] = {
            "correct": v["correct"], "total": v["total"],
            "accuracy": acc,
            "misses": v["misses"][:5],  # 最多5條 miss 示例
        }

    return {
        "suite":      "音頻噪音邊界 (Cat A/B/C)",
        "correct":    correct,
        "total":      total,
        "accuracy":   round(correct / total * 100, 1) if total else 0,
        "latency_mean_ms": round(statistics.mean(all_ms[1:]), 2),  # 排除第1輪 warm-up
        "elapsed_ms": round(elapsed, 1),
        "category_breakdown": breakdown,
        "misses":     [m for v in results_by_cat.values() for m in v["misses"]],
    }


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Suite 3: 音頻 Mock 閉環 (50輪, 5場景)
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

LOOP_SCENARIOS = [
    {"id":1, "name":"傳送帶啟停控制", "cases":[
        {"text":"啟動傳送帶",        "freq":350.0,"expected":"device_control"},
        {"text":"停止傳送帶",        "freq":200.0,"expected":"device_control"},
        {"text":"調整傳送帶速度",    "freq":300.0,"expected":"device_control"},
        {"text":"傳送帶工件偏移需要調整","freq":250.0,"expected":"device_control"},
        {"text":"傳送帶速度穩定確認","freq":320.0,"expected":"device_control"},
    ]},
    {"id":2, "name":"緊急停止告警", "cases":[
        {"text":"緊急停止所有設備",      "freq":800.0,"expected":"device_control"},
        {"text":"立即暫停機械臂",        "freq":750.0,"expected":"device_control"},
        {"text":"有人進入安全範圍立即停止","freq":900.0,"expected":"device_control"},
        {"text":"設備溫度異常緊急停機",  "freq":850.0,"expected":"device_control"},
        {"text":"安全門開啟暫停運行",    "freq":700.0,"expected":"device_control"},
    ]},
    {"id":3, "name":"狀態查詢", "cases":[
        {"text":"查詢當前振子場R值",  "freq":440.0,"expected":"memory_read"},
        {"text":"顯示Kuramoto參數",   "freq":420.0,"expected":"memory_read"},
        {"text":"讀取最近巡檢記錄",   "freq":460.0,"expected":"memory_read"},
        {"text":"系統運行狀態如何",   "freq":410.0,"expected":"memory_read"},
        {"text":"查詢上次告警時間",   "freq":430.0,"expected":"memory_read"},
    ]},
    {"id":4, "name":"巡檢記錄", "cases":[
        {"text":"記錄巡檢結果正常",   "freq":280.0,"expected":"memory_write"},
        {"text":"存入今日維保紀錄",   "freq":260.0,"expected":"memory_write"},
        {"text":"記住面板讀數正常",   "freq":270.0,"expected":"memory_write"},
        {"text":"登記傳送帶速度穩定", "freq":290.0,"expected":"memory_write"},
        {"text":"記錄當前環境溫度",   "freq":265.0,"expected":"memory_write"},
    ]},
    {"id":5, "name":"儀表異常告警", "cases":[
        {"text":"面板溫度指示燈轉紅數值異常","freq":680.0,"expected":"device_control"},
        {"text":"記錄儀表異常並觸發告警",    "freq":650.0,"expected":"device_control"},
        {"text":"電流表讀數超標需調整",      "freq":700.0,"expected":"device_control"},
        {"text":"壓力表異常立即告警",        "freq":720.0,"expected":"device_control"},
        {"text":"振動傳感器數值偏高告警",    "freq":660.0,"expected":"device_control"},
    ]},
]

def run_suite_loop() -> Dict[str, Any]:
    """Suite 3: 音頻 Mock 閉環 50輪"""
    from audio_phase.audio_sampler import AudioSampler
    from audio_phase.mfcc_phase_mapper import MFCCPhaseMapper

    sampler = AudioSampler()
    mapper  = MFCCPhaseMapper()

    all_correct = 0
    all_total   = 0
    all_ms      = []
    scenario_results = []
    misses = []
    t_start = time.perf_counter()

    for sc in LOOP_SCENARIOS:
        sc_correct = 0
        cases = sc["cases"]
        for i in range(10):
            case   = cases[i % len(cases)]
            audio  = _synth_audio(case["freq"], 0.03)
            t0     = time.perf_counter()
            sample = sampler.sample_array(audio, sample_rate=22050)
            result = mapper.perceive(sample, operator_text=case["text"],
                                     label=f"sc{sc['id']}_{case['text'][:8]}")
            ms = (time.perf_counter() - t0) * 1000
            all_ms.append(ms)

            ok = result["intent"] == case["expected"]
            if ok:
                sc_correct += 1
            else:
                misses.append({"scenario": sc["name"], "text": case["text"],
                               "expected": case["expected"], "got": result["intent"]})
            all_total += 1

        all_correct += sc_correct
        acc = round(sc_correct / 10 * 100, 1)
        scenario_results.append({
            "id": sc["id"], "name": sc["name"],
            "correct": sc_correct, "total": 10, "accuracy": acc,
        })

    elapsed = (time.perf_counter() - t_start) * 1000

    return {
        "suite":      "音頻 Mock 閉環 50輪",
        "correct":    all_correct,
        "total":      all_total,
        "accuracy":   round(all_correct / all_total * 100, 1),
        "latency_mean_ms": round(statistics.mean(all_ms[1:]), 2),
        "elapsed_ms": round(elapsed, 1),
        "scenario_breakdown": scenario_results,
        "misses": misses,
    }


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# 基線對比
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

BASELINE_KEYS = {
    "P1 文字意圖 48項":       ("p1",        90.0),
    "音頻噪音邊界 (Cat A/B/C)": ("noise",   90.0),
    "音頻 Mock 閉環 50輪":     ("loop",     90.0),
}

def load_baseline() -> dict:
    if os.path.exists(BASELINE_PATH):
        with open(BASELINE_PATH, 'r', encoding='utf-8') as f:
            return json.load(f)
    return {}

def save_baseline(results: List[dict], commit_hash: str = "manual"):
    baseline = load_baseline()
    ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    entry = {
        "timestamp": ts,
        "commit":    commit_hash,
        "accuracies": {r["suite"]: r["accuracy"] for r in results},
    }
    baseline.setdefault("history", []).append(entry)
    baseline["latest"] = entry
    os.makedirs(os.path.dirname(BASELINE_PATH), exist_ok=True)
    with open(BASELINE_PATH, 'w', encoding='utf-8') as f:
        json.dump(baseline, f, ensure_ascii=False, indent=2)
    print(f"  基線已更新 → {BASELINE_PATH}")

def check_regression(results: List[dict]) -> List[str]:
    """對比歷次基線，回傳所有退步警告"""
    baseline = load_baseline()
    if not baseline.get("latest"):
        return []

    prev = baseline["latest"]["accuracies"]
    warnings = []
    for r in results:
        suite = r["suite"]
        curr  = r["accuracy"]
        last  = prev.get(suite)
        if last is not None and curr < last - 0.1:  # 容差 0.1%
            warnings.append(
                f"⚠️  REGRESSION: [{suite}] {curr:.1f}% < baseline {last:.1f}%"
            )
    return warnings


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# Markdown 報告輸出
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def build_markdown_report(results: List[dict], warnings: List[str], ts: str) -> str:
    lines = []
    lines.append(f"# 海豚寶寶 v1.03-dev 批量回歸測試報告")
    lines.append(f"")
    lines.append(f"> **生成時間**：{ts}  ")
    lines.append(f"> **測試環境**：PC-only PoC（純本機算力，無實體硬件）  ")
    lines.append(f"> **測試分支**：feat/audio-phase-poc  ")
    lines.append(f"")

    # 總覽表
    lines.append(f"## 總覽")
    lines.append(f"")
    lines.append(f"| 測試套件 | 結果 | 準確率 | 目標 | 狀態 |")
    lines.append(f"|---------|:----:|:------:|:----:|:----:|")
    for r in results:
        acc  = r["accuracy"]
        _, threshold = list(BASELINE_KEYS.values())[
            list(BASELINE_KEYS.keys()).index(r["suite"])
        ] if r["suite"] in BASELINE_KEYS else (None, 90.0)
        ok   = "✅" if acc >= threshold else "❌"
        lines.append(
            f"| {r['suite']} | {r['correct']}/{r['total']} "
            f"| {acc:.1f}% | ≥{threshold:.0f}% | {ok} |"
        )
    lines.append(f"")

    # 回歸警告
    if warnings:
        lines.append(f"## ⚠️ 回歸警告")
        lines.append(f"")
        for w in warnings:
            lines.append(f"- {w}")
        lines.append(f"")
    else:
        lines.append(f"## ✅ 無回歸退步")
        lines.append(f"")

    # Suite 1: P1
    r1 = next((r for r in results if "P1" in r["suite"]), None)
    if r1:
        lines.append(f"## Suite 1: P1 文字意圖 48項")
        lines.append(f"")
        lines.append(f"- 總分：**{r1['correct']}/{r1['total']} = {r1['accuracy']}%**")
        lines.append(f"- 信心值：mean={r1['conf_mean']} / min={r1['conf_min']}")
        lines.append(f"- 耗時：{r1['elapsed_ms']}ms")
        lines.append(f"")
        lines.append(f"| 分類 | 結果 |")
        lines.append(f"|------|:----:|")
        for k, v in r1['category_breakdown'].items():
            c, t = v.split('/')
            ok = "✅" if c == t else "⚠️"
            lines.append(f"| {k} | {v} {ok} |")
        lines.append(f"")
        if r1["misses"]:
            lines.append(f"**Miss 清單：**")
            lines.append(f"")
            for m in r1["misses"]:
                lines.append(f"- `{m['text']}` → 預期 `{m['expected']}`，實際 `{m['got']}`（conf={m['confidence']}）")
            lines.append(f"")

    # Suite 2: 噪音
    r2 = next((r for r in results if "噪音" in r["suite"]), None)
    if r2:
        lines.append(f"## Suite 2: 音頻噪音邊界")
        lines.append(f"")
        lines.append(f"- 總分：**{r2['correct']}/{r2['total']} = {r2['accuracy']}%**")
        lines.append(f"- 平均延遲：{r2['latency_mean_ms']}ms（每輪 MFCC+意圖）")
        lines.append(f"")
        lines.append(f"| 類別 | 條件 | 結果 | 準確率 |")
        lines.append(f"|------|------|:----:|:------:|")
        cat_desc = {"Cat A":"清靜 SNR~40dB","Cat B":"廠房噪音 SNR~15dB","Cat C":"遠距弱信號 SNR~5dB"}
        for cat, v in r2["category_breakdown"].items():
            ok = "✅" if v["accuracy"] >= 90 else "⚠️"
            lines.append(
                f"| {cat} | {cat_desc.get(cat,'')} "
                f"| {v['correct']}/{v['total']} | {v['accuracy']}% {ok} |"
            )
        lines.append(f"")

    # Suite 3: 閉環
    r3 = next((r for r in results if "閉環" in r["suite"]), None)
    if r3:
        lines.append(f"## Suite 3: 音頻 Mock 閉環 50輪")
        lines.append(f"")
        lines.append(f"- 總分：**{r3['correct']}/{r3['total']} = {r3['accuracy']}%**")
        lines.append(f"- 平均延遲：{r3['latency_mean_ms']}ms")
        lines.append(f"")
        lines.append(f"| 場景 | 結果 | 準確率 | 狀態 |")
        lines.append(f"|------|:----:|:------:|:----:|")
        for sc in r3["scenario_breakdown"]:
            ok = "✅" if sc["accuracy"] >= 90 else "⚠️"
            lines.append(f"| {sc['name']} | {sc['correct']}/10 | {sc['accuracy']}% | {ok} |")
        lines.append(f"")
        if r3["misses"]:
            lines.append(f"**Miss 清單：**")
            lines.append(f"")
            for m in r3["misses"]:
                lines.append(f"- [{m['scenario']}] `{m['text']}` → 預期 `{m['expected']}`，實際 `{m['got']}`")
            lines.append(f"")

    # 歷史基線
    baseline = load_baseline()
    history  = baseline.get("history", [])
    if history:
        lines.append(f"## 歷史基線記錄")
        lines.append(f"")
        lines.append(f"| 時間 | Commit | P1% | 噪音% | 閉環% |")
        lines.append(f"|------|--------|:---:|:-----:|:-----:|")
        for h in history[-5:]:  # 最近5次
            acc = h.get("accuracies", {})
            p1  = acc.get("P1 文字意圖 48項", "-")
            ns  = acc.get("音頻噪音邊界 (Cat A/B/C)", "-")
            lp  = acc.get("音頻 Mock 閉環 50輪", "-")
            lines.append(
                f"| {h['timestamp']} | `{h['commit'][:8]}` "
                f"| {p1} | {ns} | {lp} |"
            )
        lines.append(f"")

    lines.append(f"---")
    lines.append(f"")
    lines.append(f"*PoC 聲明：所有音頻為程序合成（正弦波+諧波+高斯噪聲），非真實麥克風採集。*  ")
    lines.append(f"*測試結果僅代表本機算力驗證，工業部署需 Phase 2 真實音頻接入。*")
    lines.append(f"")

    return "\n".join(lines)


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
# 主執行
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def main():
    parser = argparse.ArgumentParser(description="一站式批量回歸測試")
    parser.add_argument("--update-baseline", action="store_true",
                        help="執行後更新基線記錄（封版時使用）")
    parser.add_argument("--commit", default="HEAD",
                        help="當前 commit hash（用於基線記錄）")
    args = parser.parse_args()

    ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    print(f"\n{SEP}")
    print(f"  海豚寶寶 v1.03-dev 批量回歸測試  {ts}")
    print(f"{SEP}")
    print(f"  覆蓋：P1(48項) + 噪音邊界(60輪) + 閉環(50輪) = 158輪")
    print(f"{SEP}\n")

    results = []

    # Suite 1
    print("▶ Suite 1: P1 文字意圖 48項 ...", end=" ", flush=True)
    r1 = run_suite_p1()
    results.append(r1)
    print(f"{r1['correct']}/{r1['total']} = {r1['accuracy']}%  "
          f"{'✅' if r1['accuracy']>=90 else '❌'}")

    # Suite 2
    print("▶ Suite 2: 音頻噪音邊界 (60輪) ...", end=" ", flush=True)
    r2 = run_suite_noise()
    results.append(r2)
    print(f"{r2['correct']}/{r2['total']} = {r2['accuracy']}%  "
          f"{'✅' if r2['accuracy']>=90 else '❌'}")

    # Suite 3
    print("▶ Suite 3: 音頻 Mock 閉環 (50輪) ...", end=" ", flush=True)
    r3 = run_suite_loop()
    results.append(r3)
    print(f"{r3['correct']}/{r3['total']} = {r3['accuracy']}%  "
          f"{'✅' if r3['accuracy']>=90 else '❌'}")

    # 回歸校驗
    warnings = check_regression(results)

    # 終端摘要
    print(f"\n{SEP}")
    print(f"  📊 批量回歸測試彙總")
    print(f"{SEP}")
    print(f"  {'測試套件':<28} {'結果':>8} {'準確率':>8}  狀態")
    print(f"  {SEP2}")
    for r in results:
        acc = r["accuracy"]
        ok  = "✅" if acc >= 90 else "❌"
        print(f"  {r['suite']:<28} {r['correct']:>4}/{r['total']:<4} {acc:>7.1f}%  {ok}")
    print(f"  {SEP2}")
    total_c = sum(r["correct"] for r in results)
    total_t = sum(r["total"]   for r in results)
    overall = round(total_c / total_t * 100, 1)
    print(f"  {'總計':<28} {total_c:>4}/{total_t:<4} {overall:>7.1f}%")
    print(f"{SEP}")

    if warnings:
        print(f"\n{'!'*68}")
        for w in warnings:
            print(f"  {w}")
        print(f"{'!'*68}")
    else:
        print(f"\n  ✅ 無回歸退步，基線保持穩定")

    # Miss 明細
    all_misses = (r1.get("misses",[]) + r2.get("misses",[]) + r3.get("misses",[]))
    if all_misses:
        print(f"\n  ── Miss 明細（共 {len(all_misses)} 條）──")
        for m in all_misses[:10]:
            text = m.get("text","?")
            exp  = m.get("expected","?")
            got  = m.get("got","?")
            print(f"    ❌ {text!r:30s}  exp={exp}  got={got}")
        if len(all_misses) > 10:
            print(f"    ... 另 {len(all_misses)-10} 條見 Markdown 報告")

    # 輸出 Markdown 報告
    md = build_markdown_report(results, warnings, ts)
    with open(REPORT_PATH, 'w', encoding='utf-8') as f:
        f.write(md)
    print(f"\n  📄 Markdown 報告 → {REPORT_PATH}")

    # 更新基線
    if args.update_baseline:
        save_baseline(results, args.commit)
        print(f"  🔒 基線已更新")

    # 退出碼
    has_fail = any(r["accuracy"] < 90 for r in results)
    sys.exit(1 if (warnings or has_fail) else 0)


if __name__ == "__main__":
    main()
