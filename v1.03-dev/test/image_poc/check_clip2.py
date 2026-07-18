import clip, os
print("clip import OK")
# 唔自動下載，只試 tokenizer
tok = clip.tokenize(["a photo of a cat", "a photo of a car"])
print(f"tokenizer OK, shape={tok.shape}")
# 試 list_models
models = clip.available_models()
print(f"available: {models}")
