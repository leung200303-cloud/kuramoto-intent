import sys; sys.path.insert(0,'src')
from intent_classifier import IntentClassifier, _SEMANTIC_PHASE_CLUSTERS
import re
text = "run 咗嘅 48-item test 結果係幾多 accuracy"
t = text.strip().lower()
ic = IntentClassifier()
r = ic.classify(text)
print(f"intent={r.intent} conf={r.confidence}")
print(f"keyword_scores={r.features['keyword_scores']}")

# 手動跑每個簇
for name, c in _SEMANTIC_PHASE_CLUSTERS.items():
    for p in c['patterns']:
        m = re.findall(p, t, re.IGNORECASE)
        if m:
            print(f"  [{c['intent']}] {name}: {p[:50]} => {m}")
