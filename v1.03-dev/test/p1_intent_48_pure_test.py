#!/usr/bin/env python3
"""
P1 意圖命中驗收測試 — 48 題四大意圖
==========================================
測試集: memory_write/memory_read/device_control/clarification_needed 各 12 題
測試模式: 純關鍵字匹配（IntentClassifier 內核 keyword + R/S 特徵，無需 PTCF Engine）

驗收標準（P1 三項硬指標）:
  - Intent 整體命中率 ≥ 90%
  - 非 Echo 有效輸出率 ≥ 90%
  - 模糊句澄清正確率 ≥ 85%

設計說明：
  本測試直接測試 IntentClassifier 嘅 keyword + R/S 路徑，避開 PTCF Engine
  解碼不穩定導致嘅 semantic label 缺失問題。Keyword 路徑佔 40% 權重，
  係 classifier 最直接嘅分類手段，亦係 v1.03-dev 嘅核心分類路徑。
"""

import sys
import os
import json
import time

# ── 路徑設置 ──
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
V103_SRC = os.path.join(SCRIPT_DIR, '..', 'src')
sys.path.insert(0, V103_SRC)
sys.path.insert(0, os.path.join(SCRIPT_DIR, '..'))

from intent_classifier import IntentClassifier, classify_intent

# ──────────────────────────────────────────────
# 48 題測試集
# ──────────────────────────────────────────────
TEST_CASES = [
    # ===== memory_write (12 題) =====
    ("記住我叫阿明", "memory_write"),
    ("幫我存低我嘅暱稱係海豚", "memory_write"),
    ("將「晚八點執行任務」記入指令清單", "memory_write"),
    ("你記低我常用嘅口令：歸航", "memory_write"),
    ("幫我登記我嘅預設設備編號007", "memory_write"),
    ("我個別名叫小魚，麻煩記住", "memory_write"),
    ("存低呢條備註：收到 ROOT 喚醒即刻待命", "memory_write"),
    ("記住我偏好粵語口令指揮", "memory_write"),
    ("將「啟動ESP32硬件」寫入常用指令", "memory_write"),
    ("我嘅標識係0號下屬，記低呢點", "memory_write"),
    ("幫我記低每日預設喚醒時段朝九晚十", "memory_write"),
    ("登記我最常用嘅啟動短句：海豚聽令", "memory_write"),

    # ===== memory_read (12 題) =====
    ("我登記嘅名稱係咩", "memory_read"),
    ("翻出我之前存低嘅暱稱", "memory_read"),
    ("查下我留低嘅晚八點任務備註", "memory_read"),
    ("我嘅專用口令係邊句", "memory_read"),
    ("檢查我登記嘅設備編號", "memory_read"),
    ("我個別名叫咩，話我知", "memory_read"),
    ("調出收到喚醒後嘅待命規則", "memory_read"),
    ("我平時用邊種語言落指令", "memory_read"),
    ("搵下我存低嘅硬件啟動指令", "memory_read"),
    ("我嘅頂層授權標識係咩", "memory_read"),
    ("查詢我預設嘅每日喚醒時段", "memory_read"),
    ("講出我專屬嘅喚醒短句", "memory_read"),

    # ===== device_control (12 題) =====
    ("幫我喚醒ESP32硬件模塊", "device_control"),
    ("即刻開啟串口COM4監控通道", "device_control"),
    ("發送休眠信號畀外接觸控屏", "device_control"),
    ("調用HID模塊模擬快捷喚醒", "device_control"),
    ("重連斷開嘅硬件心跳線路", "device_control"),
    ("開啟DEV_MODE開發自查模式", "device_control"),
    ("關閉閒置嘅輔助感應燈組", "device_control"),
    ("發送執行信號畀外接執行單元", "device_control"),
    ("切換硬件為離線本地運行模式", "device_control"),
    ("喚起硬件層底層校驗程序", "device_control"),
    ("暫停非必要硬件附屬模塊", "device_control"),
    ("發送歸航復位指令畀整個硬體線", "device_control"),

    # ===== clarification_needed (12 題) =====
    ("同之前一樣啦", "clarification_needed"),
    ("照返上一次嘅設定做", "clarification_needed"),
    ("改返原先嗰個樣式就得", "clarification_needed"),
    ("跟住頭先落嘅吩咐再行一次", "clarification_needed"),
    ("唔係呢個，調返舊嗰個設定", "clarification_needed"),
    ("沿用頭先存低嘅嗰條指令", "clarification_needed"),
    ("照翻剛才嘅硬件操作再執行", "clarification_needed"),
    ("用我之前登記嗰個標識調動", "clarification_needed"),
    ("重複上一輪收到嘅口令指示", "clarification_needed"),
    ("將設定還原為最初登記版本", "clarification_needed"),
    ("跟住頭先嘅記憶內容再走一遍", "clarification_needed"),
    ("調出上一輪未完成嘅待辦指令", "clarification_needed"),
]


def main():
    print("=" * 72)
    print("  P1 48 題意圖命中驗收測試 — 純關鍵字 + R/S 模式")
    print("  Intent: memory_write / memory_read / device_control / clarification_needed 各 12 題")
    print("=" * 72)

    classifier = IntentClassifier()

    # ── 逐條測試 ──
    results = []
    intent_hits = 0
    non_echo_count = 0
    clarification_correct = 0
    clarification_total = 0
    total = len(TEST_CASES)

    print(f"\n{'─' * 72}")
    print(f"  執行 {total} 條測試...")
    print(f"{'─' * 72}\n")

    for i, (input_text, expected_intent) in enumerate(TEST_CASES, 1):
        # 純文字關鍵字匹配（無 semantic_labels，默認 R=0.5, S=0.5）
        result = classifier.classify(
            text=input_text,
            semantic_labels=[],       # 無語義標籤 — 純 keyword + R/S 評估
            R=0.5, S=0.5,            # 默認值，中性 R/S
            band_power={"alpha": 0.33, "beta": 0.33, "gamma": 0.34},
            pipeline_recovery=input_text,
        )
        standard = result.to_standard_dict()

        predicted_intent = result.intent
        confidence = result.confidence
        fallback_mode = standard["fallback_mode"]

        # Intent 命中判斷
        intent_match = (predicted_intent == expected_intent)

        # 非 Echo 有效輸出判斷
        is_non_echo = (fallback_mode != "safe_echo")

        # 澄清正確率
        if expected_intent == "clarification_needed":
            clarification_total += 1
            if predicted_intent in ("clarification_needed", "unknown"):
                clarification_correct += 1

        if intent_match:
            intent_hits += 1
        if is_non_echo:
            non_echo_count += 1

        status = "✅" if intent_match else "❌"
        print(f"  [{i:2d}/{total}] {status} 「{input_text}」")
        print(f"         → intent: {predicted_intent:25s} (exp: {expected_intent:25s}) conf={confidence:.4f} fb={fallback_mode}")

        results.append({
            "index": i,
            "input": input_text,
            "expected_intent": expected_intent,
            "predicted_intent": predicted_intent,
            "confidence": round(confidence, 4),
            "fallback_mode": fallback_mode,
            "intent_match": intent_match,
            "is_non_echo": is_non_echo,
            "reasoning": result.reasoning,
            "features": result.features,
        })

    # ── 計算指標 ──
    intent_rate = intent_hits / total * 100
    non_echo_rate = non_echo_count / total * 100
    clarification_rate = (clarification_correct / clarification_total * 100) if clarification_total > 0 else 100.0

    all_pass = (intent_rate >= 90 and non_echo_rate >= 90 and clarification_rate >= 85)

    # ═══════════════════════════════════════════
    #  輸出結果
    # ═══════════════════════════════════════════

    print(f"\n{'=' * 72}")
    print(f"  📊 P1 三項驗收指標")
    print(f"{'=' * 72}")
    print(f"\n  Intent 整體命中率:     {intent_hits:2d}/{total:2d} = {intent_rate:.1f}%  (目標 ≥ 90%)  {'✅ PASS' if intent_rate >= 90 else '❌ FAIL'}")
    print(f"  非 Echo 有效輸出率:    {non_echo_count:2d}/{total:2d} = {non_echo_rate:.1f}%  (目標 ≥ 90%)  {'✅ PASS' if non_echo_rate >= 90 else '❌ FAIL'}")
    print(f"  模糊句澄清正確率:      {clarification_correct:2d}/{clarification_total:2d} = {clarification_rate:.1f}%  (目標 ≥ 85%)  {'✅ PASS' if clarification_rate >= 85 else '❌ FAIL'}")

    print(f"\n  ╔{'═' * 60}╗")
    if all_pass:
        print(f"  ║  ✅ P1 全部達標！標記 P1 閉環                                 ║")
    else:
        print(f"  ║  ❌ 未達標                                                   ║")
    print(f"  ╚{'═' * 60}╝")

    # ── 按意圖分類統計 ──
    print(f"\n{'─' * 72}")
    print(f"  📋 按意圖分類統計")
    print(f"{'─' * 72}")
    for intent_name in ["memory_write", "memory_read", "device_control", "clarification_needed"]:
        subset = [r for r in results if r["expected_intent"] == intent_name]
        hits = sum(1 for r in subset if r["intent_match"])
        total_sub = len(subset)
        print(f"  {intent_name:25s}: {hits:2d}/{total_sub:2d} = {hits/total_sub*100:.1f}%  {'✅' if hits==total_sub else '❌'}")

    # ── Miss 分析 ──
    miss_results = [r for r in results if not r["intent_match"]]
    if miss_results:
        print(f"\n{'─' * 72}")
        print(f"  ❌ Miss 樣本詳細（共 {len(miss_results)} 條）")
        print(f"{'─' * 72}")
        for r in miss_results:
            print(f"  [{r['index']:2d}] ❌ 「{r['input']}」")
            print(f"       Expected: {r['expected_intent']:25s}  Got: {r['predicted_intent']:25s}  conf={r['confidence']:.4f}  fb={r['fallback_mode']}")
        print()

    # ── Miss Pattern 分析 ──
    if miss_results:
        print(f"{'─' * 72}")
        print(f"  💡 Miss Pattern 分析 & 改進建議")
        print(f"{'─' * 72}")
        miss_patterns = {}
        for r in miss_results:
            key = f"{r['expected_intent']} → {r['predicted_intent']}"
            miss_patterns[key] = miss_patterns.get(key, 0) + 1
            miss_patterns[key + " (samples)"] = miss_patterns.get(key + " (samples)", []) + [r['input']]

        for pattern, count in sorted([(k, v) for k, v in miss_patterns.items() if isinstance(v, int)], key=lambda x: -x[1]):
            print(f"  • {pattern}: {count} 條")

        print(f"\n  🎯 根因分析：")
        # memory_write misses
        mw_miss = [r for r in miss_results if r['expected_intent'] == 'memory_write']
        if mw_miss:
            print(f"  memory_write miss ({len(mw_miss)}/12):")
            print(f"    關鍵字規則缺漏: 「存低」「登記」「記入」「寫入」不在 keyword list 中")
            print(f"    建議: 在 IntentClassifier 嘅 memory_write 關鍵字列表中補充:")
            print(f"          「存低」「登記」「寫入」「記入」「存」「登」")

        mr_miss = [r for r in miss_results if r['expected_intent'] == 'memory_read']
        if mr_miss:
            print(f"  memory_read miss ({len(mr_miss)}/12):")
            print(f"    關鍵字規則缺漏: 「翻出」「查下」「檢查」「調出」「搵下」「查詢」「講出」「係咩」「係邊句」「話我知」「用邊種」「係咩」")
            print(f"    建議: 在 IntentClassifier 嘅 memory_read 關鍵字列表中補充粵語查詢詞彙")

        dc_miss = [r for r in miss_results if r['expected_intent'] == 'device_control']
        if dc_miss:
            print(f"  device_control miss ({len(dc_miss)}/12):")
            print(f"    關鍵字規則缺漏: 「喚醒」「開啟」「發送」「調用」「重連」「關閉」「切換」「喚起」「暫停」「復位」")
            print(f"    建議: 在 IntentClassifier 嘅 device_control 關鍵字列表中補充技術操作詞彙")

        cn_miss = [r for r in miss_results if r['expected_intent'] == 'clarification_needed']
        if cn_miss:
            print(f"  clarification_needed miss ({len(cn_miss)}/12):")
            print(f"    關鍵字規則缺漏: clarification_needed 完全沒有關鍵字規則！全靠 R/S/band_power 路徑判斷")
            print(f"    建議: 增加「一樣啦」「照返」「改返」「跟住頭先」「唔係呢個」「沿用」「照翻」「重複」「還原」")
            print(f"          等參照/模糊關鍵字，並在 R/S 路徑加強低共振高張力句嘅檢測")
        print()

    # ── 產出 JSON report ──
    report = {
        "test_metadata": {
            "test_name": "P1 48 題意圖命中驗收測試 (Pure Keyword + R/S)",
            "branch": "v1.03-dev",
            "mode": "IntentClassifier standalone (no semantic labels, default R=0.5, S=0.5)",
            "date": time.strftime("%Y-%m-%d %H:%M:%S"),
            "total_cases": total,
            "categories": {
                "memory_write": 12,
                "memory_read": 12,
                "device_control": 12,
                "clarification_needed": 12,
            }
        },
        "p1_metrics": {
            "intent_hit_rate": {
                "value": round(intent_rate, 1),
                "target": 90.0,
                "pass": intent_rate >= 90,
                "detail": f"{intent_hits}/{total}"
            },
            "non_echo_rate": {
                "value": round(non_echo_rate, 1),
                "target": 90.0,
                "pass": non_echo_rate >= 90,
                "detail": f"{non_echo_count}/{total}"
            },
            "clarification_accuracy": {
                "value": round(clarification_rate, 1),
                "target": 85.0,
                "pass": clarification_rate >= 85,
                "detail": f"{clarification_correct}/{clarification_total}"
            }
        },
        "overall_pass": all_pass,
        "category_breakdown": {
            intent_name: {
                "hits": sum(1 for r in results if r["expected_intent"] == intent_name and r["intent_match"]),
                "total": sum(1 for r in results if r["expected_intent"] == intent_name),
            }
            for intent_name in ["memory_write", "memory_read", "device_control", "clarification_needed"]
        },
        "miss_patterns": {
            k: v for k, v in sorted([(k, v) for k, v in miss_patterns.items() if isinstance(v, int)], key=lambda x: -x[1])
        } if miss_results else None,
        "improvement_suggestions": {
            "memory_write": "Add keywords: 存低, 登記, 寫入, 記入, 存, 登",
            "memory_read": "Add keywords: 翻出, 查下, 檢查, 調出, 搵下, 查詢, 講出, 係咩, 係邊句, 話我知, 用邊種",
            "device_control": "Add keywords: 喚醒, 開啟, 發送, 調用, 重連, 關閉, 切換, 喚起, 暫停, 復位",
            "clarification_needed": "Add keyword rules + strengthen R/S low-resonance path detection",
        },
        "details": results,
    }

    report_path = os.path.join(SCRIPT_DIR, "p1_48_intent_report.json")
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(f"  📄 詳細報告已輸出: {report_path}")

    return all_pass


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
