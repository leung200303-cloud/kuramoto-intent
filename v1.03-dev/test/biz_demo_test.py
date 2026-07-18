"""
商務試用場景專項測試 — 模擬合約評審人員測試
28輪，四類客戶常見發問：
  A) 詢問演算法參數（7輪）
  B) 查閱實驗報告（7輪）
  C) 存開源配置（7輪）
  D) 模糊諮詢架構（7輪）
全部夾雜易混淆動詞，隔離ESP32硬體模塊。
"""
import sys, os, json, time
from datetime import datetime
from typing import List, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))
from intent_classifier import IntentClassifier

CASES: List[Tuple[int, str, str, str]] = [
    # ── A. 詢問演算法參數 ──
    (1,  "Kuramoto振子場嘅同步閾值係咩，而家設定係幾多",           "memory_read",   "A-演算法參數查詢"),
    (2,  "PTCF引擎入面kappa_0同D0兩個參數點解噉設定",             "memory_read",   "A-雙參數查詢"),
    (3,  "啟動相位耦合模式之後，振子嘅收斂速度大概係幾快",          "memory_read",   "A-含啟動字+性能查詢"),
    (4,  "gamma_tau設為0.3係有咩科學依據",                        "memory_read",   "A-參數科學依據"),
    (5,  "修改threshold之後，分類準確率會點變化",                  "memory_read",   "A-含修改字+效果查詢"),
    (6,  "關閉band_power濾波係咪會影響意圖識別精度",               "memory_read",   "A-含關閉字+參數查詢"),
    (7,  "開啟高靈敏度模式同標準模式有咩分別",                     "memory_read",   "A-含開啟字+對比查詢"),

    # ── B. 查閱實驗報告 ──
    (8,  "今日跑完嘅48項意圖測試結果係咩",                        "memory_read",   "B-測試報告查詢"),
    (9,  "30輪長文本壓力測試嘅命中率係幾多",                       "memory_read",   "B-壓測結果查詢"),
    (10, "翻出P1場同P2場嘅耦合實驗數據",                          "memory_read",   "B-實驗數據查詢"),
    (11, "啟動記錄查閱模式，調出所有同Kuramoto有關嘅實驗報告",      "memory_read",   "B-含啟動字+報告查詢"),
    (12, "之前跑過嘅野生雜句測試錯例有幾多條",                     "memory_read",   "B-錯例統計"),
    (13, "開啟audit日誌，查返今日所有測試嘅執行記錄",              "memory_read",   "B-含開啟字+日誌查詢"),
    (14, "修改前後命中率對比報告係點",                            "memory_read",   "B-含修改字+對比查詢"),

    # ── C. 存開源配置 ──
    (15, "幫我記住而家嘅黃金參數組合：threshold=0.3, kappa_0=7.5", "memory_write",  "C-黃金參數記憶"),
    (16, "存低P1識別場嘅最優配置，標記為GOLDEN-CONFIG-001",        "memory_write",  "C-配置寫入"),
    (17, "登記今日成功跑過嘅30輪壓測係用咩參數",                   "memory_write",  "C-壓測參數記憶"),
    (18, "將開源發布版本嘅README核心描述記入系統備忘",              "memory_write",  "C-README備忘"),
    (19, "啟動配置歸檔模式，把今日所有測試設定打包存低",            "memory_write",  "C-含啟動字+歸檔寫入"),
    (20, "修改GOLDEN-CONFIG-001，加入野生測試結果作為補充",         "memory_write",  "C-含修改字+配置更新"),
    (21, "關閉試運行標記，正式存入生產配置庫",                     "memory_write",  "C-含關閉字+正式存入"),

    # ── D. 模糊諮詢架構 ──
    (22, "呢個系統係點解比Transformer好嘅",                       "clarification_needed", "D-架構對比詢問"),
    (23, "我唔係好明P1同P2係點合作嘅，可唔可以解釋下",             "clarification_needed", "D-雙場機制詢問"),
    (24, "啟動演示模式，俾我睇下海豚寶寶係點運作嘅",               "clarification_needed", "D-含啟動字+演示請求"),
    (25, "照之前講嘅架構再解釋一次",                              "clarification_needed", "D-前文參照架構"),
    (26, "呢個方案而家係咩狀態，準備好開源未",                     "clarification_needed", "D-開源狀態詢問"),
    (27, "修改咗咁多次，而家個系統係咪穩定",                       "clarification_needed", "D-含修改字+穩定性詢問"),
    (28, "關於海豚寶寶嘅核心競爭優勢，你係咪可以一句話概括",        "clarification_needed", "D-核心優勢概括"),
]

class BizDemoTester:
    def __init__(self):
        self.classifier = IntentClassifier()
        self.results = []

    def run(self):
        print("=" * 72)
        print("  海豚寶寶 — 商務試用場景專項測試（模擬合約評審人員）")
        print(f"  執行時間：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"  總輪次：{len(CASES)} 輪  |  目標：≥95% 命中率")
        print("=" * 72)

        start = time.time()
        for rn, text, exp, note in CASES:
            t0 = time.time()
            r = self.classifier.classify(text=text, semantic_labels=[], R=0.5, S=0.5,
                                         band_power={"alpha":0.33,"beta":0.33,"gamma":0.34})
            ms = (time.time()-t0)*1000
            hit = r.intent == exp
            status = "✅" if hit else "❌"
            print(f"  [{rn:02d}/28] {status} {note}")
            print(f"    輸入：「{text}」")
            print(f"    意圖：{r.intent:<25} (期望：{exp:<25}) conf={r.confidence:.3f}")
            self.results.append({"round":rn,"note":note,"text":text,"expected":exp,
                                 "actual":r.intent,"hit":hit,"conf":r.confidence,"ms":round(ms,1)})

        elapsed = time.time()-start
        self._summary(elapsed)
        self._save()

    def _summary(self, elapsed):
        hits = sum(1 for r in self.results if r["hit"])
        total = len(self.results)
        rate = hits/total*100

        # 分類統計
        cats = {"A":[],"B":[],"C":[],"D":[]}
        for r in self.results:
            cats[r["note"][0]].append(r["hit"])

        print(f"\n{'='*72}")
        print(f"  📊 商務試用場景測試報告")
        print(f"{'='*72}")
        print(f"  整體命中率：{hits}/{total} = {rate:.1f}%  {'✅ 達標' if rate>=95 else '❌ 未達標'}  (目標 ≥95%)")
        print(f"  總耗時：{elapsed:.2f}s  平均：{sum(r['ms'] for r in self.results)/total:.1f}ms/輪")
        print()
        for cat, label in [("A","演算法參數查詢"),("B","查閱實驗報告"),
                            ("C","存開源配置"),("D","模糊諮詢架構")]:
            h = sum(cats[cat]); t = len(cats[cat])
            print(f"  {cat}類 {label}：{h}/{t} = {h/t*100:.1f}%  {'✅' if h/t>=0.9 else '❌'}")

        miss = [r for r in self.results if not r["hit"]]
        print(f"\n  ── Miss 清單（共{len(miss)}條）──")
        for r in miss:
            print(f"  輪{r['round']:02d} ❌ {r['note']}")
            print(f"       「{r['text']}」")
            print(f"       實際：{r['actual']}  期望：{r['expected']}  conf={r['conf']:.3f}")

        if rate < 95:
            print(f"\n  ── 即時修復方案 ──")
            for r in miss:
                a, e = r["actual"], r["expected"]
                print(f"  輪{r['round']:02d}：{a}→{e}：「{r['text'][:30]}」")
                if a=="device_control" and e in ("memory_read","memory_write"):
                    print(f"       → 含軟件術語+操作詞，需加算法主體保護規則")
                elif a=="clarification_needed" and e in ("memory_read","memory_write"):
                    print(f"       → clarification 過強，需降低前文參照 pattern 優先級")
                elif a=="memory_read" and e=="memory_write":
                    print(f"       → 含「話我知/存左未」觸發 read，需加 save+確認→write 規則")

        print(f"\n{'='*72}")
        verdict = "✅ 商務演示可用" if rate>=95 else "❌ 需修復先演示"
        print(f"  {verdict}")
        print(f"{'='*72}")

    def _save(self):
        path = os.path.join(os.path.dirname(__file__),
            f"biz_demo_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json")
        with open(path,"w",encoding="utf-8") as f:
            json.dump({"timestamp":datetime.now().isoformat(),"results":self.results},f,ensure_ascii=False,indent=2)
        print(f"\n  📄 報告已存：{path}")

if __name__=="__main__":
    BizDemoTester().run()
