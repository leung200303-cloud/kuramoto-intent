"""
semantic_coupling_final.py — 最終語義耦合對照實驗
===================================================
A) Unicode 碼點（舊）
B) paraphrase-multilingual-MiniLM-L12-v2（新，零 UNK）

耦合距離直接用原始 384 維歐氏距離計算，唔提前 PCA。
環面相位用 Min-Max 歸一化映射。
"""
import sys, numpy as np, torch
sys.path.insert(0, 'v1.03-dev/src')
sys.path.insert(0, '.')

from torus_kuramoto_attention import pairwise_torus_distances, encode_chars_to_torus_numpy
from transformers import AutoTokenizer, AutoModel

CACHE = 'C:/Users/loljhhj/.cache/huggingface/hub'
MODEL = 'sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2'

print('載入 paraphrase-multilingual-MiniLM-L12-v2...')
_tok = AutoTokenizer.from_pretrained(MODEL, cache_dir=CACHE)
_mod = AutoModel.from_pretrained(MODEL, cache_dir=CACHE)
_mod.eval()
print('OK\n')


def get_embeddings(tokens: list) -> np.ndarray:
    """逐個詞組編碼，返回 (N, 384) CLS embeddings"""
    embs = []
    with torch.no_grad():
        for t in tokens:
            enc = _tok(t, return_tensors='pt', truncation=True, max_length=32)
            out = _mod(**enc)
            emb = out.last_hidden_state[:, 0, :].squeeze().numpy()
            embs.append(emb)
    return np.array(embs)  # (N, 384)


def encode_multi_emb(tokens: list, D: int = 8) -> np.ndarray:
    """
    語義向量 → 環面相位 (N, D)
    策略：取前 D 個 PCA 主成分，Min-Max 歸一到 [0, 2π]
    耦合距離由原始 384 維向量歐氏距離計算（唔係環面距離）
    """
    emb = get_embeddings(tokens)  # (N, 384)
    N = emb.shape[0]
    emb_c = emb - emb.mean(axis=0)
    cov = emb_c.T @ emb_c / max(N - 1, 1)
    vals, vecs = np.linalg.eigh(cov)
    top_D = min(D, N - 1, emb.shape[1])
    top_idx = np.argsort(vals)[::-1][:top_D]
    proj = emb_c @ vecs[:, top_idx]          # (N, top_D)
    if proj.shape[1] < D:
        proj = np.pad(proj, ((0, 0), (0, D - proj.shape[1])))
    # Min-Max per dim → [0, 2π]
    for d in range(D):
        col = proj[:, d]
        r = col.max() - col.min()
        proj[:, d] = (col - col.min()) / r * 2 * np.pi if r > 1e-8 else np.zeros(N)
    return proj


def raw_semantic_dist(tokens: list) -> np.ndarray:
    """直接用 384 維向量歐氏距離（唔降維，最忠實的語義距離）"""
    emb = get_embeddings(tokens)
    N = emb.shape[0]
    dist = np.zeros((N, N))
    for i in range(N):
        for j in range(N):
            dist[i, j] = np.linalg.norm(emb[i] - emb[j])
    return dist


def print_dist(label, names, dist):
    N = len(names)
    w = max(len(n) for n in names) + 1
    print(f'\n[{label}]')
    header = ' ' * (w + 2) + ' '.join(f'{n:>{w}}' for n in names)
    print(header)
    for i, ni in enumerate(names):
        row = f'{ni:>{w}}  ' + ' '.join(f'{dist[i, j]:{w}.2f}' for j in range(N))
        print(row)
    mask = np.ones((N, N), bool)
    np.fill_diagonal(mask, False)
    flat = dist.copy()
    flat[~mask] = np.inf
    idx = np.unravel_index(flat.argmin(), (N, N))
    print(f'  → 最強耦合: {names[idx[0]]}↔{names[idx[1]]}  dist={dist[idx]:.3f}')


# ═══════════════════════════════════════════════════════════════════
# 測試組
# ═══════════════════════════════════════════════════════════════════

TEST_CASES = [
    {
        'title': '測試1：海豚服從我指令（Unicode 假語義）',
        'chars': list('海豚服從我指令'),
        'tokens': ['海豚', '服從', '我', '指令', '命令', '指示', '執行'],
    },
    {
        'title': '測試2：蘋果橙子香蕉梨子（全水果）',
        'chars': list('蘋果橙子香蕉梨子'),
        'tokens': ['蘋果', '水果', '橙子', '種子', '香蕉', '水蜜桃', '梨', '食物'],
    },
    {
        'title': '測試3：貓狗魚鳥蟲（動物群）',
        'chars': list('貓狗魚鳥蟲'),
        'tokens': ['貓', '狗', '魚', '鳥', '蟲'],
    },
    {
        'title': '測試4：動物 vs 動詞混合',
        'chars': list('貓跑狗飛'),
        'tokens': ['貓', '跑步', '狗', '飛翔'],
    },
]

for case in TEST_CASES:
    print('\n' + '=' * 65)
    print(case['title'])

    chars = case['chars']
    tokens = case['tokens']
    label_str = '/'.join(tokens)

    # A: Unicode
    text = ''.join(chars)
    phi_u = encode_chars_to_torus_numpy(text, D=4, method='position')
    dist_u = pairwise_torus_distances(phi_u)
    print_dist('A Unicode碼點 (D=4)', chars, dist_u)

    # B: 原始語義距離（384 維歐氏，最忠實）
    dist_s = raw_semantic_dist(tokens)
    print_dist('B 多語義模型 384維歐氏距離', tokens, dist_s)

print('\n\n✅ 對照完成')
print('判斷標準：')
print('  ✅ 語義 > Unicode：無關詞耦合下降，同類詞耦合上升')
print('  ❌ 語義 ≈ Unicode：仍係碼點 artifact')
