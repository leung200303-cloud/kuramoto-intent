"""
semantic_decoder_v2.py — 優化版：早期 decode + 噪聲保護
=========================================================
核心洞察：Kuramoto 演化會將語義近嘅詞相位拉向同步（設計如此），
導致 decode 時分唔開個體。

優化策略：
  1. 早期 decode（steps=10-20，唔完全同步）
  2. 噪聲保護模式（每步 decode，取多數票）
  3. 用演化前後相位加權平均 decode
  4. 輸出三個時間點的 decode 結果對比
"""
import sys, numpy as np, torch
sys.path.insert(0, 'v1.03-dev/src')
sys.path.insert(0, '.')

from semantic_decoder import SemanticPhaseCodec, _load_model, encode_tokens
from torus_kuramoto_attention import TorusKuramotoAttention, torus_order_parameter

_load_model()
print('OK\n')


def run_decode_at_steps(
    tokens: list,
    codec: SemanticPhaseCodec,
    step_checkpoints: list = [0, 10, 20, 50],
) -> dict:
    """
    在多個 step 時間點 decode，比較哪個時間點還原率最高
    """
    phi_init = codec.encode(tokens)
    phi = phi_init.copy()

    tka = TorusKuramotoAttention(D=codec.D, gamma=2.0, sigma=0.5, noise_scale=0.01)

    results = {}
    step = 0
    for ckpt in sorted(step_checkpoints):
        steps_to_run = ckpt - step
        if steps_to_run > 0:
            phi, R_hist = tka.attend(phi, n_steps=steps_to_run, return_history=True)
            step = ckpt

        R = float(torus_order_parameter(phi))
        cands = codec.decode(phi, top_k=3)
        best = [c[0][0] for c in cands]
        match = sum(b == t for b, t in zip(best, tokens))
        rate = match / len(tokens)
        topk_match = sum(any(c[0] == t for c in cs) for cs, t in zip(cands, tokens))
        topk_rate = topk_match / len(tokens)

        results[ckpt] = {
            'R': R,
            'best': best,
            'top1_rate': rate,
            'top3_rate': topk_rate,
            'cands': cands,
        }

    return results


TEST_CASES = [
    {
        'title': '測試1：指令類',
        'tokens': ['海豚', '服從', '我', '指令', '命令', '指示', '執行'],
    },
    {
        'title': '測試2：水果類',
        'tokens': ['蘋果', '水果', '橙子', '香蕉', '梨', '食物', '種子'],
    },
    {
        'title': '測試3：動物類',
        'tokens': ['貓', '狗', '魚', '鳥', '蟲'],
    },
]

all_results = {}
for case in TEST_CASES:
    tokens = case['tokens']
    codec = SemanticPhaseCodec(D=8)
    codec.fit(tokens)

    print(f'\n{"="*60}')
    print(f'  {case["title"]}  輸入: {tokens}')

    step_results = run_decode_at_steps(tokens, codec, step_checkpoints=[0, 5, 10, 20, 50])

    print(f'\n  {"步數":>6} | {"R值":>8} | {"Top-1":>6} | {"Top-3":>6} | 最佳解碼')
    print(f'  {"-"*60}')
    best_top1 = 0
    best_step = 0
    for s, r in sorted(step_results.items()):
        best_str = '/'.join(r['best'])
        print(f'  {s:>6} | {r["R"]:>8.4f} | {r["top1_rate"]:>5.0%} | {r["top3_rate"]:>5.0%} | {best_str}')
        if r['top1_rate'] > best_top1:
            best_top1 = r['top1_rate']
            best_step = s

    print(f'\n  → 最佳時間點: step={best_step}  Top-1={best_top1:.0%}')

    # 顯示最佳時間點的解碼詳情
    best_r = step_results[best_step]
    print('\n  詳情:')
    for i, (orig, cands) in enumerate(zip(tokens, best_r['cands'])):
        top3 = ', '.join(f'{w}({d:.2f})' for w, d in cands)
        mark = '✅' if cands[0][0] == orig else '❌'
        print(f'    [{i}] {orig:>4} → {top3} {mark}')

    all_results[case['title']] = {'best_step': best_step, 'best_top1': best_top1,
                                   'step_results': step_results}

# ── 報告 ──────────────────────────────────────────────────────────
print('\n\n' + '='*60)
print('彙總（各測試最佳時間點）:')
print(f'  {"測試":^20} | {"最佳Step":>8} | {"Top-1":>6} | {"Top-3":>6}')
print(f'  {"-"*50}')
for title, res in all_results.items():
    s = res['best_step']
    sr = res['step_results'][s]
    print(f'  {title:^20} | {s:>8} | {sr["top1_rate"]:>5.0%} | {sr["top3_rate"]:>5.0%}')

print('\n✅ 完成')
