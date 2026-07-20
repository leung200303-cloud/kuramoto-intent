"""
semantic_coupling_test.py — 語義向量 vs Unicode碼點 耦合矩陣對照實驗
直接用 transformers + torch，唔過 sentence_transformers wrapper
"""
import sys, numpy as np, time
sys.path.insert(0, 'v1.03-dev/src')
sys.path.insert(0, '.')

from torus_kuramoto_attention import pairwise_torus_distances, encode_chars_to_torus_numpy

CACHE = 'C:/Users/loljhhj/.cache/huggingface/hub'
MODEL_ID = 'sentence-transformers/all-MiniLM-L6-v2'

# ══════════════════════════════════════════════════════════════════
# 語義向量初始化
# ══════════════════════════════════════════════════════════════════

_tokenizer = None
_model = None

def _load_model():
    global _tokenizer, _model
    if _model is not None:
        return
    from transformers import AutoTokenizer, AutoModel
    import torch
    print('  載入 MiniLM...', end='', flush=True)
    _tokenizer = AutoTokenizer.from_pretrained(MODEL_ID, cache_dir=CACHE)
    _model = AutoModel.from_pretrained(MODEL_ID, cache_dir=CACHE)
    _model.eval()
    print(' OK')

def get_embeddings(tokens: list) -> np.ndarray:
    """每個 token 分別編碼，返回 (N, 384)"""
    import torch
    _load_model()
    embeddings = []
    with torch.no_grad():
        for tok in tokens:
            enc = _tokenizer(tok, return_tensors='pt', truncation=True, max_length=8)
            out = _model(**enc)
            # mean pooling
            emb = out.last_hidden_state.mean(dim=1).squeeze().numpy()
            embeddings.append(emb)
    return np.array(embeddings)  # (N, 384)

def encode_semantic(tokens: list, D: int = 4) -> np.ndarray:
    """語義向量 → 環面相位 (N, D)"""
    emb = get_embeddings(tokens)  # (N, 384)
    N = emb.shape[0]
    # PCA 降維
    emb_c = emb - emb.mean(axis=0)
    cov = emb_c.T @ emb_c / max(N-1, 1)
    vals, vecs = np.linalg.eigh(cov)
    top_idx = np.argsort(vals)[::-1][:D]
    proj = emb_c @ vecs[:, top_idx]  # (N, D)
    # 歸一化到 [0, 2π]
    for d in range(D):
        col = proj[:, d]
        r = col.max() - col.min()
        proj[:, d] = (col - col.min()) / r * 2 * np.pi if r > 1e-8 else np.zeros(N)
    return proj

# ══════════════════════════════════════════════════════════════════
# 對照實驗
# ══════════════════════════════════════════════════════════════════

def print_dist_matrix(label, chars, dist):
    N = len(chars)
    print(f'\n[{label}]')
    header = '     ' + ' '.join(f'{c:>5}' for c in chars)
    print(header)
    for i, ci in enumerate(chars):
        row = f'{ci:>3}  ' + ' '.join(f'{dist[i,j]:5.2f}' for j in range(N))
        print(row)
    # 最強耦合
    mask = np.ones((N,N), bool); np.fill_diagonal(mask, False)
    flat = dist.copy(); flat[~mask] = np.inf
    idx = np.unravel_index(flat.argmin(), (N,N))
    print(f'    → 最強耦合: {chars[idx[0]]}↔{chars[idx[1]]}  dist={dist[idx]:.3f}')

def run(text: str, D: int = 4):
    chars = list(text)
    print(f'\n{"="*60}')
    print(f'句子: {text}  ({len(chars)} 字)')

    # A) Unicode
    phi_u = encode_chars_to_torus_numpy(text, D=D, method='position')
    dist_u = pairwise_torus_distances(phi_u)
    print_dist_matrix('A Unicode碼點', chars, dist_u)

    # B) 語義
    phi_s = encode_semantic(chars, D=D)
    dist_s = pairwise_torus_distances(phi_s)
    print_dist_matrix('B MiniLM語義', chars, dist_s)

# ══════════════════════════════════════════════════════════════════
tests = [
    '海豚服從我指令',    # Unicode 假語義（豚↔服 強耦合）
    '蘋果橙子香蕉梨子',  # 全水果，應語義強耦合
    '貓狗魚鳥蟲',        # 動物群
    '跑走跳飛游',        # 動詞群
]

for t in tests:
    run(t)

print('\n\n✅ 對照完成')
