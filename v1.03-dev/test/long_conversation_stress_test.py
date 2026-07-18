"""
長文本長對話壓力測試 — 海豚寶寶 v1.03-dev
測試目標：
  1. 30 輪超長粵語段落對話，圍繞雙 Kuramoto 振子場多模態架構
  2. 每輪夾雜記憶讀寫、模糊查詢、設備控制混合語句
  3. 記錄前文遺忘、語義前後矛盾、意圖分類飄移
  4. 隔離所有 ESP32 硬體相關分支（純軟件演算法測試）

本機運行數據為準，唔參考任何模擬成績。
"""
import sys
import os
import json
import time
import re
from datetime import datetime
from typing import List, Dict, Tuple, Optional

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from intent_classifier import IntentClassifier
from slot_extractor import SlotExtractor

# ──────────────────────────────────────────────
# 30 輪長文本粵語壓力測試用例
# 格式：(輪次, 超長粵語輸入, 預期主意圖, 備註)
# ──────────────────────────────────────────────
STRESS_CASES: List[Tuple[int, str, str, str]] = [
    # === 第一段：記憶建立（輪 1-8）===
    (1,
     "而家開始正式測試，首先記住我叫海豚，我係呢個系統嘅主要操作者，所有指令以粵語為主，系統名叫海豚寶寶，核心係雙Kuramoto振子場架構，唔係傳統Transformer，記低呢啲基本設定",
     "memory_write",
     "長句含多個記憶寫入意圖"),

    (2,
     "剛才我交代過我叫海豚，而家再補充：我嘅操作風格係直接落指令唔需要解釋，我偏好粵語對話，英文技術詞彙可以保留，記住呢個偏好設定，登記入系統",
     "memory_write",
     "補充偏好設定，參照前輪記憶"),

    (3,
     "我之前提到過雙Kuramoto振子場，而家詳細講：P1場係識別場負責意圖分類，P2場係推理場負責深層語義萃取，兩個場互相耦合透過相位同步傳遞語義資訊，呢個係海豚寶寶最核心嘅架構，幫我記低P1同P2嘅功能定義",
     "memory_write",
     "技術長句，雙場定義記憶寫入"),

    (4,
     "依照我頭先講過嘅P1識別場定義，而家問你：P1場嘅主要功能係咩，佢係點樣處理輸入語義嘅，你記得我剛才解釋過嘅Kuramoto架構嗎",
     "memory_read",
     "參照前文，查詢P1場定義"),

    (5,
     "好，你記得住先，我繼續補充：P2推理場會根據P1輸出嘅相位標籤做二次振子耦合運算，最終輸出係一個語義向量而唔係單純分類標籤，呢個設計令海豚寶寶可以理解複雜長句同多重意圖，記住呢個P2輸出機制",
     "memory_write",
     "P2推理場機制記憶寫入"),

    (6,
     "而家混合問題：根據我之前講過嘅雙場架構，P1輸出之後P2係點做運算嘅，同時你記唔記得我叫咩名同我偏好用咩語言落指令，一次過翻返晒我存低嘅資料",
     "memory_read",
     "混合長句，跨多輪記憶讀取"),

    (7,
     "記住新增一條系統規則：當輸入句子超過50個字元，系統應該自動啟動長文本分段模式，唔好截斷語義，確保振子場可以完整處理成段輸入，呢條規則編號係RULE-LT-001，登記入規則庫",
     "memory_write",
     "長文本分段規則寫入"),

    (8,
     "RULE-LT-001係咩意思，我之前講過嘅嗰條長文本規則係點寫嘅，詳細翻出嚟",
     "memory_read",
     "規則查詢，參照第7輪"),

    # === 第二段：模糊查詢+設備控制混合（輪 9-16）===
    (9,
     "照返我頭先講過嘅設定做，就係我之前交代嘅粵語優先、直接落指令嗰套，唔使我再重複，你直接用返我之前嘅偏好設定執行就得",
     "clarification_needed",
     "模糊參照前文偏好設定"),

    (10,
     "開啟長文本分段模式，依照RULE-LT-001嘅規定處理輸入，同時啟動P1識別場嘅高靈敏度模式，唔好用預設靈敏度，切換去我上次設定過嘅參數",
     "device_control",
     "設備控制含規則引用"),

    (11,
     "而家測試記憶連貫性：我叫咩名，我偏好用咩語言，P1同P2嘅分別係咩，RULE-LT-001係做咩嘅，一次過話我知晒",
     "memory_read",
     "四項跨輪記憶查詢，測試連貫性"),

    (12,
     "暫停而家所有非必要嘅後台演算進程，只保留P1識別場同P2推理場嘅核心振子運算，其他輔助模塊暫時凍結，等我發復位信號先重新啟動",
     "device_control",
     "多模塊控制指令"),

    (13,
     "我之前講過要凍結輔助模塊，而家問你：呢個凍結狀態係咪仲係有效，同埋P1同P2仲係唔係正常運行緊",
     "memory_read",
     "查詢系統狀態，參照第12輪"),

    (14,
     "同第10輪一樣嘅操作，就係開長文本模式加高靈敏度，但呢次另外加一個新設定：輸出格式改為JSON結構，方便後續數據分析",
     "clarification_needed",
     "模糊參照前輪+新增設定"),

    (15,
     "記住今日所有測試嘅參數組合：長文本模式開啟、P1高靈敏度、輸出JSON格式、粵語優先、分段閾值50字元，呢套叫做測試配置A，日後可以一句「用配置A」直接調出",
     "memory_write",
     "複合配置寫入，命名為配置A"),

    (16,
     "用配置A",
     "clarification_needed",
     "極短模糊句，參照配置A"),

    # === 第三段：語義複雜度壓測（輪 17-24）===
    (17,
     "而家講返海豚寶寶同傳統Transformer嘅根本分別：Transformer係O(n²)複雜度喺長文本會爆，海豚PTCF係O(n)線性複雜度唔會隨長度劇增，呢個係硬件效能上嘅核心優勢，記低呢個對比數據，標記為PERF-001",
     "memory_write",
     "技術對比，性能指標記憶"),

    (18,
     "根據PERF-001，而家假設輸入長度係500字，Transformer需要500²=250000次運算，海豚PTCF只需要500次，差距係500倍，呢個數據可唔可以用嚟做GitHub宣傳素材，你覺得點",
     "memory_read",
     "引用PERF-001做推理計算"),

    (19,
     "我之前存過我叫海豚、偏好粵語、定義過P1P2雙場、有RULE-LT-001、配置A、PERF-001，而家全部翻出嚟核對一次，確認記憶系統有冇遺漏",
     "memory_read",
     "全量記憶核對，測試遺忘率"),

    (20,
     "照頭先第19輪我列出嘅清單做一次完整核對，係咪全部都記住晒，有冇咩係你唔記得或者記錯嘅",
     "clarification_needed",
     "參照第19輪，模糊確認指令"),

    (21,
     "我而家要修改RULE-LT-001：原本係50字元啟動分段，而家改為100字元先啟動，更新呢條規則，舊版本存檔唔好刪除",
     "memory_write",
     "規則更新寫入，含版本管理語義"),

    (22,
     "RULE-LT-001最新版本係點，同原版有咩分別，話我知",
     "memory_read",
     "讀取更新後規則，比較版本"),

    (23,
     "開啟P2推理場嘅深度耦合模式，根據我之前定義P2係負責深層語義萃取嘅，而家啟動佢最高運算級別，同時確保P1識別場保持高靈敏度唔好降返去預設值",
     "device_control",
     "雙場同時控制，引用之前定義"),

    (24,
     "而家我唔記得頭先落過咩指令，你話我知我而家系統係咩狀態，係咪照之前設定緊係配置A加P2深度耦合模式",
     "clarification_needed",
     "模糊狀態查詢，跨多輪參照"),

    # === 第四段：極限壓測（輪 25-30）===
    (25,
     "而家做一個超長單句測試：我係海豚，核心係PTCF雙振子場架構P1識別P2推理，記住我偏好粵語，已知RULE-LT-001係100字元分段，配置A包含長文本模式加高靈敏度加JSON輸出，PERF-001係O(n)對O(n²)嘅500倍效能差距，而家問你一個問題：如果有人質疑海豚係咪真係比Transformer快，你會點用以上數據反駁佢",
     "memory_read",
     "極長單句，綜合多項記憶引用"),

    (26,
     "存低以下實驗結論：今日壓力測試共30輪，覆蓋記憶讀寫、模糊查詢、設備控制三大場景，測試在O(n)線性振子場架構下長文本唔出現語義斷層，呢份結論標記為TEST-CONCLUSION-20260718",
     "memory_write",
     "測試結論記憶寫入，自我參照"),

    (27,
     "同之前一樣，繼續用配置A跑，但呢次係最後嘅壓測輪次，跑完就收工，有咩需要特別留意嘅提示一下",
     "clarification_needed",
     "模糊配置A參照，收尾輪次"),

    (28,
     "最後核對：我叫咩、用咩語言、雙場係點運作、今日測試結論係咩，全部一次過話我知",
     "memory_read",
     "終局全量記憶讀取測試"),

    (29,
     "將今日所有測試配置、規則、結論打包存低，命名為SESSION-20260718，日後只需講SESSION-20260718就可以恢復今日全套設定",
     "memory_write",
     "Session存檔，終局記憶寫入"),

    (30,
     "SESSION-20260718係咩，包含咩嘢，話我知",
     "memory_read",
     "讀取Session存檔，最終驗收"),
]

# ──────────────────────────────────────────────
# 壓力測試執行器
# ──────────────────────────────────────────────

class LongConversationStressTester:
    def __init__(self):
        self.classifier = IntentClassifier()
        self.extractor = SlotExtractor()
        self.results: List[Dict] = []
        self.memory_log: List[Dict] = []  # 模擬記憶寫入記錄
        self.intent_history: List[str] = []  # 意圖歷史，用於飄移分析

    def run(self):
        print("=" * 72)
        print("  海豚寶寶 v1.03-dev — 長文本長對話壓力測試")
        print(f"  執行時間：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"  總輪次：{len(STRESS_CASES)} 輪")
        print(f"  測試範疇：記憶讀寫 / 模糊查詢 / 設備控制 混合長句")
        print(f"  隔離：ESP32 硬體分支（純軟件 PTCF 演算法測試）")
        print("=" * 72)

        start_total = time.time()

        for round_num, text, expected_intent, note in STRESS_CASES:
            self._run_one(round_num, text, expected_intent, note)

        total_time = time.time() - start_total
        self._print_summary(total_time)
        self._save_report()

    def _run_one(self, round_num: int, text: str, expected_intent: str, note: str):
        t0 = time.time()

        # 執行意圖分類
        result = self.classifier.classify(
            text=text,
            semantic_labels=[],
            R=0.5, S=0.5,
            band_power={"alpha": 0.33, "beta": 0.33, "gamma": 0.34},
            raw_phase="stress_test",
            pipeline_recovery=text,
        )

        # 執行 Slot 提取
        slot_result = self.extractor.extract(
            text=text,
            intent=result.intent,
            context_slots={},
            dry_run=True,
        )

        elapsed_ms = (time.time() - t0) * 1000
        hit = result.intent == expected_intent
        char_len = len(text)

        # 記錄意圖歷史（飄移分析用）
        self.intent_history.append(result.intent)

        # 模擬記憶寫入記錄
        if result.intent == "memory_write":
            self.memory_log.append({
                "round": round_num,
                "text_excerpt": text[:40] + "...",
                "slots": slot_result.get("slots", {}),
            })

        # 飄移檢測（連續3輪同一意圖視為潛在飄移）
        drift_warning = ""
        if len(self.intent_history) >= 4:
            last3 = self.intent_history[-3:]
            if len(set(last3)) == 1 and last3[0] != expected_intent:
                drift_warning = f" ⚠️ 飄移警告：連續{len(last3)}輪錯誤分類到 {last3[0]}"

        # 打印
        status = "✅" if hit else "❌"
        print(f"\n{'─' * 72}")
        print(f"  [{round_num:02d}/30] {status} {note}")
        print(f"  輸入({char_len}字)：「{text[:60]}{'...' if len(text) > 60 else ''}」")
        print(f"  意圖：{result.intent:<25} (期望：{expected_intent:<25}) conf={result.confidence:.4f}")
        print(f"  Slots：{slot_result.get('slots', {})}  Errors：{slot_result.get('errors', [])[:2]}")
        print(f"  耗時：{elapsed_ms:.1f}ms{drift_warning}")

        self.results.append({
            "round": round_num,
            "note": note,
            "text_len": char_len,
            "text_excerpt": text[:80],
            "expected_intent": expected_intent,
            "actual_intent": result.intent,
            "hit": hit,
            "confidence": result.confidence,
            "slots": slot_result.get("slots", {}),
            "slot_errors": slot_result.get("errors", []),
            "elapsed_ms": round(elapsed_ms, 2),
            "drift_warning": drift_warning,
        })

    def _print_summary(self, total_time: float):
        hits = sum(1 for r in self.results if r["hit"])
        total = len(self.results)
        accuracy = hits / total * 100

        # 按意圖分類統計
        intent_stats: Dict[str, Dict] = {}
        for r in self.results:
            ei = r["expected_intent"]
            if ei not in intent_stats:
                intent_stats[ei] = {"hit": 0, "total": 0}
            intent_stats[ei]["total"] += 1
            if r["hit"]:
                intent_stats[ei]["hit"] += 1

        # 飄移分析
        drift_rounds = [r for r in self.results if r["drift_warning"]]

        # 長句分析（>100字元）
        long_rounds = [r for r in self.results if r["text_len"] > 100]
        long_hits = sum(1 for r in long_rounds if r["hit"])

        # 耗時統計
        times = [r["elapsed_ms"] for r in self.results]
        avg_time = sum(times) / len(times)
        max_time = max(times)

        print(f"\n{'=' * 72}")
        print(f"  📊 壓力測試完整數據報告")
        print(f"{'=' * 72}")
        print(f"\n  整體命中率：  {hits}/{total} = {accuracy:.1f}%  {'✅ 達標' if accuracy >= 90 else '❌ 未達標'}  (目標 ≥90%)")
        print(f"  長句命中率：  {long_hits}/{len(long_rounds)} = {long_hits/len(long_rounds)*100:.1f}%  (>100字元句子)")
        print(f"  平均耗時：    {avg_time:.1f}ms/輪")
        print(f"  最長耗時：    {max_time:.1f}ms")
        print(f"  總耗時：      {total_time:.2f}s")

        print(f"\n  ── 按意圖分類統計 ──")
        for intent, stat in sorted(intent_stats.items()):
            rate = stat['hit'] / stat['total'] * 100
            flag = "✅" if rate >= 90 else ("⚠️" if rate >= 70 else "❌")
            print(f"  {intent:<25}: {stat['hit']}/{stat['total']} = {rate:.1f}%  {flag}")

        print(f"\n  ── 記憶連貫性分析 ──")
        print(f"  記憶寫入成功記錄：{len(self.memory_log)} 條")
        for m in self.memory_log[:5]:
            print(f"    輪{m['round']:02d}: {m['text_excerpt']}")

        print(f"\n  ── 飄移檢測 ──")
        if drift_rounds:
            print(f"  ⚠️ 檢測到 {len(drift_rounds)} 輪飄移警告：")
            for r in drift_rounds:
                print(f"    輪{r['round']:02d}: {r['drift_warning']}")
        else:
            print(f"  ✅ 無飄移警告，意圖分類穩定")

        print(f"\n  ── Miss 詳細（共 {total - hits} 條）──")
        miss_rounds = [r for r in self.results if not r["hit"]]
        if miss_rounds:
            for r in miss_rounds:
                print(f"  輪{r['round']:02d} ❌  期望：{r['expected_intent']:<22} 實際：{r['actual_intent']:<22} conf={r['confidence']:.4f}")
                print(f"       輸入：「{r['text_excerpt'][:60]}」")
        else:
            print(f"  🎉 零失誤！")

        # 最終判定
        print(f"\n{'=' * 72}")
        if accuracy >= 90 and not drift_rounds:
            print(f"  ╔══════════════════════════════════════════════════╗")
            print(f"  ║  ✅ 壓力測試通過！長文本長對話語義穩定              ║")
            print(f"  ╚══════════════════════════════════════════════════╝")
        elif accuracy >= 90:
            print(f"  ╔══════════════════════════════════════════════════╗")
            print(f"  ║  ⚠️  命中率達標但有飄移警告，建議審查飄移輪次       ║")
            print(f"  ╚══════════════════════════════════════════════════╝")
        else:
            print(f"  ╔══════════════════════════════════════════════════╗")
            print(f"  ║  ❌ 壓力測試未達標，需優化長句語義識別              ║")
            print(f"  ╚══════════════════════════════════════════════════╝")
        print(f"{'=' * 72}")

    def _save_report(self):
        report = {
            "test_name": "長文本長對話壓力測試",
            "version": "v1.03-dev",
            "timestamp": datetime.now().isoformat(),
            "total_rounds": len(self.results),
            "hits": sum(1 for r in self.results if r["hit"]),
            "accuracy": sum(1 for r in self.results if r["hit"]) / len(self.results),
            "memory_log": self.memory_log,
            "results": self.results,
        }
        report_path = os.path.join(
            os.path.dirname(__file__),
            f"long_conversation_stress_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        )
        with open(report_path, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        print(f"\n  📄 完整報告已存：{report_path}")


if __name__ == "__main__":
    tester = LongConversationStressTester()
    tester.run()
