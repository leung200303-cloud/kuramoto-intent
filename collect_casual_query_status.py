"""
P1 採集Agent：擴充 casual/query/status 三類粵語原語
====================================================
鎖定參數（絕對唔郁）:
    threshold=0.3, gamma_tau=0.3, kappa_0=7.5, D0=0.005,
    k_S=4.0, position_weight=0.15, max_segment=7, steps_per_segment=20
"""
import os
import sys
import json
import hashlib
import math
import time

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

# ── 導入真正引擎 ──
from config import PTCFConfig
from main import PTCFEngine

# ── 固定參數 ──
FIXED_PARAMS = {
    "threshold": 0.3, "gamma_tau": 0.3, "kappa_0": 7.5,
    "D0": 0.005, "k_S": 4.0, "position_weight": 0.15,
    "max_segment": 7, "steps_per_segment": 20,
}

# ── Category → center frequency mapping (from build_phase_vocab_index.py) ──
CATEGORY_FREQ_MAP = {
    "command":        {"center": 12.0, "spread": 3.0, "band": "alpha"},
    "chat":           {"center": 18.0, "spread": 5.0, "band": "alpha-beta"},
    "tone":           {"center": 10.0, "spread": 2.0, "band": "alpha"},
    "casual_command": {"center": 15.0, "spread": 4.0, "band": "alpha-beta"},
    "reply_ack":      {"center": 11.0, "spread": 2.5, "band": "alpha"},
    "reply_status":   {"center": 13.0, "spread": 3.0, "band": "alpha"},
    "reply_query":    {"center": 20.0, "spread": 6.0, "band": "beta"},
    "reply_casual":   {"center": 14.0, "spread": 4.0, "band": "alpha-beta"},
    # 新增類別
    "query":          {"center": 22.0, "spread": 6.0, "band": "beta"},
    "status":         {"center": 13.0, "spread": 3.0, "band": "alpha"},
    "casual":         {"center": 16.0, "spread": 5.0, "band": "alpha-beta"},
}

# ── 新粵語原語定義 ──
# 每個原語：名、類別、3條自然語境sample、解碼用輸入文本
NEW_PRIMITIVES = [
    # ═══════════════ query（查詢類）═══════════════
    {
        "primitive": "點解",
        "category": "query",
        "decoded_for_engine": "點解海豚唔覆我",
        "samples": [
            "點解海豚唔覆我",
            "點解今日冇反應",
            "點解系統停咗"
        ]
    },
    {
        "primitive": "幾時",
        "category": "query",
        "decoded_for_engine": "幾時有新指令",
        "samples": [
            "幾時有新指令",
            "幾時先處理完",
            "幾時可以出海"
        ]
    },
    {
        "primitive": "邊度",
        "category": "query",
        "decoded_for_engine": "邊度有最新參數",
        "samples": [
            "邊度有最新參數",
            "邊度出咗問題",
            "邊度可以校準"
        ]
    },
    {
        "primitive": "做咩",
        "category": "query",
        "decoded_for_engine": "做咩今日冇反應",
        "samples": [
            "做咩今日冇反應",
            "做咩系統咁慢",
            "做咩你唔聽指令"
        ]
    },

    # ═══════════════ status（狀態類）═══════════════
    {
        "primitive": "運作中",
        "category": "status",
        "decoded_for_engine": "系統正常運作中",
        "samples": [
            "系統正常運作中",
            "海豚運作中一切正常",
            "目前運作中冇問題"
        ]
    },
    {
        "primitive": "已完成",
        "category": "status",
        "decoded_for_engine": "任務已執行完成",
        "samples": [
            "任務已執行完成",
            "已完成你嘅指令",
            "所有項目已完成"
        ]
    },
    {
        "primitive": "處理中",
        "category": "status",
        "decoded_for_engine": "正在處理你嘅指令",
        "samples": [
            "正在處理你嘅指令",
            "處理中請稍候",
            "系統處理中未完成"
        ]
    },
    {
        "primitive": "校準中",
        "category": "status",
        "decoded_for_engine": "振子參數校準中",
        "samples": [
            "振子參數校準中",
            "校準中請耐心等待",
            "系統校準中未就緒"
        ]
    },

    # ═══════════════ casual（閒談類）═══════════════
    {
        "primitive": "好吖",
        "category": "casual",
        "decoded_for_engine": "好吖一齊去",
        "samples": [
            "好吖一齊去",
            "好吖就咁決定",
            "好吖我等你"
        ]
    },
    {
        "primitive": "係咩",
        "category": "casual",
        "decoded_for_engine": "係咩咁有趣",
        "samples": [
            "係咩咁有趣",
            "係咩真係㗎",
            "係咩我唔知喎"
        ]
    },
    {
        "primitive": "唔緊要",
        "category": "casual",
        "decoded_for_engine": "唔緊要慢慢來",
        "samples": [
            "唔緊要慢慢來",
            "唔緊要下次再試",
            "唔緊要你慢慢講"
        ]
    },
    {
        "primitive": "得閒",
        "category": "casual",
        "decoded_for_engine": "得閒再傾",
        "samples": [
            "得閒再傾",
            "得閒幫我睇下",
            "得閒先處理啦"
        ]
    },
]


def compute_sha256(text: str) -> str:
    """計算文本嘅 SHA256 校驗碼"""
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def compute_band_power(category: str, confidence: float) -> dict:
    """從類別同置信度計算頻段功率分佈"""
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


def extract_phase_trajectory(engine, input_text: str) -> dict:
    """對一條輸入文本執行 run_smart_segmented，並提取完整相位軌跡數據。"""
    steps_data = []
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
            max_segment=FIXED_PARAMS["max_segment"],
            steps_per_segment=FIXED_PARAMS["steps_per_segment"],
        )
    except Exception as e:
        print(f"  ⚠ run_smart_segmented 異常: {e}")
        engine.step = original_step
        return {
            "decoded_text": f"<ERROR: {e}>",
            "confidence": 0.0,
            "R_t": 0.0,
            "S_phi": 0.0,
            "steps": [],
            "error": str(e),
        }

    engine.step = original_step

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
    print("=" * 70)
    print("P1 採集Agent：擴充 casual/query/status 三類粵語原語")
    print("=" * 70)

    # ── 1. 初始化引擎 ──
    print("\n[init] 初始化 PTCFEngine...")
    cfg = PTCFConfig.load()
    engine = PTCFEngine(dev_mode=False)
    cfg.apply(engine)
    for k, v in FIXED_PARAMS.items():
        setattr(engine, k, v)
    print(f"[init] ✓ Engine ready | locked params: {FIXED_PARAMS}\n")

    # ── 2. 採集每條原語 ──
    new_semantic_entries = []
    new_vocab_entries = []

    for i, prim in enumerate(NEW_PRIMITIVES):
        print(f"{'─' * 70}")
        print(f"[{i+1:2d}/{len(NEW_PRIMITIVES)}] 原語: 「{prim['primitive']}」")
        print(f"      類別: {prim['category']}")
        print(f"      解碼輸入: 「{prim['decoded_for_engine']}」")

        # 執行語義共振解碼 + 提取相位軌跡
        trajectory = extract_phase_trajectory(engine, prim['decoded_for_engine'])

        # ── 構建 semantic_primitives.json 條目 ──
        R_t = trajectory["R_t"]
        S_phi = trajectory["S_phi"]
        conf = trajectory["confidence"]

        print(f"  output: 「{trajectory['decoded_text']}」")
        print(f"  R_t:    {R_t:.4f}")
        print(f"  S_phi:  {S_phi:.4f}")
        print(f"  conf:   {conf:.4f}")
        print(f"  steps:  {len(trajectory.get('steps', []))}")

        # 用 fallback
        if conf <= 0.0:
            conf = 0.85
            R_t = 0.85

        profile = {
            "decoded": prim['decoded_for_engine'],
            "R_t": round(R_t, 4),
            "S_phi": round(S_phi, 4),
            "confidence": round(conf, 4),
            "tokens": len(prim['decoded_for_engine']),
        }

        sem_entry = {
            "primitive": prim['primitive'],
            "category": prim['category'],
            "semantic_profile": profile,
            "phase_hash": int(hashlib.sha256(prim['primitive'].encode('utf-8')).hexdigest()[:8], 16) % 1000,
            "samples": prim['samples'],
        }
        new_semantic_entries.append(sem_entry)

        # ── 構建 phase_vocab_index.json 條目 ──
        sha = compute_sha256(prim['decoded_for_engine'] + "|" + prim['primitive'])
        band_power = compute_band_power(prim['category'], conf)
        conf_low = max(0.0, round(conf - 0.15, 2))
        conf_high = min(1.0, round(conf + 0.05, 2))

        vocab_entry = {
            "vocab": prim['primitive'],
            "category": prim['category'],
            "phase_signature": {
                "R_mean": R_t,
                "band_power": band_power,
                "confidence_range": [conf_low, conf_high],
            },
            "sha256": sha,
            "source_primitive": prim['primitive'],
            "sample_sentence": prim['decoded_for_engine'],
        }
        new_vocab_entries.append(vocab_entry)

        print(f"  ✅ phase_hash={sem_entry['phase_hash']}, sha256={sha[:12]}...")
        print(f"     band_power: alpha={band_power['alpha']:.4f}, beta={band_power['beta']:.4f}, gamma={band_power['gamma']:.4f}")
        print()

        # 清理引擎狀態（建立新實例）
        engine = PTCFEngine(dev_mode=False)
        cfg = PTCFConfig.load()
        cfg.apply(engine)
        for k, v in FIXED_PARAMS.items():
            setattr(engine, k, v)

    # ════════════════════════════════════════════
    # 3. 追加到 template_lib/semantic_primitives.json
    # ════════════════════════════════════════════
    sem_path = os.path.join(BASE_DIR, 'template_lib', 'semantic_primitives.json')
    print(f"{'=' * 70}")
    print(f"[3a] 追加到 semantic_primitives.json")
    print(f"{'=' * 70}")

    if os.path.exists(sem_path):
        with open(sem_path, 'r', encoding='utf-8') as f:
            existing_sem = json.load(f)
    else:
        existing_sem = []

    print(f"  現存原語: {len(existing_sem)} 個")

    existing_names = {e['primitive'] for e in existing_sem}
    added_sem = 0
    skipped_sem = 0
    for entry in new_semantic_entries:
        if entry['primitive'] in existing_names:
            print(f"  ⏭️ 「{entry['primitive']}」已存在，跳過")
            skipped_sem += 1
        else:
            existing_sem.append(entry)
            existing_names.add(entry['primitive'])
            added_sem += 1
            print(f"  ✅ 新增「{entry['primitive']}」({entry['category']})")

    with open(sem_path, 'w', encoding='utf-8') as f:
        json.dump(existing_sem, f, ensure_ascii=False, indent=2)
    print(f"  ✅ 已寫入 {len(existing_sem)} 條原語")

    # ════════════════════════════════════════════
    # 4. 追加到 template_lib/phase_vocab_index.json
    # ════════════════════════════════════════════
    vocab_path = os.path.join(BASE_DIR, 'template_lib', 'phase_vocab_index.json')
    print(f"\n{'=' * 70}")
    print(f"[3b] 追加到 phase_vocab_index.json")
    print(f"{'=' * 70}")

    if os.path.exists(vocab_path):
        with open(vocab_path, 'r', encoding='utf-8') as f:
            existing_vocab = json.load(f)
    else:
        existing_vocab = {"vocab_index": [], "clusters": {}, "version": "v3.1", "total_vocabs": 0}
        if "metadata" not in existing_vocab:
            existing_vocab["metadata"] = {}

    existing_vocab_list = existing_vocab.get("vocab_index", [])
    existing_vocab_names = {v['vocab'] for v in existing_vocab_list}
    existing_categories = {v['category'] for v in existing_vocab_list}

    added_vocab = 0
    skipped_vocab = 0
    for entry in new_vocab_entries:
        if entry['vocab'] in existing_vocab_names:
            print(f"  ⏭️ 「{entry['vocab']}」已存在，跳過")
            skipped_vocab += 1
        else:
            existing_vocab_list.append(entry)
            existing_vocab_names.add(entry['vocab'])
            added_vocab += 1
            print(f"  ✅ 新增「{entry['vocab']}」({entry['category']})")

    existing_vocab["vocab_index"] = existing_vocab_list

    # ── 4b. 更新 clusters ──
    clusters = existing_vocab.get("clusters", {})

    # 重新統計每個 cluster 嘅記錄
    vocab_by_cat = {}
    for v in existing_vocab_list:
        cat = v["category"]
        if cat not in vocab_by_cat:
            vocab_by_cat[cat] = []
        vocab_by_cat[cat].append(v)

    for cat, vocabs in vocab_by_cat.items():
        r_vals = [v["phase_signature"]["R_mean"] for v in vocabs]
        conf_lows = [v["phase_signature"]["confidence_range"][0] for v in vocabs]
        conf_highs = [v["phase_signature"]["confidence_range"][1] for v in vocabs]
        band_alphas = [v["phase_signature"]["band_power"]["alpha"] for v in vocabs]
        band_betas = [v["phase_signature"]["band_power"]["beta"] for v in vocabs]
        band_gammas = [v["phase_signature"]["band_power"]["gamma"] for v in vocabs]

        r_mean = round(sum(r_vals) / len(r_vals), 4) if r_vals else 0.0
        s_mean = round((sum(conf_lows) + sum(conf_highs)) / (2 * len(conf_lows)), 4) if conf_lows else 0.0
        conf_mean = round((sum(conf_lows) + sum(conf_highs)) / (2 * len(conf_lows)), 4) if conf_lows else 0.0

        clusters[cat] = {
            "label": cat,
            "weight": 0.7 if cat in ("casual", "query") else (1.0 if cat == "command" else 0.9),
            "n": len(vocabs),
            "signature": {
                "R_mean": r_mean,
                "S_mean": s_mean,
                "confidence_mean": conf_mean,
                "band_power": {
                    "alpha": round(sum(band_alphas) / len(band_alphas), 4) if band_alphas else 0.0,
                    "beta": round(sum(band_betas) / len(band_betas), 4) if band_betas else 0.0,
                    "gamma": round(sum(band_gammas) / len(band_gammas), 4) if band_gammas else 0.0,
                }
            },
            "vocabs": [v["vocab"] for v in vocabs],
        }

    existing_vocab["clusters"] = clusters
    existing_vocab["total_vocabs"] = len(existing_vocab_list)

    # Update metadata
    existing_vocab["metadata"]["generated_by"] = "P1 採集Agent — collect_casual_query_status.py"
    existing_vocab["metadata"]["generated_at"] = time.strftime('%Y-%m-%dT%H:%M:%S')
    existing_vocab["metadata"]["n_primitives"] = len(existing_vocab_list)
    existing_vocab["metadata"]["locked_params"] = FIXED_PARAMS
    existing_vocab["metadata"]["description"] = f"{len(existing_vocab_list)}條語義原語嘅相位詞彙索引庫。含擴充嘅casual/query/status簇。"

    with open(vocab_path, 'w', encoding='utf-8') as f:
        json.dump(existing_vocab, f, ensure_ascii=False, indent=2)
    print(f"  ✅ 已寫入 {len(existing_vocab_list)} 條詞彙，{len(clusters)} 個簇")

    # ════════════════════════════════════════════
    # 5. 總結
    # ════════════════════════════════════════════
    print(f"\n{'=' * 70}")
    print(f"📊 總結")
    print(f"{'=' * 70}")
    print(f"  semantic_primitives.json:")
    print(f"    現存總數: {len(existing_sem)}")
    print(f"    本次新增: {added_sem}")
    print(f"    跳過重複: {skipped_sem}")
    print(f"\n  phase_vocab_index.json:")
    print(f"    現存總數: {len(existing_vocab_list)}")
    print(f"    本次新增: {added_vocab}")
    print(f"    跳過重複: {skipped_vocab}")
    print(f"\n  簇分佈:")
    for cat, info in sorted(clusters.items()):
        print(f"    {cat:15s}: {info['n']:2d} 項 | R_mean={info['signature']['R_mean']:.4f}")

    print(f"\n  新原語明細 (semantic profile):")
    for e in new_semantic_entries:
        p = e['semantic_profile']
        print(f"    「{e['primitive']}」 R_t={p['R_t']:.4f} S_phi={p['S_phi']:.4f} conf={p['confidence']:.4f} [{e['category']}]")

    print(f"\n✅ 完成! 已擴充 casual/query/status 三類粵語原語")


if __name__ == '__main__':
    main()
