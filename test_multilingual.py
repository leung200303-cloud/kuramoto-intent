"""下載 paraphrase-multilingual-MiniLM-L12-v2 並測試繁體中文"""
from transformers import AutoTokenizer, AutoModel
import torch, numpy as np

CACHE = 'C:/Users/loljhhj/.cache/huggingface/hub'
MODEL = 'sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2'

print('下載/載入模型（首次約 140MB）...')
tok = AutoTokenizer.from_pretrained(MODEL, cache_dir=CACHE)
mod = AutoModel.from_pretrained(MODEL, cache_dir=CACHE)
mod.eval()
print('OK')

# 測試繁體中文 token
words = ['海豚', '服從', '指令', '蘋果', '香蕉', '貓', '狗', '跑步', '飛翔', '水果', '動物']
enc = tok(words, return_tensors='pt', padding=True, truncation=True)
unk_total = 0
for i, w in enumerate(words):
    t = tok.convert_ids_to_tokens(enc.input_ids[i].tolist())
    t_clean = [x for x in t if x not in ('[PAD]', '[CLS]', '[SEP]')]
    unk = sum(1 for x in t_clean if x == '[UNK]')
    unk_total += unk
    print(f'  {w}: {t_clean}  UNK={unk}')

print(f'\n總 UNK: {unk_total} / {len(words)} 詞')

# 語義相似度矩陣
with torch.no_grad():
    out = mod(**enc)
    emb = out.last_hidden_state[:, 0, :].numpy()  # CLS token

norms = np.linalg.norm(emb, axis=1, keepdims=True)
emb_n = emb / (norms + 1e-8)
sim = emb_n @ emb_n.T

print('\n語義相似度矩陣:')
header = '      ' + ' '.join(f'{w:>5}' for w in words)
print(header)
for i, w in enumerate(words):
    row = f'{w:>4}  ' + ' '.join(f'{sim[i,j]:5.2f}' for j in range(len(words)))
    print(row)
