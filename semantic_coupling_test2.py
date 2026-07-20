"""
semantic_coupling_test2.py — 修正版：用完整詞組提取語義，D=16
問題：單字送 MiniLM → 向量差異太小 → PCA 塌縮
修正：整句一次編碼，token 嘅語義係其上下文向量（contextual embedding）
"""
import sys, numpy as np
sys.path.insert(0, 'v1.03-dev/src')
sys.path.insert(0, '.')

from torus_kuramoto_attention import pairwise_torus_distances, encode_chars_to_torus_numpy

CACHE = 'C:/Users/loljhhj/.cache/huggingface/hub'
MODEL_ID = 'sentence-transformers/all-MiniLM-L6-v2'

_tok = _mod = None

def _load():
    global _tok, _mod
    if _mod: return
    from transformers import AutoTokenizer, AutoModel
    print('載入 MiniLM...', end='', flush=True)
    _tok = AutoTokenizer.from_pretrained(MODEL_ID, cache_dir=CACHE)
    _mod = AutoModel.from_pretrained(MODEL_ID, cache_dir=CACHE)
    _mod.eval()
    print(' OK')

def contextual_embeddings(text: str) -> np.ndarray:
    """
    整句一次編碼，取每個 token 的 last_hidden_state。
    返回 (n_chars, 384)——每個字的上下文語義向量。
    """
    import torch
    _load()
    chars = list(text)
    with torch.no_grad():
        enc = _tok(text, return_tensors='pt')
        out = _mod(**enc)
        hidden = out.last_hidden_state.squeeze(0).numpy()  # (seq_len, 384)
        token_ids = enc['input_ids'].squeeze(0).tolist()

    # 將 subword token 對應回原始字符
    # MiniLM tokenizer 通常對中文每個字是一個 token
    tokens = _tok.convert_ids_to_tokens(token_ids)
    # 去掉 [CLS] 同 [SEP]
    char_hidden = []
    char_tokens = []
    for i, t in enumerate(tokens):
        if t in ('[CLS]', '[SEP]', '<s>', '</s>'):
            continue
        char_hidden.append(hidden[i])
        char_tokens.append(t)

    emb = np.array(char_hidden)  # (n, 384)
    print(f'  tokens: {char_tokens}  shape: {emb.shape}')
    return emb

def encode_semantic_contextual(text: str, D: int = 16) -> np.ndarray:
    emb = contextual_embeddings(text)  # (N, 384)
    N = emb.shape[0]
    # PCA 降維到 D
    emb_c = emb - emb.mean(axis=0)
    cov = emb_c.T @ emb_c / max(N-1, 1)
    vals, vecs = np.linalg.eigh(cov)
    top_D = min(D, N-1, emb.shape[1])
    top_idx = np.argsort(vals)[::-1][:top_D]
    proj = emb_c @ vecs[:, top_idx]  # (N, top_D)

    # 補零到 D 維
    if proj.shape[1] < D:
        proj = np.pad(proj, ((0,0),(0, D-proj.shape[1])))

    # 印出各 PC 方差解釋比
    total_var = vals.sum()
    pc_var = vals[top_idx] / total_var if total_var > 1e-10 else vals[top_idx]
    print(f'  PC variance: {[f"{v:.3f}" for v in pc_var[:4]]}')

    # 歸一化到 [0, 2π]
    for d in range(D):
        col = proj[:, d]
        r = col.max() - col.min()
        proj[:, d] = (col - col.min()) / r * 2 * np.pi if r > 1e-8 else np.zeros(N)
    return proj

def print_dist(label, chars, dist):
    N = len(chars)
    print(f'\n[{label}]')
    header = '     ' + ' '.join(f'{c:>5}' for c in chars)
    print(header)
    for i, ci in enumerate(chars):
        row = f'{ci:>3}  ' + ' '.join(f'{dist[i,j]:5.2f}' for j in range(N))
        print(row)
    mask = np.ones((N,N), bool); np.fill_diagonal(mask, False)
    flat = dist.copy(); flat[~mask] = np.inf
    idx = np.unravel_index(flat.argmin(), (N,N))
    print(f'  → 最強耦合: {chars[idx[0]]}↔{chars[idx[1]]}  dist={dist[idx]:.3f}')

D = 16

tests = [
    '海豚服從我指令',
    '蘋果橙子香蕉梨子',
    '貓狗魚鳥蟲',
    '跑走跳飛游',
]

for text in tests:
    chars = list(text)
    print(f'\n{"="*60}')
    print(f'句子: {text}')
    # A: Unicode
    phi_u = encode_chars_to_torus_numpy(text, D=4, method='position')
    dist_u = pairwise_torus_distances(phi_u)
    print_dist('A Unicode D=4', chars, dist_u)
    # B: 上下文語義 D=16
    phi_s = encode_semantic_contextual(text, D=D)
    dist_s = pairwise_torus_distances(phi_s)
    print_dist(f'B MiniLM上下文 D={D}', chars, dist_s)

print('\n✅ 完成')
