"""
verify_coupling.py — 驗證耦合矩陣係咪真係語義相關
核心問題：TorusKuramotoAttention 嘅耦合係由字符頻率決定，定係真語義？
"""
import sys, numpy as np
sys.path.insert(0, 'v1.03-dev/src')
sys.path.insert(0, '.')

from torus_kuramoto_attention import (
    TorusKuramotoAttention, TKA_PTCFCodecBridge,
    encode_chars_to_torus_numpy
)

bridge = TKA_PTCFCodecBridge()
tka = TorusKuramotoAttention()

tests = [
    '海豚服從我指令',   # 原始測試句
    '蘋果橙子香蕉梨子', # 食物，無關語義
    '指令服從海豚我',   # 同字不同順序
    '海豚喜歡蘋果汁',   # 混合
]

for text in tests:
    print(f'\n{"="*50}')
    print(f'句子: {text}')
    chars = list(text)
    N = len(chars)

    # 編碼到環面
    phases = encode_chars_to_torus_numpy(chars)
    print(f'  phases shape: {phases.shape}')  # (N, D)

    # 用 TKA 做 attention
    attn_methods = [m for m in dir(tka) if not m.startswith('_')]
    print(f'  TKA methods: {attn_methods}')

    # 試做 forward
    if hasattr(tka, 'forward'):
        import inspect
        sig = inspect.signature(tka.forward)
        print(f'  forward sig: {sig}')
        try:
            out = tka.forward(phases)
            print(f'  forward output shape: {out.shape if hasattr(out,"shape") else type(out)}')
        except Exception as e:
            print(f'  forward error: {e}')

    # 計 pairwise coupling（角距離）
    from torus_kuramoto_attention import pairwise_torus_distances
    if phases.ndim == 2:
        # 用第一維做測試
        dist = pairwise_torus_distances(phases)
        print(f'  pairwise dist matrix ({N}x{N}):')
        for i, ci in enumerate(chars):
            row = [f'{dist[i,j]:.2f}' for j in range(N)]
            print(f'    {ci}: {" ".join(row)}')
