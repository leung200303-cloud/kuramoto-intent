import importlib
mods = ['clip', 'open_clip', 'transformers', 'torch', 'sentence_transformers', 'onnxruntime']
for m in mods:
    try:
        mod = importlib.import_module(m)
        ver = getattr(mod, '__version__', 'ok')
        print(f'OK   {m}  {ver}')
    except ImportError:
        print(f'MISS {m}')
