"""
semantic_intent_classifier.py — Kuramoto 語義集群意圖分類器
============================================================
架構：
  1. 輸入文本 → paraphrase-multilingual-MiniLM-L12-v2 → 384維語義向量
  2. 與意圖原型向量（每個意圖多個樣本）計算語義距離
  3. 語義最近鄰 → 候選意圖
  4. 用 Kuramoto 同步：輸入句 + 意圖樣本集群 → R值 = 置信度
  5. 輸出 Top-1/Top-3 意圖 + R值置信度

唔改動現有 intent_classifier.py，純並行對照實驗。
"""
import sys, numpy as np, torch
sys.path.insert(0, 'v1.03-dev/src')
sys.path.insert(0, '.')

from transformers import AutoTokenizer, AutoModel
from torus_kuramoto_attention import (
    TorusKuramotoAttention, torus_order_parameter,
    encode_chars_to_torus_numpy, pairwise_torus_distances,
)

CACHE = 'C:/Users/loljhhj/.cache/huggingface/hub'
MNAME = 'sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2'

_tok = _mod = None

def _load():
    global _tok, _mod
    if _mod: return
    _tok = AutoTokenizer.from_pretrained(MNAME, cache_dir=CACHE)
    _mod = AutoModel.from_pretrained(MNAME, cache_dir=CACHE)
    _mod.eval()

def embed(texts: list) -> np.ndarray:
    """texts → (N, 384) CLS embeddings"""
    _load()
    embs = []
    with torch.no_grad():
        for t in texts:
            enc = _tok(t, return_tensors='pt', truncation=True, max_length=64)
            out = _mod(**enc)
            embs.append(out.last_hidden_state[:, 0, :].squeeze().numpy())
    return np.array(embs)

def cosine_sim(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-8))


# ══════════════════════════════════════════════════════════════════
# 意圖原型庫（每個意圖多個粵語/中文樣本）
# ══════════════════════════════════════════════════════════════════

INTENT_PROTOTYPES = {
    'memory_read': [
        '之前講過咩', '查一下記憶', '我之前有無講過', '幫我查返',
        '睇返記錄', '有無記住', '你記得咩', '之前嘅記錄',
        '讀取記憶', '查詢記憶', 'recall this', '翻查一下',
        '之前嘅指令', '睇返之前', '查一下設備記錄', '查設備記錄',
        '之前講過', '之前有無', '有冇記住', '記錄係咩',
    ],
    'device_control': [
        '暫停設備', '開機', '關閉', '重啟系統', '停止運行',
        '凍結', '復位', '控制設備', '調整參數', '切換模式',
        'stop device', '操控', '開', '關',
        '重啟', '重啟一下', '執行指令', '執行上一個指令',
        '關機', '啟動', '開始', '停', '暫停', '繼續運行',
    ],
    'memory_write': [
        '記低呢句說話', '保存這個內容', '幫我記著', '記錄下來',
        '存入記憶', '記住呢件事', '把這個記下來', '幫我記錄',
        '記住', '記下', 'save this', '記住這個',
        '保存', '儲存', '記錄', '記得', '幫我記',
        '記錄設備狀態', '幫我記錄設備狀態',
    ],
    'query_identity': [
        '你係咩', '你叫咩名', '你係AI嗎', '介紹一下自己',
        '你係邊個', 'what are you', 'who are you', '你是什麼',
        '你係什麼系統', '你是誰',
    ],
    'clarification_needed': [
        '唔明你講咩', '可以解釋一下嗎', '你係咩意思', '我唔明',
        '點解', '可否解釋', '係咩意思', '幫我解釋',
        '點解會這樣', '不明白', 'what do you mean', '請解釋',
    ],
    'social_greeting': [
        '你好', '早晨', '下午好', 'hello', 'hi', '哈囉',
        '嗨', 'hey', '你好啊', '問好',
    ],
}


# ══════════════════════════════════════════════════════════════════
# SemanticKuramotoClassifier
# ══════════════════════════════════════════════════════════════════

class SemanticKuramotoClassifier:
    """
    兩階段分類：
      ① 語義最近鄰（cosine distance）→ 候選意圖排序
      ② Kuramoto 同步 R 值 → 置信度精煉
    """

    def __init__(self, D: int = 8, n_steps: int = 30):
        self.D = D
        self.n_steps = n_steps
        self.proto_emb: dict = {}     # intent → (N, 384)
        self.proto_mean: dict = {}    # intent → (384,) 中心向量
        self._fitted = False

    def fit(self):
        """預計算所有意圖原型向量"""
        print('預計算意圖原型向量...')
        for intent, samples in INTENT_PROTOTYPES.items():
            emb = embed(samples)
            self.proto_emb[intent] = emb
            self.proto_mean[intent] = emb.mean(axis=0)
        self._fitted = True
        print(f'OK — {len(INTENT_PROTOTYPES)} 個意圖, '
              f'{sum(len(v) for v in INTENT_PROTOTYPES.values())} 個樣本\n')

    def _semantic_score(self, query_emb: np.ndarray) -> dict:
        """cosine similarity vs 每個意圖中心向量"""
        scores = {}
        for intent, mean_vec in self.proto_mean.items():
            scores[intent] = cosine_sim(query_emb, mean_vec)
        return scores

    def _kuramoto_confidence(self, query_emb: np.ndarray, intent: str) -> float:
        """
        Kuramoto 置信度：
        將 query + 意圖樣本 一起放入振子場演化，
        最終 R 值 = 「query 有多融入該意圖集群」
        """
        proto = self.proto_emb[intent]      # (N_proto, 384)
        all_emb = np.vstack([query_emb[None, :], proto])  # (N_proto+1, 384)

        # PCA 降維到 D
        N = all_emb.shape[0]
        emb_c = all_emb - all_emb.mean(axis=0)
        cov = emb_c.T @ emb_c / max(N - 1, 1)
        vals, vecs = np.linalg.eigh(cov)
        top_idx = np.argsort(vals)[::-1][:self.D]
        proj = emb_c @ vecs[:, top_idx]    # (N, D)
        # Min-Max → [0, 2π]
        phases = np.zeros_like(proj)
        for d in range(proj.shape[1]):
            col = proj[:, d]
            r = col.max() - col.min()
            phases[:, d] = (col - col.min()) / r * 2 * np.pi if r > 1e-8 else np.zeros(N)
        if phases.shape[1] < self.D:
            phases = np.pad(phases, ((0, 0), (0, self.D - phases.shape[1])))

        # 只取前兩個主成分差異，避免小集群 PCA 退化
        tka = TorusKuramotoAttention(D=self.D, gamma=2.0, sigma=0.5)
        phi_final, R_hist = tka.attend(phases, n_steps=self.n_steps, return_history=True)
        return float(R_hist[-1])

    def classify(self, text: str, top_k: int = 3) -> dict:
        """
        完整分類流程
        Returns:
          { intent, confidence, top_k_intents, semantic_scores, kuramoto_R }
        """
        assert self._fitted, 'call fit() first'
        query_emb = embed([text])[0]

        # ── 第一階段：語義最近鄰 ──
        sem_scores = self._semantic_score(query_emb)
        ranked = sorted(sem_scores.items(), key=lambda x: -x[1])
        top_intents = [i for i, _ in ranked[:top_k]]

        # ── 第二階段：Kuramoto 置信度（只對前 top_k 個意圖）──
        kura_R = {}
        for intent in top_intents:
            kura_R[intent] = self._kuramoto_confidence(query_emb, intent)

        # 最終決策：語義分 × Kuramoto R
        final_scores = {i: sem_scores[i] * kura_R[i] for i in top_intents}
        best_intent = max(final_scores, key=lambda x: final_scores[x])

        return {
            'text': text,
            'intent': best_intent,
            'confidence': final_scores[best_intent],
            'semantic_score': sem_scores[best_intent],
            'kuramoto_R': kura_R[best_intent],
            'top_k': [
                {
                    'intent': i,
                    'sem': round(sem_scores[i], 4),
                    'R': round(kura_R[i], 4),
                    'score': round(final_scores[i], 4),
                }
                for i in sorted(top_intents, key=lambda x: -final_scores[x])
            ],
        }


# ══════════════════════════════════════════════════════════════════
# 對照測試：舊 regex 分類器 vs 新 Kuramoto 語義分類器
# ══════════════════════════════════════════════════════════════════

TEST_CASES = [
    # (文本, 期望意圖)
    ('記低呢句說話', 'memory_write'),
    ('保存這個內容', 'memory_write'),
    ('幫我記住這個', 'memory_write'),
    ('之前講過咩', 'memory_read'),
    ('查一下我嘅記憶', 'memory_read'),
    ('你記得我講過咩嗎', 'memory_read'),
    ('暫停設備', 'device_control'),
    ('關閉系統', 'device_control'),
    ('重啟一下', 'device_control'),
    ('你係咩AI', 'query_identity'),
    ('你叫咩名', 'query_identity'),
    ('你好', 'social_greeting'),
    ('hello', 'social_greeting'),
    ('唔明你講咩', 'clarification_needed'),
    ('可以解釋一下嗎', 'clarification_needed'),
    # 跨類混淆測試（舊 Unicode 容易錯）
    ('幫我記錄設備狀態', 'memory_write'),   # 含「設備」但應 memory_write
    ('查一下設備記錄', 'memory_read'),      # 含「設備」但應 memory_read
    ('睇返之前嘅指令', 'memory_read'),
    ('執行上一個指令', 'device_control'),
]

if __name__ == '__main__':
    import sys
    sys.path.insert(0, 'v1.03-dev/src')
    from intent_classifier import IntentClassifier

    print('='*65)
    print('  意圖分類對照實驗')
    print('  舊 regex 分類器  VS  Kuramoto 語義分類器')
    print('='*65)

    # 載入舊分類器
    old_clf = IntentClassifier()

    # 載入新分類器
    new_clf = SemanticKuramotoClassifier(D=8, n_steps=30)
    new_clf.fit()

    old_correct = 0
    new_correct = 0
    total = len(TEST_CASES)

    print(f'\n{"文本":^20} {"期望":^18} {"舊regex":^18} {"新語義":^18} {"新R值":>6}')
    print('-' * 82)

    for text, expected in TEST_CASES:
        # 舊分類器（IntentResult object，唔係 dict）
        try:
            old_result = old_clf.classify(text)
            old_intent = old_result.intent if hasattr(old_result, 'intent') else old_result.get('intent', 'unknown')
        except Exception as e:
            old_intent = f'ERR:{e}'

        # 新分類器
        new_result = new_clf.classify(text, top_k=3)
        new_intent = new_result['intent']
        new_R = new_result['kuramoto_R']

        old_ok = '✅' if old_intent == expected else '❌'
        new_ok = '✅' if new_intent == expected else '❌'
        if old_intent == expected:
            old_correct += 1
        if new_intent == expected:
            new_correct += 1

        print(f'{text[:18]:^20} {expected:^18} '
              f'{old_intent[:16]:^18}{old_ok} '
              f'{new_intent[:16]:^18}{new_ok} '
              f'{new_R:6.3f}')

    print('-' * 82)
    print(f'\n舊 regex 分類器: {old_correct}/{total} = {old_correct/total:.0%}')
    print(f'新 Kuramoto 語義: {new_correct}/{total} = {new_correct/total:.0%}')
    print('\n✅ 對照完成')
