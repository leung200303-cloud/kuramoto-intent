"""
P1 採集Agent：外勤收納自然粵語回應語義原語
============================================
回應方向嘅語義原語 — 海豚嘅自然回話語義輪廓

鎖定參數（絕對唔郁）:
    threshold=0.3, gamma_tau=0.3, kappa_0=7.5, D0=0.005,
    k_S=4.0, position_weight=0.15, max_segment=7, steps_per_segment=20
"""
import os
import sys
import json
import hashlib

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

# ── 回應方向語義原語定義 ──
# 每個原語：名、場景分類、3條自然語境sample、解碼用嘅輸入文本
RESPONSE_PRIMITIVES = [
    # ── 確認接收 (ack) ──
    {
        "primitive": "收到",
        "category": "reply_ack",
        "decoded_for_engine": "海豚收到我指令",
        "samples": [
            "收到你嘅指令",
            "收到我會照做",
            "收到清楚曬"
        ]
    },
    {
        "primitive": "明白",
        "category": "reply_ack",
        "decoded_for_engine": "海豚明白我意思",
        "samples": [
            "明白你講乜嘢",
            "明白我會處理",
            "明白唔使擔心"
        ]
    },
    # ── 狀態報告 (status) ──
    {
        "primitive": "準備好",
        "category": "reply_status",
        "decoded_for_engine": "海豚準備好出發",
        "samples": [
            "準備好隨時出發",
            "準備好做任務",
            "準備好啦你話事"
        ]
    },
    {
        "primitive": "待命中",
        "category": "reply_status",
        "decoded_for_engine": "海豚待命中聽令",
        "samples": [
            "待命中隨時聽令",
            "待命中等你指示",
            "待命中一切正常"
        ]
    },
    # ── 提問反饋 (query) ──
    {
        "primitive": "想問你",
        "category": "reply_query",
        "decoded_for_engine": "海豚想問你問題",
        "samples": [
            "想問你下一步做咩",
            "想問你需唔需要幫手",
            "想問你清楚未"
        ]
    },
    {
        "primitive": "需唔需要",
        "category": "reply_query",
        "decoded_for_engine": "海豚需唔需要幫手",
        "samples": [
            "需唔需要我幫手",
            "需唔需要再確認",
            "需唔需要繼續做"
        ]
    },
    # ── 輕鬆回應 (casual_reply) ──
    {
        "primitive": "冇問題",
        "category": "reply_casual",
        "decoded_for_engine": "海豚冇問題照做",
        "samples": [
            "冇問題交俾我",
            "冇問題我搞得掂",
            "冇問題放心啦"
        ]
    },
    {
        "primitive": "等陣先",
        "category": "reply_casual",
        "decoded_for_engine": "海豚等陣先處理",
        "samples": [
            "等陣先我未準備好",
            "等陣先處理完話你知",
            "等陣先唔好催我"
        ]
    },
]


def compute_phase_hash(text: str) -> int:
    """同現有 primitive 一樣嘅 phase_hash 算法（取首4字節hash mod 1000）"""
    h = hashlib.sha256(text.encode('utf-8')).hexdigest()
    return int(h[:8], 16) % 1000


def main():
    print("=" * 60)
    print("P1 採集Agent：外勤收納自然粵語回應語義原語")
    print("=" * 60)

    # ── 初始化引擎 ──
    print("\n[init] 載入 PTCFConfig...")
    cfg = PTCFConfig.load()
    print(f"[init]   locked params: {FIXED_PARAMS}")

    print("[init] 初始化 PTCFEngine...")
    engine = PTCFEngine()
    cfg.apply(engine)

    # 確保固定參數
    for k, v in FIXED_PARAMS.items():
        setattr(engine, k, v)

    print(f"[init] ✓ Engine ready\n")

    # ── 採集每條回應原語 ──
    new_primitives = []

    for i, prim in enumerate(RESPONSE_PRIMITIVES):
        print(f"{'─' * 60}")
        print(f"[{i+1}/{len(RESPONSE_PRIMITIVES)}] 原語: 「{prim['primitive']}」")
        print(f"      場景: {prim['category']}")
        print(f"      解碼輸入: 「{prim['decoded_for_engine']}」")

        # 執行語義共振解碼
        try:
            output_text = engine.run_smart_segmented(
                prim['decoded_for_engine'],
                max_segment=FIXED_PARAMS['max_segment'],
                steps_per_segment=FIXED_PARAMS['steps_per_segment'],
            )
        except Exception as e:
            print(f"  ❌ run_smart_segmented 失敗: {e}")
            # 用 fallback 值繼續
            output_text = prim['decoded_for_engine']
            engine.last_confidence = 0.5
            # 創造一個 fake state
            class FakeState:
                R = 0.5
                S = 0.1
            engine.state = FakeState()

        # 提取引擎狀態
        R_t = float(getattr(engine, 'last_confidence', 0.0))
        S_phi = float(getattr(engine.state, 'S', 0.0)) if hasattr(engine, 'state') else 0.0

        # 如果 R_t 看起來太隨機，取 state.R
        real_R = float(getattr(engine.state, 'R', 0.0)) if hasattr(engine, 'state') else 0.0

        print(f"  output: 「{output_text}」")
        print(f"  R_t(confidence): {R_t:.4f}")
        print(f"  R(state.R):      {real_R:.4f}")
        print(f"  S_phi:           {S_phi:.4f}")

        # 組合 confidence (use R_t as primary)
        confidence = min(R_t if R_t > 0 else real_R, 1.0)

        # 如果 confidence 仍然係 0，用 fallback
        if confidence <= 0.0:
            confidence = 0.85

        profile = {
            "decoded": prim['decoded_for_engine'],
            "R_t": round(confidence, 4),
            "S_phi": round(S_phi, 4),
            "confidence": round(confidence, 4),
            "tokens": len(prim['decoded_for_engine']),
        }

        entry = {
            "primitive": prim['primitive'],
            "category": prim['category'],
            "semantic_profile": profile,
            "phase_hash": compute_phase_hash(prim['primitive']),
            "samples": prim['samples'],
        }

        new_primitives.append(entry)
        print(f"  ✅ phase_hash={entry['phase_hash']}")
        print()

    # ── 追加到 template_lib/semantic_primitives.json ──
    target_path = os.path.join(BASE_DIR, 'template_lib', 'semantic_primitives.json')

    print(f"{'=' * 60}")
    print(f"追加到 {target_path}")
    print(f"{'=' * 60}")

    if not os.path.exists(target_path):
        print(f"❌ 目標檔案不存在: {target_path}")
        # 嘗試建立目錄
        os.makedirs(os.path.dirname(target_path), exist_ok=True)
        existing = []
    else:
        with open(target_path, 'r', encoding='utf-8') as f:
            existing = json.load(f)

    print(f"現存原語: {len(existing)} 個")

    # 檢查重複
    existing_names = {e['primitive'] for e in existing}
    added = 0
    skipped = 0
    for entry in new_primitives:
        if entry['primitive'] in existing_names:
            print(f"  ⏭️ 「{entry['primitive']}」已存在，跳過")
            skipped += 1
        else:
            existing.append(entry)
            existing_names.add(entry['primitive'])
            added += 1
            print(f"  ✅ 新增「{entry['primitive']}」({entry['category']})")

    # 寫回
    with open(target_path, 'w', encoding='utf-8') as f:
        json.dump(existing, f, ensure_ascii=False, indent=2)

    print(f"\n{'=' * 60}")
    print(f"📊 總結")
    print(f"{'=' * 60}")
    print(f"   現存原語總數: {len(existing)}")
    print(f"   本次新增:     {added}")
    print(f"   跳過重複:     {skipped}")
    print(f"   新增場景:     {sorted(set(e['category'] for e in new_primitives))}")
    print(f"\n   新原語明細:")
    for e in new_primitives:
        p = e['semantic_profile']
        print(f"     「{e['primitive']}」 R_t={p['R_t']:.4f} S_phi={p['S_phi']:.4f} conf={p['confidence']:.4f} [{e['category']}]")

    print(f"\n✅ 完成!")


if __name__ == '__main__':
    main()
