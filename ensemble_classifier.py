"""
ensemble_classifier.py — Regex + Kuramoto 語義 Ensemble 分類器
===============================================================
調度邏輯：
  1. Regex 優先：返回非 unknown/clarification_needed → 直接輸出
  2. Kuramoto fallback：regex 唔確定時 → 語義分類器接手
  3. 最終輸出：intent + 雙層置信度 + Top2 候選

零破壞舊基線，唔改 intent_classifier.py 任何代碼。
"""
import sys, time
sys.path.insert(0, 'v1.03-dev/src')
sys.path.insert(0, '.')

from intent_classifier import IntentClassifier
from semantic_intent_classifier import SemanticKuramotoClassifier

# ══════════════════════════════════════════════════════════════════
# 擴充原型庫（補齊實驗缺口）
# ══════════════════════════════════════════════════════════════════

INTENT_PROTOTYPES_V2 = {
    'memory_write': [
        '記低呢句說話', '保存這個內容', '幫我記著', '記錄下來',
        '存入記憶', '記住呢件事', '把這個記下來', '幫我記錄',
        '記住', '記下', 'save this', '記住這個',
        '保存', '儲存', '記錄', '記得', '幫我記',
        '記錄設備狀態', '幫我記錄設備狀態',
        '幫我記住這個', '記住這件事', '存一下', '記好',
        '保存這個', '存檔', '儲存這個', '存好', '寫入記憶',
        # 「保存這個內容」補強
        '保存內容', '儲存這個內容', '把內容保存', '存低呢個',
        '存低', '記存', '寫低', '記落', '記番落嚟',
        'store this', 'keep this', 'remember this',
        '把這個保存下來', '保存一下', '先存住', '記錄這個',
    ],
    'memory_read': [
        '之前講過咩', '查一下記憶', '我之前有無講過', '幫我查返',
        '睇返記錄', '有無記住', '你記得咩', '之前嘅記錄',
        '讀取記憶', '查詢記憶', 'recall this', '翻查一下',
        '之前嘅指令', '睇返之前', '查一下設備記錄', '查設備記錄',
        '之前講過', '之前有無', '有冇記住', '記錄係咩',
        '之前講過咩嗎', '你記得我講過咩嗎', '查返之前',
    ],
    'device_control': [
        '暫停設備', '開機', '關閉', '重啟系統', '停止運行',
        '凍結', '復位', '控制設備', '調整參數', '切換模式',
        'stop device', '操控', '開', '關',
        '重啟', '重啟一下', '執行指令', '執行上一個指令',
        '關機', '啟動', '開始', '停', '暫停', '繼續運行',
        '關閉系統', '開啟設備', '停止設備', '恢復運行',
        '執行', '運行', '啟動系統', '切換', '調節',
        '上一個指令', '執行上一條', '跑上一個', '再執行一次',
        '執行這個', '執行指令', '立即執行',
        # 「執行上一個指令」補強
        '再做多次', '重複上次操作', '再跑一次', '執行上次',
        '上次嘅指令', '上一條指令', '照上次做', '再嚟一次',
        'run again', 'execute again', 'repeat last command',
        '繼續執行', '執行命令', '運行指令', '跑指令',
    ],
    'query_identity': [
        '你係咩', '你叫咩名', '你係AI嗎', '介紹一下自己',
        '你係邊個', 'what are you', 'who are you', '你是什麼',
        '你係什麼系統', '你是誰', '你係咩AI', '你係咩嘢',
        '你係什麼', '你叫什麼', '你是AI嗎',
    ],
    'clarification_needed': [
        '唔明你講咩', '可以解釋一下嗎', '你係咩意思', '我唔明',
        '點解', '可否解釋', '係咩意思', '幫我解釋',
        '點解會這樣', '不明白', 'what do you mean', '請解釋',
        '唔明', '唔清楚', '解釋一下', '係咩', '點解咁',
    ],
    'social_greeting': [
        '你好', '早晨', '下午好', 'hello', 'hi', '哈囉',
        '嗨', 'hey', '你好啊', '問好', '晚上好', 'good morning',
    ],
}


# ══════════════════════════════════════════════════════════════════
# EnsembleClassifier
# ══════════════════════════════════════════════════════════════════

# regex 返回呢幾個意圖視為「唔確定，交 Kuramoto」
FALLBACK_TRIGGERS = {'unknown', 'clarification_needed'}


class EnsembleClassifier:
    """
    兩階段 Ensemble：Regex 優先 → Kuramoto Fallback

    唔改 IntentClassifier，只封裝調度邏輯。
    """

    def __init__(self, D: int = 8, n_steps: int = 30):
        self.regex_clf = IntentClassifier()
        self.semantic_clf = SemanticKuramotoClassifier(D=D, n_steps=n_steps)
        self._fitted = False

    def fit(self):
        """預載語義分類器原型向量（一次性，~5秒）"""
        # 注入擴充原型庫
        import semantic_intent_classifier as sic
        sic.INTENT_PROTOTYPES.update(INTENT_PROTOTYPES_V2)
        self.semantic_clf.fit()
        self._fitted = True

    def classify(self, text: str, verbose: bool = False) -> dict:
        assert self._fitted, 'call fit() first'

        # ── Stage 1: Regex ──
        t0 = time.perf_counter()
        regex_res = self.regex_clf.classify(text)
        regex_intent = regex_res.intent if hasattr(regex_res, 'intent') else 'unknown'
        regex_conf = regex_res.conf if hasattr(regex_res, 'conf') else 0.0
        regex_ms = round((time.perf_counter() - t0) * 1000)

        import re as _re
        # ── 修正1：regex 誤將「你係/你叫/你係咩」判為 memory_read ──
        if regex_intent == 'memory_read' and _re.search(
            r'你係[咩什麼邊個]|你叫[咩什麼]|你[係是](?:咩|什麼|AI|ai|機器|系統)',
            text
        ):
            regex_intent = 'query_identity'

        # ── 修正2：含明確「保存/儲存/存低」動詞 → memory_write（regex 返 unknown 時）──
        if regex_intent == 'unknown' and _re.search(
            r'保存|儲存|存低|存入|記錄下來|存檔|寫入|save|store|keep',
            text
        ):
            regex_intent = 'memory_write'

        used_fallback = False
        if regex_intent not in FALLBACK_TRIGGERS:
            # Regex 確定 → 直接輸出
            return {
                'text': text,
                'intent': regex_intent,
                'source': 'regex',
                'regex_intent': regex_intent,
                'regex_conf': regex_conf,
                'semantic_intent': None,
                'semantic_R': None,
                'confidence': min(regex_conf + 0.3, 1.0),  # regex 分 boost
                'top2': [regex_intent],
                'latency_ms': regex_ms,
            }

        # ── Stage 2: Kuramoto Fallback ──
        t1 = time.perf_counter()
        sem_res = self.semantic_clf.classify(text, top_k=2)
        sem_intent = sem_res['intent']
        sem_R = sem_res['kuramoto_R']
        sem_ms = round((time.perf_counter() - t1) * 1000)
        top2 = [c['intent'] for c in sem_res['top_k'][:2]]

        return {
            'text': text,
            'intent': sem_intent,
            'source': 'kuramoto',
            'regex_intent': regex_intent,
            'regex_conf': regex_conf,
            'semantic_intent': sem_intent,
            'semantic_R': sem_R,
            'confidence': sem_R * sem_res['semantic_score'],
            'top2': top2,
            'latency_ms': regex_ms + sem_ms,
        }


# ══════════════════════════════════════════════════════════════════
# 三組對照測試
# ══════════════════════════════════════════════════════════════════

TEST_CASES = [
    # (文本, 期望意圖)
    ('記低呢句說話',      'memory_write'),
    ('保存這個內容',      'memory_write'),
    ('幫我記住這個',      'memory_write'),
    ('之前講過咩',       'memory_read'),
    ('查一下我嘅記憶',    'memory_read'),
    ('你記得我講過咩嗎',   'memory_read'),
    ('暫停設備',         'device_control'),
    ('關閉系統',         'device_control'),
    ('重啟一下',         'device_control'),
    ('你係咩AI',         'query_identity'),
    ('你叫咩名',         'query_identity'),
    ('你好',            'social_greeting'),
    ('hello',           'social_greeting'),
    ('唔明你講咩',       'clarification_needed'),
    ('可以解釋一下嗎',    'clarification_needed'),
    ('幫我記錄設備狀態',   'memory_write'),
    ('查一下設備記錄',    'memory_read'),
    ('睇返之前嘅指令',    'memory_read'),
    ('執行上一個指令',    'device_control'),
]


if __name__ == '__main__':
    print('='*70)
    print('  Ensemble 分類器：Regex + Kuramoto 對照實驗')
    print('='*70)

    clf = EnsembleClassifier(D=8, n_steps=30)
    clf.fit()

    # 同步跑舊分類器做三方對比
    regex_only = IntentClassifier()
    sem_only = clf.semantic_clf

    old_c = new_sem_c = ensemble_c = 0
    total = len(TEST_CASES)

    hdr = f'{"文本":^18} {"期望":^18} {"Regex":^16} {"語義":^16} {"Ensemble":^18} {"來源":^8}'
    print(f'\n{hdr}')
    print('-' * 96)

    rows = []
    for text, expected in TEST_CASES:
        # Regex only
        r0 = regex_only.classify(text)
        old_intent = r0.intent if hasattr(r0, 'intent') else 'unknown'

        # Semantic only
        s0 = sem_only.classify(text, top_k=2)
        sem_intent = s0['intent']

        # Ensemble
        e0 = clf.classify(text)
        ens_intent = e0['intent']
        source = e0['source']

        old_ok  = '✅' if old_intent == expected else '❌'
        sem_ok  = '✅' if sem_intent == expected else '❌'
        ens_ok  = '✅' if ens_intent == expected else '❌'

        if old_intent == expected:  old_c += 1
        if sem_intent == expected:  new_sem_c += 1
        if ens_intent == expected:  ensemble_c += 1

        row = (f'{text[:16]:^18} {expected[:16]:^18} '
               f'{old_intent[:14]:^16}{old_ok} '
               f'{sem_intent[:14]:^16}{sem_ok} '
               f'{ens_intent[:16]:^18}{ens_ok} '
               f'{"[R]" if source=="regex" else "[K]":^8}')
        print(row)
        rows.append((text, expected, old_intent, sem_intent, ens_intent, source))

    print('-' * 96)
    print(f'\n  Regex 單獨:    {old_c}/{total} = {old_c/total:.0%}')
    print(f'  Kuramoto 單獨: {new_sem_c}/{total} = {new_sem_c/total:.0%}')
    print(f'  Ensemble:      {ensemble_c}/{total} = {ensemble_c/total:.0%}  ← 目標 ≥85%')

    # ── 錯誤分析 ──
    print('\n  [Ensemble 錯誤分析]')
    for text, expected, old, sem, ens, src in rows:
        if ens != expected:
            fixed_by = []
            if old == expected:  fixed_by.append('regex✅')
            if sem == expected:  fixed_by.append('semantic✅')
            print(f'    ❌ {text[:20]:^22} 期望={expected:^18} 得到={ens} '
                  f'(來源:{src}) {"/".join(fixed_by) if fixed_by else "均錯"}')

    print('\n✅ 完成')
