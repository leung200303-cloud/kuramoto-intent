"""
collector.py — P1 採集Agent模塊
=================================
PTCF 自動訓練管線 Phase 1 核心採集模塊。

負責：
- collect_sample(input_text, engine) — 執行 run_smart_segmented，輸出 JSON 樣本
- run_standard_tests(engine) — 跑 5 條預設測試句
- classify_sample(recovery_pct) — 按比例分优质/边界/困难
- save_sample(sample) — 寫入 training_samples/ 對應子目錄
- collect_loop() — 常駐循環：每6小時跑一次標準集

合約（參見 docs/auto-training-pipeline.md §二.1）：
  採集Agent：搜集新樣本 → 自動執行5條標準測試句 + 呼叫 run_smart_segmented()
  → 按還原百分比自動分類歸檔
"""

import os
import json
import time
import datetime
import re
from typing import Dict, Any, Optional, List


# ══════════════════════════════════════════════════════════════════
#  路徑設定
# ══════════════════════════════════════════════════════════════════

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SAMPLES_DIR = os.path.join(BASE_DIR, 'training_samples')
TRAINING_LOG_PATH = os.path.join(BASE_DIR, 'training_log.json')

# 等級目錄對照
LEVEL_DIR_MAP = {
    "优质": os.path.join(SAMPLES_DIR, "优质"),
    "边界": os.path.join(SAMPLES_DIR, "边界"),
    "困难": os.path.join(SAMPLES_DIR, "困难"),
}


# ══════════════════════════════════════════════════════════════════
#  標準測試句（§二.1 合約）
# ══════════════════════════════════════════════════════════════════

STANDARD_TESTS = [
    "海豚服從我指令",                          # 7字優質 (純粵語短句)
    "海豚即刻聽我吩咐",                        # 8字邊界 (純粵語短句)
    "海豚聽唔聽明我講乜",                      # 10字邊界 (純粵語中句)
    "海豚記低所有調校參數，聽從0號ROOT一切指令",  # 混合困難 (含數字/標點/長句)
    "Hello 海豚 聽我指令",                      # 中英混合困難
]


# ══════════════════════════════════════════════════════════════════
#  內部輔助函數
# ══════════════════════════════════════════════════════════════════

_sample_counter = 0


def _next_sample_id() -> str:
    """生成樣本ID sample_YYYYMMDD_NNN (每日歸零)"""
    global _sample_counter
    _sample_counter += 1
    today = datetime.datetime.now().strftime('%Y%m%d')
    return f"sample_{today}_{_sample_counter:03d}"


def _compute_recovery(input_text: str, output_text: str) -> tuple:
    """計算還原率：統計非標點字符的逐位匹配數。

    比對 input 和 output 中非標點／非空白字符：
    - 逐字符位置比對（同位置相等即算匹配）
    - 忽略標點符號、空白、換行

    Returns:
        (matched_chars: int, total_chars: int)
    """
    # 清理 input：只保留 CJK + 英數
    clean_input = re.sub(
        r'[\s，。！？；：,.!?;:…—、\'\"「」『』【】（）()\u3000\n\r\t]',
        '', input_text
    )
    total = len(clean_input)
    if total == 0:
        return (0, 0)

    # 清理 output：同樣規則
    clean_output = re.sub(
        r'[\s，。！？；：,.!?;:…—、\'\"「」『』【】（）()\u3000\n\r\t]',
        '', output_text
    )

    matched = 0
    for i, ch in enumerate(clean_input):
        if i < len(clean_output) and clean_output[i] == ch:
            matched += 1

    return (matched, total)


def _detect_scene_tag(input_text: str) -> str:
    """自動檢測場景標籤（語義分類）

    規則（依 auto-training-pipeline.md 樣本格式規範）：
    - 含英文字母 + 含數字  → "mixed_long_complex"  (最複雜)
    - 含英文字母           → "mixed_cn_en_hybrid" (中英混合)
    - 含數字 0-9          → "mixed_long_complex" (含數字/混合)
    - CJK ≤ 8 字          → "pure_cantonese_short"
    - CJK 9-15 字         → "pure_cantonese_medium"
    - CJK > 15 字         → "pure_cantonese_long"
    """
    has_english = bool(re.search(r'[a-zA-Z]', input_text))
    has_digits = bool(re.search(r'[0-9]', input_text))
    cjk_chars = re.findall(r'[\u4e00-\u9fff]', input_text)
    cjk_count = len(cjk_chars)

    if has_english:
        if has_digits:
            return "mixed_long_complex"
        return "mixed_cn_en_hybrid"
    if has_digits:
        return "mixed_long_complex"
    if cjk_count <= 8:
        return "pure_cantonese_short"
    elif cjk_count <= 15:
        return "pure_cantonese_medium"
    else:
        return "pure_cantonese_long"


def _get_engine_version(engine) -> str:
    """嘗試從引擎取得版本號，否則返回 v1.00"""
    # 檢查 engine 是否有版本屬性
    if hasattr(engine, 'version'):
        return str(engine.version)
    # 可從 engine.params 或 engine.__class__ 推斷
    return "v1.00"


# ══════════════════════════════════════════════════════════════════
#  核心公開 API
# ══════════════════════════════════════════════════════════════════

def collect_sample(input_text: str, engine, steps_per_segment: int = 20) -> Dict[str, Any]:
    """採集單條樣本。

    流程（§二.1 Process）：
    1. 呼叫 engine.run_smart_segmented() 完成相位解碼演算
    2. 擷取還原輸出、置信度、相位同步分數
    3. 計算還原百分比
    4. 自動分類（优质/边界/困难）
    5. 返回標準 JSON 格式樣本

    Args:
        input_text: 輸入的粵語指令文本
        engine:     PTCFEngine 實例（from main import PTCFEngine）
        steps_per_segment: 每段場演化步數 (default=20)

    Returns:
        dict: 符合規格書 §二.1 的標準樣本 JSON
    """
    # ── 1. 執行相位解碼 ──
    output_text = engine.run_smart_segmented(
        input_text,
        steps_per_segment=steps_per_segment,
    )

    # ── 2. 擷取引擎狀態 ──
    confidence = getattr(engine, 'last_confidence', 0.0)

    # ── 3. 計算還原率 ──
    matched, total = _compute_recovery(input_text, output_text)
    recovery_str = f"{matched}/{total}"
    recovery_pct = (matched / total * 100.0) if total > 0 else 0.0

    # ── 4. 相位同步分數 R(t) ──
    phase_sync = float(getattr(engine.state, 'R', 0.0)) if hasattr(engine, 'state') else 0.0

    # ── 5. 場景標籤 ──
    scene_tag = _detect_scene_tag(input_text)

    # ── 6. 分類 ──
    level_tag = classify_sample(recovery_pct)

    # ── 7. 構建樣本 ──
    sample = {
        "id": _next_sample_id(),
        "input": input_text,
        "output": output_text,
        "recovery": recovery_str,
        "recovery_pct": round(recovery_pct, 1),
        "confidence": round(confidence, 4),
        "phase_sync_score": round(phase_sync, 2),
        "scene_tag": scene_tag,
        "level_tag": level_tag,
        "timestamp": datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S'),
        "engine_version": _get_engine_version(engine),
    }

    return sample


def classify_sample(recovery_pct: float) -> str:
    """按還原百分比自動分類樣本等級。

    Args:
        recovery_pct: 還原百分比 (0.0 ~ 100.0)

    Returns:
        str: "优质" (recovery_pct ≥ 90)
             "边界" (60 ≤ recovery_pct < 90)
             "困难" (recovery_pct < 60)
    """
    if recovery_pct >= 90.0:
        return "优质"
    elif recovery_pct >= 60.0:
        return "边界"
    else:
        return "困难"


def save_sample(sample: Dict[str, Any]) -> str:
    """將樣本寫入 training_samples/ 對應子目錄。

    目錄規則：
        training_samples/优质/   → 當 level_tag == "优质"
        training_samples/边界/   → 當 level_tag == "边界"
        training_samples/困难/   → 當 level_tag == "困难"

    Args:
        sample: 標準樣本 dict（含 id、level_tag 等鍵）

    Returns:
        str: 寫入的完整檔案路徑
    """
    level = sample.get("level_tag", "边界")
    sample_id = sample.get("id", "unknown")

    # 確定目錄
    level_dir = LEVEL_DIR_MAP.get(level, os.path.join(SAMPLES_DIR, level))
    os.makedirs(level_dir, exist_ok=True)

    # 寫入 JSON
    filepath = os.path.join(level_dir, f"{sample_id}.json")
    with open(filepath, 'w', encoding='utf-8') as f:
        json.dump(sample, f, ensure_ascii=False, indent=2)

    print(f"[collector] ✅ 樣本已儲存: {filepath}")
    return filepath


def run_standard_tests(engine) -> List[Dict[str, Any]]:
    """執行 5 條標準測試句（§二.1 Process Step 2）。

    對每條測試句：
    1. 呼叫 collect_sample() 完成採集
    2. 呼叫 save_sample() 自動儲存到對應子目錄
    3. 更新 training_log.json

    Args:
        engine: PTCFEngine 實例

    Returns:
        List[Dict]: 本次採集的全部樣本列表
    """
    samples = []

    for i, test_input in enumerate(STANDARD_TESTS):
        print(f"\n{'=' * 60}")
        print(f"[collector] 📝 標準測試 {i + 1}/{len(STANDARD_TESTS)}: "
              f"\"{test_input}\"")
        print(f"{'=' * 60}")

        sample = collect_sample(test_input, engine)
        save_sample(sample)
        samples.append(sample)

        print(f"[collector]   ├ 分類: {sample['level_tag']}")
        print(f"[collector]   ├ 還原: {sample['recovery']} "
              f"({sample['recovery_pct']}%)")
        print(f"[collector]   └ 置信度: {sample['confidence']:.4f} | "
              f"同步: {sample['phase_sync_score']:.2f}")

    # 更新訓練日誌
    _update_training_log(samples)

    print(f"\n[collector] 🎯 標準測試集完成: {len(samples)} 條樣本已歸檔")
    print(f"[collector]   优质={sum(1 for s in samples if s['level_tag']=='优质')} "
          f"边界={sum(1 for s in samples if s['level_tag']=='边界')} "
          f"困难={sum(1 for s in samples if s['level_tag']=='困难')}")

    return samples


def _update_training_log(samples: List[Dict[str, Any]]) -> None:
    """更新 training_log.json（追加本次採集會話）。"""
    # 載入或初始化日誌
    if os.path.exists(TRAINING_LOG_PATH):
        try:
            with open(TRAINING_LOG_PATH, 'r', encoding='utf-8') as f:
                log = json.load(f)
        except (json.JSONDecodeError, FileNotFoundError):
            log = None
    else:
        log = None

    if log is None:
        log = {
            "log_version": "1.0",
            "agent": "采集Agent",
            "created_at": datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S'),
            "sessions": [],
        }

    # 構造本次會話紀錄
    session = {
        "session_id": f"session_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}",
        "timestamp": datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S'),
        "type": "standard_test" if len(samples) == len(STANDARD_TESTS) else "manual_collect",
        "sample_count": len(samples),
        "sample_ids": [s.get("id", "") for s in samples],
        "summary": {
            "优质": sum(1 for s in samples if s.get("level_tag") == "优质"),
            "边界": sum(1 for s in samples if s.get("level_tag") == "边界"),
            "困难": sum(1 for s in samples if s.get("level_tag") == "困难"),
        },
    }

    log["sessions"].append(session)
    log["last_updated"] = datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S')

    with open(TRAINING_LOG_PATH, 'w', encoding='utf-8') as f:
        json.dump(log, f, ensure_ascii=False, indent=2, default=str)

    print(f"[collector] 📋 訓練日誌已更新: {TRAINING_LOG_PATH}")


def collect_loop(engine=None, interval_hours: int = 6):
    """常駐循環：每 interval_hours 小時跑一次標準測試集。

    符合 §二.1 執行頻率：「閒置狀態每6小時完整跑一次標準測試集」

    用法：
        from main import PTCFEngine
        from config import PTCFConfig

        cfg = PTCFConfig.load()
        engine = PTCFEngine()
        cfg.apply(engine)
        collect_loop(engine, interval_hours=6)

    Args:
        engine:         PTCFEngine 實例。若為 None 則自動導入創建。
        interval_hours: 運行間隔（小時），默認 6。
    """
    if engine is None:
        try:
            from config import PTCFConfig
            from main import PTCFEngine
            cfg = PTCFConfig.load()
            engine = PTCFEngine()
            cfg.apply(engine)
        except ImportError as e:
            print(f"[collector] ❌ 無法自動導入引擎模塊: {e}")
            print("[collector] 請傳入 engine 實例")
            return

    print(f"[collector] 🚀 採集Agent常駐循環啟動 (間隔={interval_hours}小時)")
    print(f"[collector] 按 Ctrl+C 優雅停止循環")

    try:
        while True:
            now = datetime.datetime.now()
            next_run = now + datetime.timedelta(hours=interval_hours)

            print(f"\n{'#' * 60}")
            print(f"[collector] ⏰ 開始標準測試集: {now.strftime('%Y-%m-%d %H:%M:%S')}")
            print(f"{'#' * 60}")

            run_standard_tests(engine)

            print(f"\n[collector] 😴 休眠 {interval_hours} 小時")
            print(f"[collector]    下次執行: {next_run.strftime('%Y-%m-%d %H:%M:%S')}")
            print(f"{'#' * 60}\n")

            time.sleep(interval_hours * 3600)

    except KeyboardInterrupt:
        print(f"\n[collector] 🛑 採集Agent已優雅停止")
    except Exception as e:
        print(f"\n[collector] ❌ 採集Agent異常終止: {e}")
        raise


# ══════════════════════════════════════════════════════════════════
#  CLI 入口
# ══════════════════════════════════════════════════════════════════

if __name__ == '__main__':
    import sys

    if len(sys.argv) > 1 and sys.argv[1] == '--once':
        # 單次運行標準測試集
        from config import PTCFConfig
        from main import PTCFEngine
        cfg = PTCFConfig.load()
        e = PTCFEngine()
        cfg.apply(e)
        run_standard_tests(e)

    elif len(sys.argv) > 1 and sys.argv[1] == '--loop':
        # 常駐循環模式
        from config import PTCFConfig
        from main import PTCFEngine
        cfg = PTCFConfig.load()
        e = PTCFEngine()
        cfg.apply(e)
        interval = int(sys.argv[2]) if len(sys.argv) > 2 else 6
        collect_loop(engine=e, interval_hours=interval)

    else:
        print("PTCF 採集Agent — P1")
        print("=" * 40)
        print("用法:")
        print("  python collector.py --once         單次運行標準測試集")
        print("  python collector.py --loop [N]     常駐循環 (每N小時, 默認6)")
        print()
        print("API:")
        print("  from collector import collect_sample, run_standard_tests,")
        print("      classify_sample, save_sample, collect_loop")
