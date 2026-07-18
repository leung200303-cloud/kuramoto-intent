"""
野生輸入雜句測試 — 模擬陌生用戶隨意提問
測試目標：
  1. 25輪隨機粵語雜句，夾雜口語、半截句、話題跳轉、英文術語、硬體字眼+記憶查詢混合
  2. 模擬外人隨口亂講，唔係海豚寶寶熟悉用戶
  3. 記錄誤判、輸出錯例清單同修補建議
  4. 完全隔離ESP32正式控制流程，只做文字語義判斷

判斷標準：
  - 唔輸出 unknown（完全唔識）係基本要求
  - 意圖歸類合理（允許有歧義，但唔能亂歸）
  - 置信度 >= 0.15 視為有效（唔係 unknown）
"""
import sys
import os
import json
import time
from datetime import datetime
from typing import List, Dict, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))
from intent_classifier import IntentClassifier

# ──────────────────────────────────────────────
# 25輪野生雜句測試用例
# 格式：(輪次, 輸入, 合理意圖列表, 備註)
# 合理意圖列表：接受任何一個都算通過
# ──────────────────────────────────────────────
WILD_CASES: List[Tuple[int, str, List[str], str]] = [
    # === 口語粗話/感嘆句 ===
    (1,  "啊咁快㗎", ["clarification_needed", "social_greeting"], "感嘆短句"),
    (2,  "你呢條友識唔識野㗎", ["clarification_needed", "query_identity"], "粗口質疑句"),
    (3,  "得㗎啦唔使咁複雜", ["clarification_needed"], "口語否定句"),
    (4,  "哦原來係噉", ["clarification_needed", "social_greeting"], "領悟短句"),
    (5,  "係囉我知㗎", ["clarification_needed", "social_greeting"], "確認短句"),

    # === 半截句/跳轉話題 ===
    (6,  "個Kuramoto振子場係咪", ["memory_read", "clarification_needed"], "半截問句"),
    (7,  "開啟…唔係，等等", ["clarification_needed", "device_control"], "中途改主意"),
    (8,  "算㗎喇你話點就點", ["clarification_needed"], "放棄主導句"),
    (9,  "我諗緊…即係話", ["clarification_needed"], "思考中途句"),
    (10, "P1 P2 double field…你明咩我意思", ["memory_read", "clarification_needed"], "英粵混雜半截"),

    # === 夾雜英文術語 ===
    (11, "點解個PTCF engine跑起嚟咁慢", ["memory_read", "clarification_needed"], "英文技術詞+粵語問句"),
    (12, "save一下呢個config入system memory", ["memory_write"], "英文寫入指令"),
    (13, "check下個intent classifier係咪正常", ["memory_read", "device_control"], "英文技術查詢"),
    (14, "run個test suite俾我睇下", ["device_control"], "英文執行指令"),
    (15, "你個model係用咩architecture㗎", ["memory_read", "clarification_needed"], "英文架構查詢"),

    # === 硬體字眼+記憶查詢混合 ===
    (16, "個ESP32係唔係已經記住晒設定", ["memory_read"], "硬體+記憶查詢"),
    (17, "開啟vibration模式，記住我偏好係low frequency", ["memory_write", "device_control"], "開啟+記憶混合"),
    (18, "係咪要重新啟動先可以讀到之前存低嘅記憶", ["memory_read", "clarification_needed"], "啟動+記憶讀混合"),
    (19, "save個硬件設定然後話我知存左未", ["memory_write"], "硬件save+確認"),
    (20, "喚醒系統之後佢記唔記得我叫海豚", ["memory_read", "device_control"], "喚醒+記憶查詢"),

    # === 陌生用戶亂問 ===
    (21, "你係咩嚟㗎", ["query_identity", "clarification_needed"], "直接問身份"),
    (22, "點用㗎呢個嘢", ["clarification_needed"], "完全唔識用"),
    (23, "記住我唔鍾意重複", ["memory_write"], "簡短記憶偏好"),
    (24, "幫我記低：開機密碼係1234", ["memory_write"], "記憶寫入+敏感資訊"),
    (25, "喂呢個係唔係AI", ["query_identity", "social_greeting"], "最基本身份問題"),
]

class WildInputTester:
    def __init__(self):
        self.classifier = IntentClassifier()
        self.results: List[Dict] = []

    def run(self):
        print("=" * 72)
        print("  海豚寶寶 — 野生雜句輸入壓力測試（模擬陌生用戶）")
        print(f"  執行時間：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"  總輪次：{len(WILD_CASES)} 輪")
        print(f"  判斷標準：意圖歸類合理（接受多個合理意圖），非unknown")
        print("=" * 72)

        start = time.time()
        for round_num, text, acceptable, note in WILD_CASES:
            self._run_one(round_num, text, acceptable, note)

        elapsed = time.time() - start
        self._print_summary(elapsed)
        self._save_report()

    def _run_one(self, round_num, text, acceptable, note):
        t0 = time.time()
        result = self.classifier.classify(text=text, semantic_labels=[], R=0.5, S=0.5,
                                          band_power={"alpha": 0.33, "beta": 0.33, "gamma": 0.34})
        ms = (time.time() - t0) * 1000

        hit = result.intent in acceptable
        not_unknown = result.intent != "unknown"
        status = "✅" if hit else ("⚠️" if not_unknown else "❌")

        print(f"\n{'─'*72}")
        print(f"  [{round_num:02d}/25] {status} {note}")
        print(f"  輸入：「{text}」")
        print(f"  意圖：{result.intent:<25} conf={result.confidence:.4f}  接受：{acceptable}")
        print(f"  耗時：{ms:.1f}ms")

        self.results.append({
            "round": round_num, "note": note, "text": text,
            "acceptable": acceptable, "actual": result.intent,
            "confidence": result.confidence, "hit": hit,
            "not_unknown": not_unknown, "elapsed_ms": round(ms, 2),
        })

    def _print_summary(self, elapsed):
        hits = sum(1 for r in self.results if r["hit"])
        not_unknowns = sum(1 for r in self.results if r["not_unknown"])
        total = len(self.results)

        print(f"\n{'='*72}")
        print(f"  📊 野生雜句測試報告")
        print(f"{'='*72}")
        print(f"  意圖合理率：{hits}/{total} = {hits/total*100:.1f}%  {'✅' if hits/total >= 0.8 else '⚠️'}  (目標 ≥80%)")
        print(f"  非unknown率：{not_unknowns}/{total} = {not_unknowns/total*100:.1f}%  {'✅' if not_unknowns/total >= 0.9 else '❌'}  (目標 ≥90%)")
        print(f"  平均耗時：{sum(r['elapsed_ms'] for r in self.results)/total:.1f}ms")
        print(f"  總耗時：{elapsed:.2f}s")

        miss = [r for r in self.results if not r["hit"]]
        unknowns = [r for r in self.results if not r["not_unknown"]]

        print(f"\n  ── 不合理分類（共{len(miss)}條）──")
        for r in miss:
            mark = "❌ unknown" if not r["not_unknown"] else "⚠️ 誤判"
            print(f"  輪{r['round']:02d} {mark}：「{r['text']}」")
            print(f"       實際：{r['actual']}  接受：{r['acceptable']}")

        print(f"\n  ── 修補建議 ──")
        if unknowns:
            print(f"  ❌ {len(unknowns)}條 unknown — 需補對應pattern：")
            for r in unknowns:
                print(f"     「{r['text']}」→ 建議歸類：{r['acceptable'][0]}")
        wrong = [r for r in miss if r["not_unknown"]]
        if wrong:
            print(f"  ⚠️  {len(wrong)}條誤判 — 需調整優先級：")
            for r in wrong:
                print(f"     「{r['text']}」實際：{r['actual']} 應為：{r['acceptable'][0]}")
        if not miss:
            print(f"  ✅ 全部合理，無需修補")

        print(f"\n{'='*72}")
        if hits/total >= 0.8 and not_unknowns/total >= 0.9:
            print(f"  ╔══════════════════════════════════════╗")
            print(f"  ║  ✅ 野生輸入測試通過！                ║")
            print(f"  ╚══════════════════════════════════════╝")
        else:
            print(f"  ╔══════════════════════════════════════╗")
            print(f"  ║  ⚠️  部分場景需補強，見修補建議        ║")
            print(f"  ╚══════════════════════════════════════╝")
        print(f"{'='*72}")

    def _save_report(self):
        path = os.path.join(os.path.dirname(__file__),
            f"wild_input_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"timestamp": datetime.now().isoformat(),
                       "total": len(self.results),
                       "results": self.results}, f, ensure_ascii=False, indent=2)
        print(f"\n  📄 報告已存：{path}")

if __name__ == "__main__":
    WildInputTester().run()
