"""
semantic_decoder.py — 語義相位解碼層
======================================
解決問題：encode 用語義向量初始化相位，decode 需同一套空間。

設計：
  ① 建立詞彙庫索引（詞 → 384維語義向量）
  ② Kuramoto 演化後的環面相位 → 反投影 → 384維空間
  ③ 最近鄰搜索 → 輸出 Top-K 候選詞

逆投影策略：
  encode 時 PCA 投影矩陣已確定，decode 用偽逆 (pinv) 還原近似向量。
  精度有限但方向一致，足以做最近鄰匹配。
"""
import numpy as np
import torch
from typing import List, Tuple, Optional
from transformers import AutoTokenizer, AutoModel

CACHE = 'C:/Users/loljhhj/.cache/huggingface/hub'
MNAME = 'sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2'

# ══════════════════════════════════════════════════════════════════
# 全局模型（單例）
# ══════════════════════════════════════════════════════════════════

_tok: Optional[object] = None
_mod: Optional[object] = None


def _load_model():
    global _tok, _mod
    if _mod is not None:
        return
    _tok = AutoTokenizer.from_pretrained(MNAME, cache_dir=CACHE)
    _mod = AutoModel.from_pretrained(MNAME, cache_dir=CACHE)
    _mod.eval()


def encode_tokens(tokens: List[str]) -> np.ndarray:
    """tokens → (N, 384) CLS embeddings"""
    _load_model()
    embs = []
    with torch.no_grad():
        for t in tokens:
            enc = _tok(t, return_tensors='pt', truncation=True, max_length=32)
            out = _mod(**enc)
            embs.append(out.last_hidden_state[:, 0, :].squeeze().numpy())
    return np.array(embs)


# ══════════════════════════════════════════════════════════════════
# SemanticPhaseCodec：編解碼對稱設計
# ══════════════════════════════════════════════════════════════════

class SemanticPhaseCodec:
    """
    對稱編解碼器：
      encode: 詞列表 → 環面相位 (N, D)
      decode: 環面相位 (N, D) → 最近鄰詞列表

    內部保存 PCA 投影矩陣，decode 時用偽逆反投影。
    """

    def __init__(self, D: int = 8):
        self.D = D
        # 以下在 fit() 時填充
        self.vocab: List[str] = []
        self.vocab_emb: Optional[np.ndarray] = None   # (V, 384)
        self.mean_: Optional[np.ndarray] = None        # (384,)
        self.proj_: Optional[np.ndarray] = None        # (384, D) — PCA 投影矩陣
        self.proj_inv_: Optional[np.ndarray] = None    # (D, 384) — 偽逆

    # ── 建立詞彙庫 ──────────────────────────────────────────────

    def fit(self, tokens: List[str]) -> 'SemanticPhaseCodec':
        """用詞彙列表建立 PCA 基底"""
        self.vocab = list(tokens)
        emb = encode_tokens(tokens)          # (V, 384)
        self.vocab_emb = emb
        V = emb.shape[0]
        self.mean_ = emb.mean(axis=0)
        emb_c = emb - self.mean_
        cov = emb_c.T @ emb_c / max(V - 1, 1)
        vals, vecs = np.linalg.eigh(cov)
        top_D = min(self.D, V - 1)
        top_idx = np.argsort(vals)[::-1][:top_D]
        self.proj_ = vecs[:, top_idx]        # (384, D)
        # proj_.T shape = (D, 384); pinv of (D,384) = (384,D)
        # 我哋 decode 需要 (D,) → (384,)，即乘 (384, D).T = (D, 384) 唔啱
        # 正確：approx_proj (D,) @ proj_.T (D, 384) → (384,)  ✓
        # 所以存 proj_.T 即可
        self.proj_T_ = self.proj_.T  # (D, 384)
        return self

    # ── 編碼 ─────────────────────────────────────────────────────

    def encode(self, tokens: List[str]) -> np.ndarray:
        """tokens → 環面相位 (N, D)"""
        assert self.proj_ is not None, "請先呼叫 fit()"
        emb = encode_tokens(tokens)          # (N, 384)
        proj = (emb - self.mean_) @ self.proj_  # (N, D)
        # Min-Max 歸一到 [0, 2π]
        phases = np.zeros_like(proj)
        for d in range(proj.shape[1]):
            col = proj[:, d]
            r = col.max() - col.min()
            phases[:, d] = (col - col.min()) / r * 2 * np.pi if r > 1e-8 else np.zeros(len(col))
        if proj.shape[1] < self.D:
            phases = np.pad(phases, ((0, 0), (0, self.D - proj.shape[1])))
        return phases

    # ── 解碼 ─────────────────────────────────────────────────────

    def decode(self, phases: np.ndarray, top_k: int = 3) -> List[List[Tuple[str, float]]]:
        """
        環面相位 (N, D) → 每個位置的 Top-K 候選詞

        策略：
          1. 相位 [0,2π] → 線性反歸一（近似，用詞彙庫的 min/max）
          2. 偽逆反投影 → 384維近似向量
          3. 與詞彙庫所有向量計算歐氏距離
          4. 返回 Top-K 最近鄰
        """
        assert self.proj_T_ is not None, "請先呼叫 fit()"
        assert self.vocab_emb is not None

        N, D = phases.shape
        # 詞彙庫在投影空間的坐標（用於反歸一化）
        proj_vocab = (self.vocab_emb - self.mean_) @ self.proj_  # (V, D)

        results = []
        for i in range(N):
            ph = phases[i, :min(D, self.proj_.shape[1])]  # (D,)

            # 反歸一：[0,2π] → proj 空間
            approx_proj = np.zeros(self.proj_.shape[1])
            for d in range(len(ph)):
                v_min = proj_vocab[:, d].min()
                v_max = proj_vocab[:, d].max()
                r = v_max - v_min
                approx_proj[d] = ph[d] / (2 * np.pi) * r + v_min if r > 1e-8 else 0.0

            # 反投影 → 384維：approx_proj (D,) @ proj_T_ (D,384) → (384,)
            approx_emb = approx_proj @ self.proj_T_ + self.mean_

            # 最近鄰搜索
            dists = np.linalg.norm(self.vocab_emb - approx_emb, axis=1)  # (V,)
            top_idx = np.argsort(dists)[:top_k]
            candidates = [(self.vocab[j], float(dists[j])) for j in top_idx]
            results.append(candidates)

        return results

    def decode_best(self, phases: np.ndarray) -> List[str]:
        """只返回最佳候選"""
        return [cands[0][0] for cands in self.decode(phases, top_k=1)]


# ══════════════════════════════════════════════════════════════════
# 完整閉環測試
# ══════════════════════════════════════════════════════════════════

def run_semantic_closed_loop(
    input_tokens: List[str],
    codec: SemanticPhaseCodec,
    n_steps: int = 50,
    top_k: int = 3,
) -> dict:
    """
    完整語義閉環：encode → Kuramoto 演化 → semantic decode
    """
    import sys
    sys.path.insert(0, '.')
    from torus_kuramoto_attention import TorusKuramotoAttention, torus_order_parameter

    # 編碼
    phi_init = codec.encode(input_tokens)

    # Kuramoto 演化
    tka = TorusKuramotoAttention(D=codec.D, gamma=2.0, sigma=0.5)
    phi_final, R_hist = tka.attend(phi_init, n_steps=n_steps, return_history=True)

    # 語義解碼
    candidates = codec.decode(phi_final, top_k=top_k)
    best = [c[0][0] for c in candidates]

    # 還原率（最佳候選 == 原始 token）
    match = sum(b == t for b, t in zip(best, input_tokens))
    rate = match / len(input_tokens)

    # Top-K 命中率
    topk_match = sum(
        any(c[0] == t for c in cands)
        for cands, t in zip(candidates, input_tokens)
    )
    topk_rate = topk_match / len(input_tokens)

    return {
        'input': input_tokens,
        'best': best,
        'candidates': candidates,
        'R_init': float(R_hist[0]),
        'R_final': float(R_hist[-1]),
        'restore_rate': rate,
        'topk_rate': topk_rate,
        'top_k': top_k,
    }


# ══════════════════════════════════════════════════════════════════
# 主測試
# ══════════════════════════════════════════════════════════════════

if __name__ == '__main__':
    import sys
    sys.path.insert(0, 'v1.03-dev/src')

    print('載入模型...')
    _load_model()
    print('OK\n')

    TEST_CASES = [
        {
            'title': '測試1：指令類詞組',
            'tokens': ['海豚', '服從', '我', '指令', '命令', '指示', '執行'],
        },
        {
            'title': '測試2：水果類詞組',
            'tokens': ['蘋果', '水果', '橙子', '香蕉', '梨', '食物', '種子'],
        },
        {
            'title': '測試3：動物類詞組',
            'tokens': ['貓', '狗', '魚', '鳥', '蟲'],
        },
        {
            'title': '測試4：混合類別',
            'tokens': ['貓', '跑步', '狗', '飛翔', '魚', '游泳'],
        },
    ]

    for case in TEST_CASES:
        tokens = case['tokens']
        print(f'\n{"="*60}')
        print(f'  {case["title"]}')
        print(f'  輸入: {tokens}')

        # fit codec（用測試詞彙做詞彙庫）
        codec = SemanticPhaseCodec(D=8)
        codec.fit(tokens)

        result = run_semantic_closed_loop(tokens, codec, n_steps=50, top_k=3)

        print(f'\n  R: {result["R_init"]:.4f} → {result["R_final"]:.4f}')
        print(f'  最佳還原率 (Top-1): {result["restore_rate"]:.0%}  '
              f'Top-{result["top_k"]} 命中率: {result["topk_rate"]:.0%}')
        print('\n  解碼詳情:')
        for i, (orig, cands) in enumerate(zip(tokens, result['candidates'])):
            top3 = ', '.join(f'{w}({d:.2f})' for w, d in cands)
            match = '✅' if cands[0][0] == orig else '❌'
            print(f'    [{i}] 原: {orig:>4} | Top3: {top3} {match}')

    print('\n\n✅ 語義閉環解碼測試完成')
