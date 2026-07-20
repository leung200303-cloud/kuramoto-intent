"""
semantic_coupling_clip.py — 用 CLIP 英文語義做耦合矩陣對照實驗
=================================================================
策略：CLIP 英文語義分辨率高，用英文 label 代表中文詞，
      驗證語義耦合 vs Unicode 碼點的差異。

同時測試簡體中文（CLIP 可能有部分簡體支援）。
"""
import sys, numpy as np, torch
sys.path.insert(0, 'v1.03-dev/src')
sys.path.insert(0, '.')

import clip
from torus_kuramoto_attention import pairwise_torus_distances, encode_chars_to_torus_numpy

print('載入 CLIP ViT-B/32...')
model, _ = clip.load('ViT-B/32', device='cpu')
model.eval()

def clip_encode(texts: list) -> np.ndarray:
    """用 CLIP 文字編碼器提取語義向量 (N, 512)"""
    with torch.no_grad():
        tokens = clip.tokenize(texts)
        feats = model.encode_text(tokens).float().numpy()
    # L2 normalize
    norms = np.linalg.norm(feats, axis=1, keepdims=True)
    return feats / (norms + 1e-8)

def encode_semantic_clip(labels: list, D: int = 16) -> np.ndarray:
    """CLIP 語義向量 → 環面相位 (N, D)"""
    emb = clip_encode(labels)  # (N, 512)
    N = emb.shape[0]
    emb_c = emb - emb.mean(axis=0)
    cov = emb_c.T @ emb_c / max(N-1, 1)
    vals, vecs = np.linalg.eigh(cov)
    top_D = min(D, N-1)
    top_idx = np.argsort(vals)[::-1][:top_D]
    proj = emb_c @ vecs[:, top_idx]
    if proj.shape[1] < D:
        proj = np.pad(proj, ((0,0),(0, D-proj.shape[1])))
    for d in range(D):
        col = proj[:, d]
        r = col.max() - col.min()
        proj[:, d] = (col - col.min()) / r * 2 * np.pi if r > 1e-8 else np.zeros(N)
    return proj

def print_dist(label, names, dist):
    N = len(names)
    print(f'\n[{label}]')
    w = max(len(n) for n in names) + 1
    header = ' ' * (w+1) + ' '.join(f'{n:>{w}}' for n in names)
    print(header)
    for i, ni in enumerate(names):
        row = f'{ni:>{w}}  ' + ' '.join(f'{dist[i,j]:{w}.2f}' for j in range(N))
        print(row)
    mask = np.ones((N,N), bool); np.fill_diagonal(mask, False)
    flat = dist.copy(); flat[~mask] = np.inf
    idx = np.unravel_index(flat.argmin(), (N,N))
    print(f'  → 最強耦合: {names[idx[0]]}↔{names[idx[1]]}  dist={dist[idx]:.3f}')

D = 16

# ══════════════════════════════════════════════════════════════════
# 測試組1：海豚服從我指令 — Unicode偽語義測試
# 用英文label做CLIP輸入
# ══════════════════════════════════════════════════════════════════
print('\n' + '='*60)
print('測試1: 海豚服從我指令')
chars_zh   = list('海豚服從我指令')
labels_en  = ['dolphin','obey','I','command','order','direct','instruction']

phi_u = encode_chars_to_torus_numpy('海豚服從我指令', D=4, method='position')
dist_u = pairwise_torus_distances(phi_u)
print_dist('A Unicode D=4', chars_zh, dist_u)

phi_s = encode_semantic_clip(labels_en, D=D)
dist_s = pairwise_torus_distances(phi_s)
print_dist('B CLIP英文語義 D=16', labels_en, dist_s)

# ══════════════════════════════════════════════════════════════════
# 測試組2：蘋果橙子香蕉梨子 — 水果集群
# ══════════════════════════════════════════════════════════════════
print('\n' + '='*60)
print('測試2: 蘋果橙子香蕉梨子')
chars_zh2  = list('蘋果橙子香蕉梨子')
labels_en2 = ['apple','fruit','orange','citrus','fragrant','banana','pear','seed']

phi_u2 = encode_chars_to_torus_numpy('蘋果橙子香蕉梨子', D=4, method='position')
dist_u2 = pairwise_torus_distances(phi_u2)
print_dist('A Unicode D=4', chars_zh2, dist_u2)

phi_s2 = encode_semantic_clip(labels_en2, D=D)
dist_s2 = pairwise_torus_distances(phi_s2)
print_dist('B CLIP英文語義 D=16', labels_en2, dist_s2)

# ══════════════════════════════════════════════════════════════════
# 測試組3：動物群 vs 動詞群 — 跨類別分離
# ══════════════════════════════════════════════════════════════════
print('\n' + '='*60)
print('測試3: 貓狗魚 vs 跑跳飛 — 混合兩類')
mixed_en = ['cat','dog','fish','run','jump','fly']

phi_m = encode_semantic_clip(mixed_en, D=D)
dist_m = pairwise_torus_distances(phi_m)
print_dist('CLIP英文語義 D=16', mixed_en, dist_m)

# 期望：cat/dog/fish 互相近，run/jump/fly 互相近，跨類別遠

print('\n✅ CLIP 語義耦合對照完成')
