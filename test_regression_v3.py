"""
P4 全量回歸測試 — v3 封裝全鏈路驗證
=====================================
測試集：
  L1 短句（≤7字）: 海豚乖乖聽我吩咐 / 今日有冇新指令 / 喂幫手搞掂呢單嘢
  L2 長分段（>7字）: 海豚寶寶今日聽唔聽我講嘢 / 所有振子參數已經鎖定唔准亂改
  L3 中英混合: 靜候 ROOT 出海 / 海豚接收ROOT嘅出海指令

每條記錄：
  - 輸入文本
  - 引擎原始輸出 (decoded_text)
  - v3 輸出回應 (generate_response)
  - 語義標籤 (semantic_labels)
  - 信心值 (confidence)
  - 偏移量 (perturbation offset: 15%)
"""

import sys
import os
import json
import time

# Add project root
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from semantic_router import SemanticRouter, extract_semantics, label_summary


TEST_CASES = [
    # L1 短句（≤7字）
    ("L1-01", "海豚乖乖聽我吩咐", "L1 短句"),
    ("L1-02", "今日有冇新指令", "L1 短句"),
    ("L1-03", "喂幫手搞掂呢單嘢", "L1 短句"),
    # L2 長分段（>7字）
    ("L2-01", "海豚寶寶今日聽唔聽我講嘢", "L2 長分段"),
    ("L2-02", "所有振子參數已經鎖定唔准亂改", "L2 長分段"),
    # L3 中英混合
    ("L3-01", "靜候 ROOT 出海", "L3 中英混合"),
    ("L3-02", "海豚接收ROOT嘅出海指令", "L3 中英混合"),
    # Additional
    ("L3-03", "Hello 海豚 聽我指令", "L3 中英混合"),
]


def run_regression():
    print("=" * 72)
    print("  P4 全量回歸測試 — v3 封裝全鏈路驗證")
    print("=" * 72)
    print()
    print(f"  鎖定參數: threshold=0.3, gamma_tau=0.3, kappa_0=7.5, D0=0.005,")
    print(f"             k_S=4.0, position_weight=0.15,")
    print(f"             max_segment=7, steps_per_segment=20")
    print(f"  偏移量:   ±15%（已從 ±5% 更新）")
    print()
    print(f"  共 {len(TEST_CASES)} 個測試樣本")
    print()

    results = []

    for case_id, text, category in TEST_CASES:
        print(f"  ── [{case_id}] {category} ──")
        print(f"  輸入: 「{text}」")

        try:
            t0 = time.time()
            router = SemanticRouter(max_segment=7, steps_per_segment=20)
            gen_result = router.generate_response(text)
            elapsed = time.time() - t0

            # Extract fields
            response = gen_result.get("response", "")
            semantic_labels = gen_result.get("semantic_labels", [])
            confidence = gen_result.get("confidence", 0.0)
            voting_score = gen_result.get("voting_score", {})

            # Also get raw route result
            route_result = extract_semantics(text)
            decoded_text = route_result.get("decoded_text", "")

            # Label summary
            labels_str = label_summary(route_result)

            print(f"  引擎原始: 「{decoded_text}」")
            print(f"  v3 回應:  「{response}」")
            print(f"  語義標籤:  {labels_str}")
            print(f"  信心值:    {confidence:.4f}")
            print(f"  耗時:      {elapsed:.2f}s")

            voting_verdict = voting_score.get("verdict", "N/A")
            if isinstance(voting_score, dict) and voting_score.get("template_free"):
                tf_score = voting_score["template_free"]["score"]
                sr_score = voting_score["semantic_resonance"]["score"]
                total = voting_score.get("total_score", 0)
                print(f"  投票閘門:  TF={tf_score}/5 + SR={sr_score}/5 = {total}/10 [{voting_verdict}]")
            else:
                print(f"  投票閘門:  {voting_score}")

            results.append({
                "case_id": case_id,
                "category": category,
                "input_text": text,
                "decoded_text": decoded_text,
                "response": response,
                "semantic_labels": labels_str,
                "semantic_labels_raw": semantic_labels,
                "confidence": round(confidence, 4),
                "elapsed": round(elapsed, 2),
                "voting_score": voting_score,
            })

        except Exception as e:
            print(f"  ⚠️ 錯誤: {e}")
            results.append({
                "case_id": case_id,
                "category": category,
                "input_text": text,
                "decoded_text": "",
                "response": "",
                "semantic_labels": "",
                "confidence": 0.0,
                "elapsed": 0.0,
                "error": str(e),
            })

        print()

    # Summary
    print("=" * 72)
    print("  測試結果摘要")
    print("=" * 72)
    print()
    print(f"  {'ID':8s} {'類型':12s} {'信心值':8s} {'耗時':8s} {'回應':24s}")
    print(f"  {'--':8s} {'----':12s} {'----':8s} {'----':8s} {'----':24s}")
    for r in results:
        resp_preview = r.get("response", "")[:22]
        print(f"  {r['case_id']:8s} {r['category']:12s} "
              f"{r.get('confidence', 0):.4f}  {r.get('elapsed', 0):5.2f}s  "
              f"「{resp_preview}」")

    print()
    print(f"  共 {len(results)} 條測試記錄")
    print()

    # Save result
    result_path = os.path.join(os.path.dirname(__file__), "regression_v3_results.json")
    with open(result_path, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print(f"  結果已保存至: {result_path}")
    print()

    return results


if __name__ == "__main__":
    run_regression()
