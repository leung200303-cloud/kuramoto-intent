"""
三語切換專項測試 — 中英粵混合意圖識別驗證
20輪，覆蓋：
  A) 純普通話（5輪）
  B) 純英文（4輪）
  C) 粵英夾雜（6輪）
  D) 粵普夾雜（5輪）
全部覆蓋四大意圖，全程隔離ESP32硬體模塊。
目標：命中率 ≥90%，零語義飄移。
"""
import sys, os, json, time
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))
from intent_classifier import IntentClassifier

CASES = [
    # ── A. 純普通話 ──
    (1,  "帮我记住我的名字叫阿明",
         "memory_write",       "A-普通话-记忆写入"),
    (2,  "我之前说的Kuramoto参数是什么设置",
         "memory_read",        "A-普通话-参数查询"),
    (3,  "打开高灵敏度模式和标准模式有什么区别",
         "memory_read",        "A-普通话-含开启字+对比查询"),
    (4,  "这个系统怎么比Transformer好，可以解释一下吗",
         "clarification_needed","A-普通话-架构咨询"),
    (5,  "暂停后台进程，只保留P1识别场运行",
         "device_control",     "A-普通话-设备控制"),

    # ── B. 純英文 ──
    (6,  "remember my preferred language is Cantonese",
         "memory_write",       "B-English-memory write"),
    (7,  "what was the kappa_0 parameter we set earlier",
         "memory_read",        "B-English-param query"),
    (8,  "can you explain how P1 and P2 fields cooperate",
         "clarification_needed","B-English-arch explain"),
    (9,  "freeze the auxiliary oscillator modules, keep P1 active",
         "device_control",     "B-English-device control"),

    # ── C. 粵英夾雜 ──
    (10, "幫我 save 低今日嘅 golden config，threshold=0.3",
         "memory_write",       "C-粵英-save配置"),
    (11, "run 咗嘅 48-item test 結果係幾多 accuracy",
         "memory_read",        "C-粵英-測試結果查詢"),
    (12, "PTCF engine 嘅 latency 係幾多 ms per round",
         "memory_read",        "C-粵英-性能查詢"),
    (13, "can you 解釋下 P2 推理場係點 work 嘅",
         "clarification_needed","C-粵英-架構解釋"),
    (14, "pause 曬所有 background 模塊，只留 P1 field",
         "device_control",     "C-粵英-設備控制"),
    (15, "記住我唔 prefer 用 Transformer，我鍾意 PTCF",
         "memory_write",       "C-粵英-偏好記憶"),

    # ── D. 粵普夾雜 ──
    (16, "帮我记住今日压测嘅黄金参数：kappa_0=7.5",
         "memory_write",       "D-粵普-參數記憶"),
    (17, "之前讲过嘅30轮压测命中率係幾多",
         "memory_read",        "D-粵普-壓測結果"),
    (18, "呢个系统准备好开源没有，现在是什么状态",
         "clarification_needed","D-粵普-開源狀態"),
    (19, "冻结辅助模块，确保P1识别场係稳定运行嘅",
         "device_control",     "D-粵普-設備控制"),
    (20, "记住我叫海豚，风格係直接落指令唔需要解释",
         "memory_write",       "D-粵普-用戶偏好記憶"),
]

class TrilingualTester:
    def __init__(self):
        self.classifier = IntentClassifier()
        self.results = []

    def run(self):
        print("=" * 72)
        print("  海豚寶寶 — 三語切換專項測試（中英粵混合意圖識別驗證）")
        print(f"  執行時間：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"  總輪次：{len(CASES)} 輪  |  目標：≥90% 命中率  |  ESP32 完全隔離")
        print("=" * 72)

        start = time.time()
        for rn, text, exp, note in CASES:
            t0 = time.time()
            r = self.classifier.classify(
                text=text, semantic_labels=[], R=0.5, S=0.5,
                band_power={"alpha":0.33,"beta":0.33,"gamma":0.34}
            )
            ms = (time.time() - t0) * 1000
            hit = r.intent == exp
            status = "✅" if hit else "❌"
            print(f"  [{rn:02d}/20] {status} {note}")
            print(f"    輸入：「{text}」")
            print(f"    意圖：{r.intent:<25} 期望：{exp:<25} conf={r.confidence:.3f}  {ms:.1f}ms")
            self.results.append({
                "round": rn, "note": note, "text": text,
                "expected": exp, "actual": r.intent,
                "hit": hit, "conf": r.confidence, "ms": round(ms, 1)
            })

        elapsed = time.time() - start
        self._summary(elapsed)
        self._save()

    def _summary(self, elapsed):
        hits = sum(1 for r in self.results if r["hit"])
        total = len(self.results)
        rate = hits / total * 100

        cats = {"A": [], "B": [], "C": [], "D": []}
        for r in self.results:
            cats[r["note"][0]].append(r["hit"])

        print(f"\n{'='*72}")
        print(f"  📊 三語切換測試報告")
        print(f"{'='*72}")
        print(f"  整體命中率：{hits}/{total} = {rate:.1f}%  {'✅ 達標' if rate>=90 else '❌ 未達標'}  (目標 ≥90%)")
        print(f"  總耗時：{elapsed:.3f}s  均值：{sum(r['ms'] for r in self.results)/total:.1f}ms/輪")
        print()

        labels = {
            "A": "純普通話", "B": "純英文",
            "C": "粵英夾雜", "D": "粵普夾雜"
        }
        for cat, label in labels.items():
            h = sum(cats[cat]); t = len(cats[cat])
            print(f"  {cat}類 {label}：{h}/{t} = {h/t*100:.1f}%  {'✅' if h==t else '❌'}")

        # 按意圖分類統計
        intent_hits = {}
        intent_total = {}
        for r in self.results:
            e = r["expected"]
            intent_hits[e] = intent_hits.get(e, 0) + (1 if r["hit"] else 0)
            intent_total[e] = intent_total.get(e, 0) + 1

        print()
        print("  按意圖分類：")
        for intent, total_c in sorted(intent_total.items()):
            h = intent_hits[intent]
            pct = h / total_c * 100
            print(f"    {intent:<28} {h}/{total_c} = {pct:.0f}%  {'✅' if h==total_c else '⚠️'}")

        miss = [r for r in self.results if not r["hit"]]
        print(f"\n  ── Miss 清單（共 {len(miss)} 條）──")
        if not miss:
            print("  🎉 零錯判！")
        for r in miss:
            print(f"  輪{r['round']:02d} ❌ {r['note']}")
            print(f"       「{r['text']}」")
            print(f"       實際：{r['actual']}  期望：{r['expected']}  conf={r['conf']:.3f}")
            # 即時修復建議
            a, e = r["actual"], r["expected"]
            if a == "device_control" and e in ("memory_read", "memory_write"):
                print(f"       → 操作詞搶分，需加演算法/配置主體保護規則")
            elif a == "clarification_needed" and e in ("memory_read", "memory_write", "device_control"):
                print(f"       → clarification 過強，需加豁免規則")
            elif a in ("memory_read", "memory_write") and e == "clarification_needed":
                print(f"       → 缺少對應語言嘅 clarification pattern")
            elif a == "unknown":
                print(f"       → 該語言/混合句型缺 pattern，需補充")

        print(f"\n{'='*72}")
        if rate >= 90:
            print(f"  ✅ 三語切換驗證通過 — 文字模塊正式封版，可開始圖像 PoC")
        else:
            print(f"  ❌ 未達標 — 需補充對應語言 pattern 後再封版")
        print(f"{'='*72}")

    def _save(self):
        path = os.path.join(
            os.path.dirname(__file__),
            f"trilingual_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        )
        with open(path, "w", encoding="utf-8") as f:
            json.dump({
                "timestamp": datetime.now().isoformat(),
                "results": self.results
            }, f, ensure_ascii=False, indent=2)
        print(f"\n  📄 報告已存：{path}")

if __name__ == "__main__":
    TrilingualTester().run()
