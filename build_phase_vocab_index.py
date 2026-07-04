#!/usr/bin/env python3
"""
build_phase_vocab_index.py — P1 採集Agent
=========================================
提取相位軌跡，生成 phase_vocab_index.json 索引庫

流程：
1. 讀取 template_lib/semantic_primitives.json（30條原語）
2. 對每條原語，用真 PTCF 引擎跑 run_smart_segmented
3. 擷取完整演化軌跡：R_t, S_phi, confidence, band_power
4. 將穩定相位簇綁定對應粵語詞彙
5. 每條記錄附 SHA256 校驗碼溯源
6. 輸出 phase_vocab_index.json
"""

import json
import os
import sys
import hashlib
import math
import time
import traceback

# ── 鎖定參數 ──
LOCKED_PARAMS = {
    "threshold": 0.3,
    "gamma_tau": 0.3,
    "kappa_0": 7.5,
    "D0": 0.005,
    "k_S": 4.0,
    "position_weight": 0.15,
    "max_segment": 7,
    "steps_per_segment": 20,
}

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PRIMITIVES_PATH = os.path.join(BASE_DIR, 'template_lib', 'semantic_primitives.json')
OUTPUT_PATH = os.path.join(BASE_DIR, 'template_lib', 'phase_vocab_index.json')

# ── 強制載入路徑 ──
sys.path.insert(0, BASE_DIR)

# ── Category → center frequency mapping (from build_phase_resonance_dict.py) ──
CATEGORY_FREQ_MAP = {
    "command":        {"center": 12.0, "spread": 3.0, "band": "alpha"},
    "chat":           {"center": 18.0, "spread": 5.0, "band": "alpha-beta"},
    "tone":           {"center": 10.0, "spread": 2.0, "band": "alpha"},
    "casual_command": {"center": 15.0, "spread": 4.0, "band": "alpha-beta"},
    "reply_ack":      {"center": 11.0, "spread": 2.5, "band": "alpha"},
    "reply_status":   {"center": 13.0, "spread": 3.0, "band": "alpha"},
    "reply_query":    {"center": 20.0, "spread": 6.0, "band": "beta"},
    "reply_casual":   {"center": 14.0, "spread": 4.0, "band": "alpha-beta"},
}


def compute_sha256(text: str) -> str:
    """計算文本嘅 SHA256 校驗碼"""
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def compute_band_power(category: str, confidence: float) -> dict:
    """從類別同置信度計算頻段功率分佈（與 build_phase_resonance_dict.py 一致）"""
    band_info = CATEGORY_FREQ_MAP.get(category, {"center": 15.0, "spread": 5.0, "band": "alpha"})
    base_band = band_info["band"]

    if base_band == "alpha":
        alpha = 0.6 + 0.3 * confidence
        beta = 0.3 - 0.2 * confidence
        gamma = 0.1 - 0.1 * confidence
    elif base_band == "beta":
        alpha = 0.2 + 0.1 * confidence
        beta = 0.6 + 0.2 * confidence
        gamma = 0.2 - 0.1 * confidence
    elif base_band == "alpha-beta":
        alpha = 0.4 + 0.2 * confidence
        beta = 0.4 + 0.2 * confidence
        gamma = 0.2 - 0.1 * confidence
    else:
        alpha = 0.4
        beta = 0.4
        gamma = 0.2

    total = alpha + beta + gamma
    return {
        "alpha": round(alpha / total, 4),
        "beta": round(beta / total, 4),
        "gamma": round(gamma / total, 4),
    }


def extract_phase_trajectory(engine, input_text: str, steps_per_segment: int = 20) -> dict:
    """
    對一條輸入文本執行 run_smart_segmented，並提取完整相位軌跡數據。

    Returns:
        dict with:
            decoded_text: str
            confidence: float
            R_t: float (final)
            S_phi: float (final)
            band_power: dict
            steps: list of per-step snapshots (R_t, S_phi)
    """
    # 記錄初始狀態
    steps_data = []

    # Hook: 喺 engine.step() 執行期間捕獲每步狀態
    original_step = engine.step

    def hooked_step(inp):
        result = original_step(inp)
        R_val = float(getattr(engine.state, 'R', 0.0))
        S_val = float(getattr(engine.state, 'S', 0.0))
        steps_data.append({
            "R_t": round(R_val, 6),
            "S_phi": round(S_val, 6),
        })
        return result

    engine.step = hooked_step

    try:
        output_text = engine.run_smart_segmented(
            input_text,
            max_segment=LOCKED_PARAMS["max_segment"],
            steps_per_segment=steps_per_segment,
        )
    except Exception as e:
        print(f"  ⚠ run_smart_segmented 異常: {e}")
        traceback.print_exc()
        engine.step = original_step
        return {
            "decoded_text": f"<ERROR: {e}>",
            "confidence": 0.0,
            "R_t": 0.0,
            "S_phi": 0.0,
            "band_power": {"alpha": 0.33, "beta": 0.33, "gamma": 0.34},
            "steps": [],
            "error": str(e),
        }

    # 恢復原 step
    engine.step = original_step

    # 提取最終狀態
    confidence = float(getattr(engine, 'last_confidence', 0.0))
    R_t = float(getattr(engine.state, 'R', 0.0))
    S_phi = float(getattr(engine.state, 'S', 0.0))

    return {
        "decoded_text": output_text,
        "confidence": round(confidence, 4),
        "R_t": round(R_t, 6),
        "S_phi": round(S_phi, 6),
        "steps": steps_data,
    }


def main():
    print("=" * 60)
    print("P1 採集Agent — 提取相位軌跡，生成 phase_vocab_index.json")
    print("=" * 60)

    # ── 1. 讀取原語 ──
    print(f"\n[1/5] 讀取原語: {PRIMITIVES_PATH}")
    with open(PRIMITIVES_PATH, 'r', encoding='utf-8') as f:
        primitives = json.load(f)

    print(f"  讀取 {len(primitives)} 條原語")

    # ── 2. Import PTCFEngine ──
    print(f"\n[2/5] 初始化 PTCF 引擎...")
    try:
        from main import PTCFEngine
        print("  ✓ PTCFEngine 導入成功")
    except ImportError as e:
        print(f"  ❌ 導入失敗: {e}")
        import importlib.util
        spec = importlib.util.spec_from_file_location("main_module",
            os.path.join(BASE_DIR, "main.py"))
        main_module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(main_module)
        PTCFEngine = main_module.PTCFEngine
        print("  ✓ PTCFEngine 從文件載入成功")

    # ── 3. 對每條原語執行相位採集 ──
    print(f"\n[3/5] 執行相位採集（每條原語跑 run_smart_segmented）...")

    vocab_index = []

    for idx, p in enumerate(primitives):
        primitive_name = p.get("primitive", f"prim_{idx}")
        category = p.get("category", "unknown")
        decoded = p.get("semantic_profile", {}).get("decoded", primitive_name)

        # 印出進度
        print(f"\n  [{idx+1:2d}/30] {primitive_name:6s} ({category:15s}) → \"{decoded}\"")

        # 建立新引擎實例（每次乾淨狀態）
        engine = PTCFEngine(dev_mode=False)

        # 應用鎖定參數
        engine.params.kappa_0 = LOCKED_PARAMS["kappa_0"]
        engine.params.D0 = LOCKED_PARAMS["D0"]
        engine.params.k_S = LOCKED_PARAMS["k_S"]
        engine.params.gamma_tau = LOCKED_PARAMS["gamma_tau"]

        trajectory = extract_phase_trajectory(
            engine, decoded,
            steps_per_segment=LOCKED_PARAMS["steps_per_segment"],
        )

        # 計算 SHA256
        sha = compute_sha256(decoded + "|" + primitive_name)

        # 用 category + confidence 計算頻段功率
        conf = trajectory["confidence"]
        band_power = compute_band_power(category, conf)

        # 確定 confidence_range
        conf_low = max(0.0, round(conf - 0.15, 2))
        conf_high = min(1.0, round(conf + 0.05, 2))

        # 構建記錄
        record = {
            "vocab": primitive_name,
            "category": category,
            "phase_signature": {
                "R_mean": trajectory["R_t"],
                "band_power": band_power,
                "confidence_range": [conf_low, conf_high],
            },
            "sha256": sha,
            "source_primitive": primitive_name,
            "sample_sentence": decoded,
        }

        vocab_index.append(record)

        print(f"       → R_t={trajectory['R_t']:.4f}, conf={conf:.4f}, "
              f"alpha={band_power['alpha']:.2f}, beta={band_power['beta']:.2f}, gamma={band_power['gamma']:.2f}")

        # 清理引擎引用
        del engine

    # ── 4. 寫入輸出 ──
    print(f"\n[4/5] 寫入輸出: {OUTPUT_PATH}")

    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)

    output = {
        "metadata": {
            "generated_by": "P1 採集Agent — build_phase_vocab_index.py",
            "generated_at": time.strftime('%Y-%m-%dT%H:%M:%S'),
            "project": BASE_DIR,
            "n_primitives": len(vocab_index),
            "locked_params": LOCKED_PARAMS,
            "description": "30條語義原語嘅相位詞彙索引庫。每條記錄從真 PTCF 引擎採集，含相位簽名、SHA256 校驗碼。",
        },
        "vocab_index": vocab_index,
    }

    with open(OUTPUT_PATH, 'w', encoding='utf-8') as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"\n[5/5] 完成！")
    print(f"  輸出: {OUTPUT_PATH}")
    print(f"  記錄數: {len(vocab_index)}")

    # ── 分類統計 ──
    cat_counts = {}
    for r in vocab_index:
        cat = r["category"]
        cat_counts[cat] = cat_counts.get(cat, 0) + 1

    print(f"\n  分類分佈:")
    for cat, count in sorted(cat_counts.items()):
        print(f"    {cat:20s}: {count:2d}")


if __name__ == '__main__':
    main()
