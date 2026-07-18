"""
無限循環隨機壓測框架 — 海豚寶寶文字語義模塊
================================================
每輪隨機抽取30條句子，覆蓋：
  - 純粵語 / 普通話 / 英文 / 粵英混雜 / 粵普混雜
  - 意圖：memory_write / memory_read / device_control / clarification_needed
  - 難度：短句 / 長句 / 商務查詢 / 模糊歧義 / 口語感嘆

終止條件：連續5輪命中率 ≥95% → 停止，輸出封版報告
低於90%：即時輸出修復建議
全程隔離 ESP32 / 圖像 / 音頻模塊
"""
import sys, os, json, time, random
from datetime import datetime
from typing import List, Tuple

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))
from intent_classifier import IntentClassifier

# ──────────────────────────────────────────────
# 全量題庫（按意圖分類，每類80+條，按難度分層）
# ──────────────────────────────────────────────
POOL = {
    "memory_write": [
        # 粵語
        ("記住我叫阿明", "memory_write"),
        ("幫我記低今日嘅設定", "memory_write"),
        ("存低P1識別場嘅配置", "memory_write"),
        ("登記今日嘅測試參數", "memory_write"),
        ("把threshold=0.3寫入系統", "memory_write"),
        ("我鍾意直接落指令，記住", "memory_write"),
        ("記住我唔鍾意解釋太多", "memory_write"),
        ("標記呢個配置為GOLDEN-001", "memory_write"),
        ("幫我存低而家嘅黃金參數組合", "memory_write"),
        ("記入系統：我偏好粵語溝通", "memory_write"),
        ("將今日所有測試設定打包存低", "memory_write"),
        ("關閉試運行標記，正式存入生產配置", "memory_write"),
        ("備份今日嘅壓測數據", "memory_write"),
        ("寫入：kappa_0=7.5係最優設定", "memory_write"),
        ("記住我唔prefer重複解釋", "memory_write"),
        # 普通話
        ("帮我记住我的名字叫海豚", "memory_write"),
        ("记录今日的黄金参数：threshold=0.3", "memory_write"),
        ("保存P1识别场的最优配置", "memory_write"),
        ("把今天的压测参数记下来", "memory_write"),
        ("登记今日成功的测试设置", "memory_write"),
        ("存储：我的风格是直接下指令", "memory_write"),
        ("记住我不喜欢重复解释", "memory_write"),
        ("将黄金配置标记为GOLDEN-CONFIG-001", "memory_write"),
        # 英文
        ("remember my name is Dolphin", "memory_write"),
        ("save the golden config: threshold=0.3", "memory_write"),
        ("store my preference: Cantonese first", "memory_write"),
        ("note down: kappa_0=7.5 is optimal", "memory_write"),
        ("remember that I prefer direct commands", "memory_write"),
        ("save these parameters for future use", "memory_write"),
        # 粵英混雜
        ("幫我 save 低今日嘅 golden config", "memory_write"),
        ("記住我唔 prefer 用 Transformer", "memory_write"),
        ("store 今日壓測嘅 kappa_0=7.5", "memory_write"),
        ("save 低呢個 setting，標記為 PROD-001", "memory_write"),
        # 粵普混雜
        ("帮我记住今日压测嘅黄金参数：kappa_0=7.5", "memory_write"),
        ("记住我叫海豚，风格係直接落指令", "memory_write"),
        ("将開源配置存低，標記為正式版", "memory_write"),
        # 長句
        ("幫我記住而家嘅黃金參數組合：threshold=0.3, gamma_tau=0.3, kappa_0=7.5，係今日最好嘅一套", "memory_write"),
        ("請將今日三套測試全部達標呢個里程碑記入系統，作為商務演示嘅重要節點", "memory_write"),
        ("存低P1識別場嘅最優配置，標記為GOLDEN-CONFIG-001，下次直接調用", "memory_write"),
        ("帮我把今日所有成功的测试参数和配置记录下来，供下次直接使用", "memory_write"),
        # 邊界歧義（傾向write）
        ("修改GOLDEN-CONFIG-001，加入野生測試結果作為補充", "memory_write"),
        ("啟動配置歸檔模式，把今日所有測試設定存低", "memory_write"),
    ],

    "memory_read": [
        # 粵語
        ("我叫咩名", "memory_read"),
        ("上次設定係幾多", "memory_read"),
        ("之前講過嘅Kuramoto參數係點", "memory_read"),
        ("kappa_0設定係幾多", "memory_read"),
        ("30輪壓測命中率係幾多", "memory_read"),
        ("P1同P2場嘅實驗數據係咩", "memory_read"),
        ("48項測試結果係咩", "memory_read"),
        ("之前嘅黃金配置係幾多", "memory_read"),
        ("threshold設定有咩科學依據", "memory_read"),
        ("修改threshold之後準確率會點變化", "memory_read"),
        ("關閉band_power濾波係咪會影響精度", "memory_read"),
        ("開啟高靈敏度模式同標準模式有咩分別", "memory_read"),
        ("收斂速度大概係幾快", "memory_read"),
        ("錯例有幾多條", "memory_read"),
        ("之前跑過嘅野生雜句測試結果", "memory_read"),
        ("命中率係幾多", "memory_read"),
        ("我係邊個", "memory_read"),
        ("翻出P1場嘅耦合實驗數據", "memory_read"),
        # 普通話
        ("我之前说的Kuramoto参数是什么设置", "memory_read"),
        ("threshold设为0.3有什么科学依据", "memory_read"),
        ("打开高灵敏度模式和标准模式有什么区别", "memory_read"),
        ("命中率是多少", "memory_read"),
        ("压测结果是什么", "memory_read"),
        ("收敛速度大概是多少", "memory_read"),
        # 英文
        ("what was the kappa_0 parameter we set", "memory_read"),
        ("what is the accuracy of the 48-item test", "memory_read"),
        ("what's the difference between high-sensitivity and standard mode", "memory_read"),
        ("tell me the hit rate of the stress test", "memory_read"),
        ("what were the parameters used in the last run", "memory_read"),
        # 粵英混雜
        ("PTCF engine 嘅 latency 係幾多 ms", "memory_read"),
        ("run 咗嘅 48-item test 結果係幾多 accuracy", "memory_read"),
        ("之前讲过嘅30轮压测命中率係幾多", "memory_read"),
        # 長句
        ("根據PERF-001，而家預設輸入長度100字，Transformer需要100²次計算，海豚PTCF係點", "memory_read"),
        ("啟動相位耦合模式之後，振子嘅收斂速度大概係幾快，同標準模式比有咩分別", "memory_read"),
        ("Kuramoto振子場嘅同步閾值係咩，而家設定係幾多，有咩科學依據", "memory_read"),
        ("開啟audit日誌，查返今日所有測試嘅執行記錄", "memory_read"),
        ("修改前後命中率對比報告係點", "memory_read"),
    ],

    "device_control": [
        # 粵語
        ("暫停所有後台進程", "device_control"),
        ("凍結輔助振子模塊", "device_control"),
        ("啟動P1識別場", "device_control"),
        ("關閉閒置演算模塊", "device_control"),
        ("切換到深度耦合場模式", "device_control"),
        ("復位P2推理場", "device_control"),
        ("停止非必要後台運算", "device_control"),
        ("開啟高靈敏度模式", "device_control"),
        ("暫停而家所有非必要後台演算進程，只保留P1識別場", "device_control"),
        ("凍結輔助模塊，確保P1識別場穩定運行", "device_control"),
        ("重連串口校驗", "device_control"),
        ("切換至離線模式", "device_control"),
        # 普通話
        ("暂停后台进程，只保留P1识别场运行", "device_control"),
        ("冻结辅助模块，确保P1识别场稳定运行", "device_control"),
        ("关闭非必要的后台运算", "device_control"),
        ("启动P1识别场", "device_control"),
        ("切换到深度耦合模式", "device_control"),
        # 英文
        ("freeze the auxiliary oscillator modules, keep P1 active", "device_control"),
        ("pause all background processes", "device_control"),
        ("stop the non-essential background computation", "device_control"),
        ("halt the idle modules", "device_control"),
        ("keep only P1 field running", "device_control"),
        # 粵英混雜
        ("pause 曬所有 background 模塊，只留 P1 field", "device_control"),
        ("freeze 所有 auxiliary 振子模塊", "device_control"),
        # 長句
        ("啟動P2推理場深度耦合模式，根據之前定義P2係負責深層語義推理，而家要佢以高算力模式運行，確保P1識別場輸出嘅結果準確", "device_control"),
        ("暫停而家所有非必要嘅後台演算進程，只保留P1識別場同P2推理場嘅核心振子運算，其他輔助模塊暫時凍結", "device_control"),
    ],

    "clarification_needed": [
        # 粵語
        ("同之前一樣啦", "clarification_needed"),
        ("照舊", "clarification_needed"),
        ("唔使特意揀", "clarification_needed"),
        ("呢個系統係點解比Transformer好嘅", "clarification_needed"),
        ("可唔可以解釋P1同P2係點合作嘅", "clarification_needed"),
        ("而家係咩狀態，準備好開源未", "clarification_needed"),
        ("修改咗咁多次，係咪穩定", "clarification_needed"),
        ("關於核心競爭優勢，一句話概括", "clarification_needed"),
        ("照之前講嘅架構再解釋一次", "clarification_needed"),
        ("俾我睇下海豚寶寶係點運作嘅", "clarification_needed"),
        ("係但", "clarification_needed"),
        ("你話點就點", "clarification_needed"),
        ("等等", "clarification_needed"),
        ("你係咩嚟㗎", "clarification_needed"),
        ("再[行]一次", "clarification_needed"),
        # 普通話
        ("这个系统怎么比Transformer好，可以解释一下吗", "clarification_needed"),
        ("p1和p2是怎么合作的", "clarification_needed"),
        ("系统准备好开源了吗", "clarification_needed"),
        ("改了这么多次，现在稳定吗", "clarification_needed"),
        ("可以用一句话概括核心优势吗", "clarification_needed"),
        # 英文
        ("can you explain how P1 and P2 fields cooperate", "clarification_needed"),
        ("why is this better than Transformer", "clarification_needed"),
        ("is the system ready for open source", "clarification_needed"),
        ("how does the PTCF system work", "clarification_needed"),
        # 粵英混雜
        ("can you 解釋下 P2 推理場係點 work 嘅", "clarification_needed"),
        ("呢个系统准备好开源没有，现在是什么状态", "clarification_needed"),
        # 模糊歧義
        ("用配置A", "clarification_needed"),
        ("跑方案B", "clarification_needed"),
        ("算㗎喇", "clarification_needed"),
        ("唔係好明", "clarification_needed"),
        ("點解噉嘅", "clarification_needed"),
    ],
}

# 扁平化全題庫
ALL_CASES: List[Tuple[str, str]] = []
for intent, cases in POOL.items():
    ALL_CASES.extend(cases)

TARGET_PASS_ROUNDS = 5   # 連續N輪達標先停
TARGET_RATE = 0.95        # 95%
WARN_RATE = 0.90          # <90%觸發即時修復建議
SAMPLES_PER_ROUND = 30   # 每輪抽樣數

INTENT_COLORS = {
    "memory_write": "MW",
    "memory_read": "MR",
    "device_control": "DC",
    "clarification_needed": "CL",
}

class FuzzyLoopTester:
    def __init__(self):
        self.classifier = IntentClassifier()
        self.pass_streak = 0
        self.round_num = 0
        self.history = []

    def run(self):
        print("=" * 72)
        print("  🐬 海豚寶寶 — 無限循環隨機壓測（文字模塊漏洞掃描）")
        print(f"  終止條件：連續 {TARGET_PASS_ROUNDS} 輪命中率 ≥{TARGET_RATE*100:.0f}%")
        print(f"  每輪 {SAMPLES_PER_ROUND} 條隨機樣本 | 覆蓋中英粵三語 + 四大意圖")
        print(f"  ESP32 / 圖像 / 音頻模塊：完全隔離")
        print("=" * 72)

        while self.pass_streak < TARGET_PASS_ROUNDS:
            self.round_num += 1
            rate, misses = self._run_round()
            self.history.append({"round": self.round_num, "rate": rate, "misses": len(misses)})

            if rate >= TARGET_RATE:
                self.pass_streak += 1
                streak_bar = "🟢" * self.pass_streak + "⬜" * (TARGET_PASS_ROUNDS - self.pass_streak)
                print(f"\n  ✅ 輪{self.round_num:02d} 通過 {rate*100:.1f}%  達標連勝：{streak_bar} ({self.pass_streak}/{TARGET_PASS_ROUNDS})")
            else:
                self.pass_streak = 0
                print(f"\n  ❌ 輪{self.round_num:02d} 未達標 {rate*100:.1f}%  連勝重置 → 0/{TARGET_PASS_ROUNDS}")
                if rate < WARN_RATE:
                    self._print_fix_suggestions(misses)

            if self.round_num >= 50:
                print("\n  ⚠️  已達50輪上限，強制停止（仍未連續5輪達標，需人工審查）")
                break

        self._final_report()

    def _run_round(self) -> Tuple[float, list]:
        # 按意圖均衡抽樣（每個意圖抽 SAMPLES_PER_ROUND/4 條，確保覆蓋均衡）
        per_intent = SAMPLES_PER_ROUND // 4
        samples = []
        for intent, cases in POOL.items():
            chosen = random.sample(cases, min(per_intent, len(cases)))
            samples.extend(chosen)
        # 若不足30條補充隨機
        while len(samples) < SAMPLES_PER_ROUND:
            samples.append(random.choice(ALL_CASES))
        random.shuffle(samples)
        samples = samples[:SAMPLES_PER_ROUND]

        hits = 0
        misses = []
        intent_stats = {k: [0, 0] for k in POOL}  # [hit, total]

        for text, exp in samples:
            r = self.classifier.classify(
                text=text, semantic_labels=[], R=0.5, S=0.5,
                band_power={"alpha": 0.33, "beta": 0.33, "gamma": 0.34}
            )
            hit = r.intent == exp
            if hit:
                hits += 1
            else:
                misses.append({"text": text, "expected": exp, "actual": r.intent, "conf": r.confidence})
            if exp in intent_stats:
                intent_stats[exp][1] += 1
                if hit:
                    intent_stats[exp][0] += 1

        rate = hits / len(samples)

        # 簡明行報告
        intent_summary = " | ".join(
            f"{INTENT_COLORS.get(k,'??')} {v[0]}/{v[1]}"
            for k, v in intent_stats.items() if v[1] > 0
        )
        print(f"  輪{self.round_num:02d} [{rate*100:.1f}%] {hits}/{len(samples)}  {intent_summary}")

        return rate, misses

    def _print_fix_suggestions(self, misses: list):
        print(f"\n  ⚠️  命中率低於 {WARN_RATE*100:.0f}%，即時修復建議：")
        for m in misses:
            a, e = m["actual"], m["expected"]
            print(f"    ❌ 「{m['text'][:45]}」")
            print(f"       → {a} (conf={m['conf']:.3f})  期望：{e}")
            if a == "device_control" and e in ("memory_read", "memory_write"):
                print(f"       💊 含軟件術語+操作詞，需加演算法主體保護規則")
            elif a == "clarification_needed" and e in ("memory_read", "memory_write", "device_control"):
                print(f"       💊 clarification 過強，需加豁免規則（強記憶/硬件詞）")
            elif a in ("memory_read", "memory_write") and e == "clarification_needed":
                print(f"       💊 缺對應語言 clarification pattern")
            elif a == "unknown":
                print(f"       💊 完全無 pattern，需補充 {e} 對應語言詞")
            elif a == "memory_write" and e == "memory_read":
                print(f"       💊 句末無疑問詞，觸發了write；需加問句→read 尾詞規則")
            elif a == "memory_read" and e == "memory_write":
                print(f"       💊 查詢詞搶分，需確認句子主動詞係寫入")

    def _final_report(self):
        total_rounds = len(self.history)
        avg_rate = sum(r["rate"] for r in self.history) / total_rounds if total_rounds > 0 else 0
        min_rate = min(r["rate"] for r in self.history) if self.history else 0
        max_rate = max(r["rate"] for r in self.history) if self.history else 0

        print(f"\n{'='*72}")
        print(f"  📊 循環壓測總結報告")
        print(f"{'='*72}")
        print(f"  總輪次：{total_rounds}  平均命中率：{avg_rate*100:.1f}%")
        print(f"  最低：{min_rate*100:.1f}%  最高：{max_rate*100:.1f}%")
        print(f"  連勝達標：{self.pass_streak}/{TARGET_PASS_ROUNDS} 輪")

        if self.pass_streak >= TARGET_PASS_ROUNDS:
            print(f"\n  🎉 連續 {TARGET_PASS_ROUNDS} 輪 ≥{TARGET_RATE*100:.0f}%！")
            print(f"  ✅ 文字模塊漏洞掃描完成，可正式轉圖像 PoC")
        else:
            print(f"\n  ⚠️  未達連續 {TARGET_PASS_ROUNDS} 輪標準，建議繼續打磨")

        # 失敗輪次清單
        failed = [r for r in self.history if r["rate"] < TARGET_RATE]
        if failed:
            print(f"\n  未達標輪次（共{len(failed)}輪）：")
            for r in failed:
                print(f"    輪{r['round']:02d}: {r['rate']*100:.1f}%  miss {r['misses']}條")

        # 保存報告
        path = os.path.join(
            os.path.dirname(__file__),
            f"fuzzy_loop_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        )
        with open(path, "w", encoding="utf-8") as f:
            json.dump({
                "timestamp": datetime.now().isoformat(),
                "total_rounds": total_rounds,
                "avg_rate": round(avg_rate, 4),
                "min_rate": round(min_rate, 4),
                "max_rate": round(max_rate, 4),
                "pass_streak": self.pass_streak,
                "history": self.history,
            }, f, ensure_ascii=False, indent=2)
        print(f"\n  📄 報告已存：{path}")
        print(f"{'='*72}")


if __name__ == "__main__":
    random.seed(None)  # 真隨機
    FuzzyLoopTester().run()
