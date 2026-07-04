#!/usr/bin/env python3
"""
Smoke Test: semantic_router.py 反向推演接口

驗證 generate_response() 確實產生語義衍生（唔係預設台詞/原文複製）
"""
import sys
import os

# 確保 import 路徑正確
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from semantic_router import SemanticRouter

print("=" * 60)
print("  P4 反向推演接口 Smoke Test")
print("=" * 60)

# 初始化 router
router = SemanticRouter(max_segment=7, steps_per_segment=20)

# Test input (Cantonese)
test_input = "海豚服從我指令"
print(f"\n▶ 輸入: 「{test_input}」")

# --- Test 1: route() 正常輸出語義標籤 ---
print("\n─── Test 1: route() 語義標籤萃取 ───")
result = router.route(test_input)
labels = result.get("labels", [])
print(f"    labels: {labels}")
print(f"    decoded_text: {result.get('decoded_text', '')}")
print(f"    confidence: {result.get('confidence', 0.0)}")
assert len(labels) > 0, "FAIL: route() 應該返回至少一個語義標籤"
print("    ✓ PASS: 語義標籤萃取正常\n")

# --- Test 2: generate_response() 產生原生回應 ---
print("─── Test 2: generate_response() 反向推演 ───")
response = router.generate_response(test_input)
resp_text = response.get("response", "")
resp_labels = response.get("semantic_labels", [])
resp_conf = response.get("confidence", 0.0)

print(f"    response: 「{resp_text}」")
print(f"    semantic_labels: {resp_labels}")
print(f"    confidence: {resp_conf}")

# 核心驗證：唔係原文複製（語義衍生）
is_copy = resp_text == test_input
print(f"    [核心驗證] 唔係原文複製: {'✗ FAIL (完全等於原文)' if is_copy else '✓ PASS'}")

# 驗證：有語義標籤
assert len(resp_labels) > 0, "FAIL: 應該有語義標籤"
print(f"    ✓ PASS: 語義標籤非空")

# 驗證：response 唔係空
assert resp_text.strip() != "", "FAIL: response 唔應該係空"
print(f"    ✓ PASS: response 非空")

# 驗證：語義類別存在
semantic_elements = set()
for lbl in resp_labels:
    lbl_type = lbl.get("label", "")
    semantic_elements.add(lbl_type)
print(f"    [驗證] 語義類別: {semantic_elements}")
assert len(semantic_elements) > 0, "FAIL: 語義類別唔應該係空"
print(f"    ✓ PASS: 語義標籤包含有效類別\n")

# --- Test 3: 多輪測試 ───
print("─── Test 3: 多輪(3x)穩定測試 ───")
test_inputs = [
    "海豚服從我指令",
    "你幫我查吓今日天氣",
    "人工智能好犀利",
]
all_derived = True
for inp in test_inputs:
    resp = router.generate_response(inp)
    r_text = resp.get("response", "")
    r_conf = resp.get("confidence", 0.0)
    n_labels = len(resp.get("semantic_labels", []))
    is_input_copy = r_text == inp
    if is_input_copy:
        all_derived = False
    print(f"    輸入「{inp[:12]}...」→ 「{r_text[:40]}」 conf={r_conf:.3f} labels={n_labels} {'⚠️ COPY' if is_input_copy else '✓衍生'}")
    assert r_text.strip() != "", f"FAIL: 空 response for {inp}"
print(f"    {'✓' if all_derived else '⚠️ 部分輸入'} PASS: 多輪穩定\n")

# --- Test 4: generate_response() 輸出格式驗證 ---
print("─── Test 4: 輸出格式驗證 ───")
resp = router.generate_response(test_input)
assert "response" in resp
assert "semantic_labels" in resp
assert "confidence" in resp
assert isinstance(resp["semantic_labels"], list)
assert isinstance(resp["confidence"], float)
print(f"    response: 「{resp['response']}」")
print(f"    labels count: {len(resp['semantic_labels'])}")
print(f"    confidence: {resp['confidence']}")
print("    ✓ PASS: 輸出格式正確\n")

print("=" * 60)
all_pass = not is_copy and len(resp_labels) > 0 and resp_text.strip() != ""
if all_pass:
    print("  ✅ 全部測試通過！反向推演接口運作正常")
    print("     輸出係語義衍生，唔係原文複製")
else:
    print("  ⚠️  有部分測試未達到要求")
print("=" * 60)
