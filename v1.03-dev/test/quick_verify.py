import sys; sys.path.insert(0,'src')
from intent_classifier import IntentClassifier
ic = IntentClassifier()
cases = [
    ('開啟audit日誌，查返今日所有測試嘅執行記錄', 'memory_read'),
    ('Kuramoto振子場嘅同步閾值係咩，而家設定係幾多', 'memory_read'),
    ('啟動相位耦合模式之後，振子嘅收斂速度大概係幾快', 'memory_read'),
    ('呢個系統係點解比Transformer好嘅', 'clarification_needed'),
    ('修改GOLDEN-CONFIG-001，加入野生測試結果作為補充', 'memory_write'),
    ('暫停而家所有非必要嘅後台演算進程，只保留P1識別場同P2推理場嘅核心振子運算，其他輔助模塊暫時凍結', 'device_control'),
    ('記住我叫阿明', 'memory_write'),
    ('我叫咩名', 'memory_read'),
    ('幫我開冷氣', 'device_control'),
    ('同之前一樣啦', 'clarification_needed'),
]
hits = 0
for text, exp in cases:
    r = ic.classify(text)
    hit = r.intent == exp
    if hit: hits += 1
    mark = 'OK' if hit else 'XX'
    print(f'[{mark}] {r.intent:<25} exp={exp:<22} conf={r.confidence:.3f}  {text[:40]}')
print(f'\n  {hits}/{len(cases)} 通過')
