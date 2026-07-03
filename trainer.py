"""
trainer.py — P2 訓練Agent模塊
================================
PTCF 自動訓練管線 Phase 2 核心參數掃描與訓練模塊。

負責：
- scan_parameter(params_grid, engine, samples) — 多維參數網格掃描
- run_training(samples) — 完整訓練流水線（分層權重 + Top 3 候選）
- evaluate_params(params, engine, samples) — 單組參數評估
- save_candidate(candidate) — 輸出候選參數包到 candidates/
- auto_train_loop() — 常駐循環：每20條新樣本 / 凌晨2點自動觸發

合約（參見 docs/auto-training-pipeline.md §二.2）：
  訓練Agent：分層抽取樣本 → 掃描多維參數空間 →
  迭代演算每組參數 → 保留 Top 3 綜合最佳配置 → 輸出候選包
"""

import os
import json
import time
import datetime
import itertools
import copy
import math
from typing import Dict, Any, Optional, List, Tuple, Callable

# ─── 路徑設定 ────────────────────────────────────────────────

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SAMPLES_DIR = os.path.join(BASE_DIR, 'training_samples')
CANDIDATES_DIR = os.path.join(BASE_DIR, 'candidates')
TRAINING_LOG_PATH = os.path.join(BASE_DIR, 'training_log.json')

# ─── 等級目錄對照（同 collector.py） ──────────────────────

LEVEL_DIRS = {
    "优质": os.path.join(SAMPLES_DIR, "优质"),
    "边界": os.path.join(SAMPLES_DIR, "边界"),
    "困难": os.path.join(SAMPLES_DIR, "困难"),
}

# ─── 訓練權重（分層訓練 §二.2 Process Step 1） ────────────

LEVEL_WEIGHTS = {
    "优质": 1.0,
    "边界": 0.7,
    "困难": 0.3,
}

# ─── 默認參數掃描網格（§二.2 + 規格書 §5.4） ──────────────

DEFAULT_PARAMS_GRID = {
    "kappa_0":   [6.0, 7.0, 7.5, 8.0, 9.0],
    "gamma_tau": [0.2, 0.25, 0.3, 0.35, 0.4],
    "threshold": [0.25, 0.28, 0.3, 0.32, 0.35],
    "D0":        [0.003, 0.005, 0.008],
    "k_S":       [3.0, 3.5, 4.0, 4.5],
}

# ─── 候選保留數 ────────────────────────────────────────────

TOP_K = 3

# ─── 樣本計數器（用於 auto_train_loop 判斷新樣本） ────────

_last_sample_count: int = 0


# ══════════════════════════════════════════════════════════════
#  內部輔助函數
# ══════════════════════════════════════════════════════════════


def _load_all_samples() -> List[Dict[str, Any]]:
    """從 training_samples/ 三級目錄載入全部樣本。

    掃描优质/边界/困难 三個子目錄，載入所有 JSON 樣本文件。

    Returns:
        List[Dict]: 樣本字典列表（含 level_tag 區分等級）
    """
    import glob
    samples = []
    for level_name in ["优质", "边界", "困难"]:
        level_dir = LEVEL_DIRS.get(level_name, os.path.join(SAMPLES_DIR, level_name))
        pattern = os.path.join(level_dir, "*.json")
        for fpath in sorted(glob.glob(pattern)):
            try:
                with open(fpath, 'r', encoding='utf-8') as f:
                    sample = json.load(f)
                # 確保 level_tag 正確
                if "level_tag" not in sample or not sample["level_tag"]:
                    sample["level_tag"] = level_name
                samples.append(sample)
            except (json.JSONDecodeError, OSError) as e:
                print(f"[trainer] ⚠️ 跳過損壞樣本 {fpath}: {e}")
    return samples


def _compute_weighted_score(
    recovery_pct: float,
    phase_sync: float,
    level_tag: str,
) -> float:
    """計算單條樣本的加權綜合分數。

    綜合考慮還原率、相位同步度和等級權重：
        score = (0.7 * recovery_pct + 0.3 * phase_sync * 100) * level_weight

    Args:
        recovery_pct: 還原百分比 (0~100)
        phase_sync:   相位同步分 R(t) (0~1)
        level_tag:    樣本等級 ("优质" / "边界" / "困难")

    Returns:
        float: 加權分數
    """
    weight = LEVEL_WEIGHTS.get(level_tag, 0.5)
    base = 0.7 * recovery_pct + 0.3 * (phase_sync * 100.0)
    return base * weight


def _build_candidate_id() -> str:
    """生成候選 ID: candidate_NNN (自增)"""
    os.makedirs(CANDIDATES_DIR, exist_ok=True)
    existing = [f for f in os.listdir(CANDIDATES_DIR) if f.startswith("candidate_") and f.endswith(".json")]
    n = len(existing) + 1
    return f"candidate_{n:03d}"


def _read_training_log() -> Dict[str, Any]:
    """讀取 training_log.json，若不存在或格式不兼容返回默認結構"""
    if os.path.exists(TRAINING_LOG_PATH):
        try:
            with open(TRAINING_LOG_PATH, 'r', encoding='utf-8') as f:
                data = json.load(f)
            # 兼容 collector.py 的舊格式（sessions → training_sessions）
            if isinstance(data, dict):
                if "training_sessions" not in data:
                    data["training_sessions"] = []
                return data
        except (json.JSONDecodeError, FileNotFoundError):
            pass
    return {
        "log_version": "1.0",
        "agent": "训练Agent",
        "created_at": datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S'),
        "training_sessions": [],
    }


def _update_training_log(training_result: Dict[str, Any]) -> None:
    """更新 training_log.json 添加一次訓練記錄。

    Args:
        training_result: run_training() 返回的訓練結果字典
    """
    log = _read_training_log()
    log["training_sessions"].append(training_result)
    log["last_updated"] = datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S')
    with open(TRAINING_LOG_PATH, 'w', encoding='utf-8') as f:
        json.dump(log, f, ensure_ascii=False, indent=2, default=str)
    print(f"[trainer] 📋 訓練日誌已更新: {TRAINING_LOG_PATH}")


def _apply_params_to_engine(engine: Any, params: Dict[str, Any]) -> None:
    """將參數字典應用到 PTCFEngine 實例。

    Args:
        engine: PTCFEngine 實例
        params: 包含 kappa_0, gamma_tau, threshold, D0, k_S 等的字典

    Note:
        - kappa_0 / D0 / gamma_tau / k_S 透過 config.apply() 作用於引擎核心
        - threshold 等解碼參數目前硬編碼在 ptcf_codec.py 中，
          此處設定到 engine 屬性供未來解碼器參考
    """
    # 使用 PTCFConfig 的 apply 機制
    from config import PTCFConfig

    # 從引擎反推當前基線配置
    cfg = PTCFConfig()

    # 覆蓋要掃描的參數
    for key, val in params.items():
        if hasattr(cfg, key):
            setattr(cfg, key, val)
        else:
            # 嘗試直接設定到 engine
            if hasattr(engine, f"_config_{key}"):
                setattr(engine, f"_config_{key}", val)
            elif hasattr(engine.params, key):
                setattr(engine.params, key, val)
            elif hasattr(engine, key):
                setattr(engine, key, val)

    cfg.apply(engine)


# ══════════════════════════════════════════════════════════════
#  核心公開 API
# ══════════════════════════════════════════════════════════════


def evaluate_params(
    params: Dict[str, Any],
    engine,
    samples: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """評估單組參數的綜合表現。

    流程：
    1. 將參數應用到 engine（透過 _apply_params_to_engine）
    2. 遍歷所有樣本，對每條執行 run_smart_segmented
    3. 收集還原率和相位同步度
    4. 計算加權平均分數

    Args:
        params:  候選參數字典型 e.g. {kappa_0: 7.5, gamma_tau: 0.3, ...}
        engine:  PTCFEngine 實例（會被參數修改）
        samples: 樣本列表（含 input, recovery_pct, phase_sync_score, level_tag）

    Returns:
        dict: {
            "params": {k: v, ...},
            "avg_recovery": float,   # 加權平均還原率 (%)
            "avg_r_t": float,        # 加權平均相位同步分 (0~1)
            "weighted_score": float, # 綜合加權分數
            "detail": [              # 每條樣本的評估結果
                {"id": str, "recovery_pct": float, "phase_sync": float,
                 "level_tag": str, "weight": float, "score": float},
            ],
            "total_samples": int,
        }
    """
    # 應用參數到引擎
    _apply_params_to_engine(engine, params)

    detail_list = []
    total_weight = 0.0
    weighted_recovery_sum = 0.0
    weighted_r_t_sum = 0.0
    weighted_score_sum = 0.0

    for sample in samples:
        input_text = sample.get("input", "")
        if not input_text:
            continue

        # 跑引擎
        output_text = engine.run_smart_segmented(input_text)

        # 計算還原率（同 collector.py _compute_recovery 邏輯）
        import re
        clean_input = re.sub(
            r'[\s，。！？；：,.!?;:…—、\'\"「」『』【】（）()\u3000\n\r\t]',
            '', input_text
        )
        clean_output = re.sub(
            r'[\s，。！？；：,.!?;:…—、\'\"「」『』【】（）()\u3000\n\r\t]',
            '', output_text
        )
        total_chars = len(clean_input)
        matched = 0
        if total_chars > 0:
            for i, ch in enumerate(clean_input):
                if i < len(clean_output) and clean_output[i] == ch:
                    matched += 1
            recovery_pct = (matched / total_chars) * 100.0
        else:
            recovery_pct = 0.0

        # 相位同步
        phase_sync = float(getattr(engine.state, 'R', 0.0)) if hasattr(engine, 'state') else 0.0

        # 樣本等級與權重
        level_tag = sample.get("level_tag", "边界")
        weight = LEVEL_WEIGHTS.get(level_tag, 0.5)

        # 單條分數
        score = _compute_weighted_score(recovery_pct, phase_sync, level_tag)

        detail_list.append({
            "id": sample.get("id", "unknown"),
            "input": input_text,
            "recovery_pct": round(recovery_pct, 2),
            "phase_sync": round(phase_sync, 4),
            "level_tag": level_tag,
            "weight": weight,
            "score": round(score, 4),
        })

        total_weight += weight
        weighted_recovery_sum += recovery_pct * weight
        weighted_r_t_sum += phase_sync * weight
        weighted_score_sum += score

    # 加權平均
    avg_recovery = weighted_recovery_sum / total_weight if total_weight > 0 else 0.0
    avg_r_t = weighted_r_t_sum / total_weight if total_weight > 0 else 0.0
    weighted_score = weighted_score_sum / total_weight if total_weight > 0 else 0.0

    return {
        "params": params.copy(),
        "avg_recovery": round(avg_recovery, 2),
        "avg_r_t": round(avg_r_t, 4),
        "weighted_score": round(weighted_score, 4),
        "detail": detail_list,
        "total_samples": len(samples),
    }


def scan_parameter(
    params_grid: Optional[Dict[str, List[Any]]] = None,
    engine=None,
    samples: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """多維參數網格掃描。

    對參數網格中的所有組合進行評估，返回按綜合分數排序的結果。

    Args:
        params_grid: 參數網格字典，如 {"kappa_0": [6.0, 7.0], "D0": [0.003, 0.005]}
                     若為 None，使用 DEFAULT_PARAMS_GRID
        engine:      PTCFEngine 實例。若為 None，自動創建。
        samples:     樣本列表。若為 None，從 training_samples/ 載入。

    Returns:
        List[Dict]: 按 weighted_score 降序排列的評估結果列表
    """
    if params_grid is None:
        params_grid = DEFAULT_PARAMS_GRID

    if samples is None:
        samples = _load_all_samples()

    if not samples:
        print("[trainer] ⚠️ 無樣本可供訓練，請先運行採集Agent收集樣本")
        return []

    if engine is None:
        from config import PTCFConfig
        from main import PTCFEngine
        cfg = PTCFConfig.load()
        engine = PTCFEngine()
        cfg.apply(engine)

    # 構建所有參數組合
    param_names = list(params_grid.keys())
    param_values = [params_grid[name] for name in param_names]
    total_combos = 1
    for v in param_values:
        total_combos *= len(v)

    print(f"[trainer] 🔬 參數掃描開始: {total_combos} 組組合")
    print(f"[trainer]    參數: {param_names}")
    print(f"[trainer]    樣本: {len(samples)} 條")
    print(f"{'=' * 60}")

    results = []
    combo_idx = 0

    for combo in itertools.product(*param_values):
        params = dict(zip(param_names, combo))
        combo_idx += 1

        # 每次用全新引擎（避免狀態殘留）
        # 使用 import 避免循環引用
        from config import PTCFConfig
        from main import PTCFEngine
        fresh_engine = PTCFEngine()
        fresh_cfg = PTCFConfig.load()
        fresh_cfg.apply(fresh_engine)

        print(f"[trainer] [{combo_idx}/{total_combos}] 評估: {params}")

        result = evaluate_params(params, fresh_engine, samples)

        print(f"          → avg_recovery={result['avg_recovery']:.1f}%  "
              f"avg_r_t={result['avg_r_t']:.3f}  "
              f"score={result['weighted_score']:.2f}")

        results.append(result)

    # 按加權分數降序排列
    results.sort(key=lambda r: r["weighted_score"], reverse=True)

    print(f"\n{'=' * 60}")
    print(f"[trainer] 🏆 參數掃描完成 — Top 5:")
    for i, r in enumerate(results[:5]):
        print(f"   #{i+1}: {r['params']}  "
              f"recovery={r['avg_recovery']:.1f}%  "
              f"r_t={r['avg_r_t']:.3f}  "
              f"score={r['weighted_score']:.2f}")

    return results


def save_candidate(candidate: Dict[str, Any]) -> str:
    """將候選參數包寫入 candidates/ 目錄。

    Args:
        candidate: 候選參數包字典（需含 candidate_id 鍵）

    Returns:
        str: 寫入的完整檔案路徑
    """
    os.makedirs(CANDIDATES_DIR, exist_ok=True)

    candidate_id = candidate.get("candidate_id", _build_candidate_id())
    if "candidate_id" not in candidate:
        candidate["candidate_id"] = candidate_id

    filepath = os.path.join(CANDIDATES_DIR, f"{candidate_id}.json")

    with open(filepath, 'w', encoding='utf-8') as f:
        json.dump(candidate, f, ensure_ascii=False, indent=2, default=str)

    print(f"[trainer] 💾 候選參數包已儲存: {filepath}")
    return filepath


def run_training(
    samples: Optional[List[Dict[str, Any]]] = None,
    engine=None,
    params_grid: Optional[Dict[str, List[Any]]] = None,
    top_k: int = TOP_K,
) -> Dict[str, Any]:
    """完整訓練流水線。

    流程（§二.2 Process）：
    1. 載入全部樣本，分層加權（优质=1.0, 边界=0.7, 困难=0.3）
    2. 掃描多維參數空間（網格搜索）
    3. 評估每組參數的綜合表現
    4. 保留 Top K 組最佳配置
    5. 輸出候選參數包到 candidates/
    6. 更新 training_log.json

    Args:
        samples:     樣本列表。若為 None，從 training_samples/ 載入。
        engine:      PTCFEngine 實例。若為 None，自動創建。
        params_grid: 參數網格。若為 None，使用 DEFAULT_PARAMS_GRID。
        top_k:       保留的最佳候選數 (default=3)

    Returns:
        dict: {
            "session_id": str,
            "timestamp": str,
            "base_version": str,
            "total_samples": int,
            "params_grid": dict,
            "top_candidates": list,
            "summary": dict,
        }
    """
    if samples is None:
        samples = _load_all_samples()

    # 確保 engine 已初始化（供後續 Step 6 審計用）
    if engine is None:
        from config import PTCFConfig
        from main import PTCFEngine
        cfg = PTCFConfig.load()
        engine = PTCFEngine()
        cfg.apply(engine)

    if not samples:
        print("[trainer] ❌ 無樣本可供訓練")
        return {"error": "no_samples", "total_samples": 0}

    print(f"\n{'#' * 60}")
    print(f"[trainer] 🚀 訓練流水線啟動")
    print(f"[trainer]    樣本總數: {len(samples)}")
    # 分級統計
    level_counts = {"优质": 0, "边界": 0, "困难": 0}
    for s in samples:
        tag = s.get("level_tag", "边界")
        if tag in level_counts:
            level_counts[tag] += 1
    for tag, cnt in level_counts.items():
        print(f"[trainer]      {tag}: {cnt} (weight={LEVEL_WEIGHTS[tag]})")
    print(f"{'#' * 60}")

    # ── Step 1: 參數掃描 ──
    scan_results = scan_parameter(params_grid, engine, samples)

    if not scan_results:
        return {"error": "scan_failed", "total_samples": len(samples)}

    # ── Step 2: 保留 Top K ──
    top_results = scan_results[:top_k]

    # ── Step 3: 構建候選包並寫入 ──
    candidates_list = []
    for rank, result in enumerate(top_results):
        candidate_id = _build_candidate_id()

        candidate = {
            "candidate_id": candidate_id,
            "rank": rank + 1,
            "base_version": "v1.00",  # 由封裝Agent更新
            "params": result["params"],
            "avg_recovery": result["avg_recovery"],
            "avg_r_t": result["avg_r_t"],
            "weighted_score": result["weighted_score"],
            "test_sample_count": result["total_samples"],
            "detail": result.get("detail", []),
            "generate_time": datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S'),
        }

        save_candidate(candidate)
        candidates_list.append(candidate)

    # ── Step 4: 構建訓練結果 ──
    training_result = {
        "session_id": f"train_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}",
        "timestamp": datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S'),
        "type": "full_training",
        "base_version": "v1.00",
        "total_samples": len(samples),
        "sample_summary": {
            "优质": level_counts["优质"],
            "边界": level_counts["边界"],
            "困难": level_counts["困难"],
            "total": len(samples),
        },
        "params_scan": {
            "parameter_names": list(params_grid.keys()) if params_grid else list(DEFAULT_PARAMS_GRID.keys()),
            "total_combinations": len(scan_results),
        },
        "top_candidates": [
            {
                "candidate_id": c["candidate_id"],
                "rank": c["rank"],
                "params": c["params"],
                "avg_recovery": c["avg_recovery"],
                "avg_r_t": c["avg_r_t"],
                "weighted_score": c["weighted_score"],
            }
            for c in candidates_list
        ],
        "summary": {
            "best_recovery": candidates_list[0]["avg_recovery"] if candidates_list else 0,
            "best_r_t": candidates_list[0]["avg_r_t"] if candidates_list else 0,
            "best_score": candidates_list[0]["weighted_score"] if candidates_list else 0,
            "candidate_count": len(candidates_list),
        },
    }

    # ── Step 5: 更新訓練日誌 ──
    _update_training_log(training_result)

    # ── Step 6: 自動觸發 P3 審計Agent ──
    try:
        from auditor import audit_new_candidates
        print(f"\n[ trainer → auditor ] 🔄 候選包已就緒，調度審計Agent...")
        audit_new_candidates(engine=engine)
    except ImportError:
        print(f"[trainer] ⚠️ auditor.py 尚未就緒，跳過審計")
    except Exception as audit_err:
        print(f"[trainer] ⚠️ 審計Agent調度異常 (非致命): {audit_err}")

    print(f"\n{'#' * 60}")
    print(f"[trainer] ✅ 訓練流水線完成")
    print(f"[trainer]   Top 1: {candidates_list[0]['params']}")
    print(f"[trainer]   recovery={candidates_list[0]['avg_recovery']:.1f}%  "
          f"r_t={candidates_list[0]['avg_r_t']:.3f}")
    print(f"[trainer]   共輸出 {len(candidates_list)} 組候選包到 {CANDIDATES_DIR}")
    print(f"{'#' * 60}")

    return training_result


def auto_train_loop(
    engine=None,
    check_interval_seconds: int = 3600,
    new_sample_threshold: int = 20,
) -> None:
    """常駐訓練循環。

    自動觸發條件（任一滿足）：
    1. 新樣本數 ≥ new_sample_threshold (默認 20)
    2. 每日凌晨 2:00 全量重訓

    Args:
        engine:                PTCFEngine 實例。若為 None 自動創建。
        check_interval_seconds: 檢查間隔（秒），默認 3600 (1小時)
        new_sample_threshold:   觸發訓練的新增樣本閾值
    """
    global _last_sample_count

    if engine is None:
        from config import PTCFConfig
        from main import PTCFEngine
        cfg = PTCFConfig.load()
        engine = PTCFEngine()
        cfg.apply(engine)

    # 初始樣本基數
    initial_samples = _load_all_samples()
    _last_sample_count = len(initial_samples)

    print(f"[trainer] 🚀 訓練Agent常駐循環啟動")
    print(f"[trainer]    初始樣本數: {_last_sample_count}")
    print(f"[trainer]    檢查間隔: {check_interval_seconds}秒")
    print(f"[trainer]    新樣本閾值: {new_sample_threshold}")
    print(f"[trainer]    每日凌晨 2:00 全量重訓")
    print(f"[trainer]    按 Ctrl+C 優雅停止\n")

    def _is_near_2am() -> bool:
        """檢查是否接近凌晨 2:00（前後 30 分鐘範圍內）"""
        now = datetime.datetime.now()
        # 凌晨 1:30 ~ 2:30 之間
        target_start = now.replace(hour=1, minute=30, second=0, microsecond=0)
        target_end = now.replace(hour=2, minute=30, second=0, microsecond=0)
        # 如果已過 target_end（即 2:30 之後），檢查是否接近明天的 2am
        if now > target_end:
            target_start += datetime.timedelta(days=1)
            target_end += datetime.timedelta(days=1)
        # 若尚未到 target_start（1:30），用今天的時間
        if now < target_start:
            pass  # target_start/end 保持今天的
        return target_start <= now <= target_end

    _last_2am_run_date = datetime.date.today() - datetime.timedelta(days=1)

    try:
        while True:
            now = datetime.datetime.now()
            current_samples = _load_all_samples()
            current_count = len(current_samples)
            new_samples = current_count - _last_sample_count

            trigger_reason = None

            # ── 條件1: 新樣本累積達標 ──
            if new_samples >= new_sample_threshold:
                trigger_reason = f"新樣本累積 {new_samples} 條 (閾值 {new_sample_threshold})"

            # ── 條件2: 每日凌晨 2:00 全量重訓 ──
            if _is_near_2am() and _last_2am_run_date != datetime.date.today():
                trigger_reason = "每日凌晨 2:00 例行全量重訓"

            if trigger_reason:
                print(f"\n{'#' * 60}")
                print(f"[trainer] ⏰ 觸發訓練: {trigger_reason}")
                print(f"[trainer]    當前樣本: {current_count} 條")
                print(f"{'#' * 60}\n")

                run_training(samples=current_samples, engine=engine)

                # 更新追蹤狀態
                _last_sample_count = current_count
                if _is_near_2am():
                    _last_2am_run_date = datetime.date.today()

            else:
                if new_samples > 0:
                    print(f"[trainer] ⏳ 檢查: 樣本 {current_count} 條 "
                          f"(新 {new_samples}/{new_sample_threshold}) — "
                          f"尚未達標，繼續等待")
                # else: 無新樣本，安靜等待

            # 休眠
            time.sleep(check_interval_seconds)

    except KeyboardInterrupt:
        print(f"\n[trainer] 🛑 訓練Agent已優雅停止")
    except Exception as e:
        print(f"\n[trainer] ❌ 訓練Agent異常終止: {e}")
        raise


# ══════════════════════════════════════════════════════════════
#  CLI 入口
# ══════════════════════════════════════════════════════════════

if __name__ == '__main__':
    import sys

    if len(sys.argv) > 1 and sys.argv[1] == '--once':
        # 單次完整訓練
        from config import PTCFConfig
        from main import PTCFEngine
        cfg = PTCFConfig.load()
        e = PTCFEngine()
        cfg.apply(e)
        run_training(engine=e)

    elif len(sys.argv) > 1 and sys.argv[1] == '--scan':
        # 僅做參數掃描（可指定輸出文件）
        from config import PTCFConfig
        from main import PTCFEngine
        cfg = PTCFConfig.load()
        e = PTCFEngine()
        cfg.apply(e)
        samples = _load_all_samples()
        results = scan_parameter(engine=e, samples=samples)
        if len(sys.argv) > 2:
            with open(sys.argv[2], 'w', encoding='utf-8') as f:
                json.dump(results, f, ensure_ascii=False, indent=2, default=str)
            print(f"[trainer] 掃描結果已寫入 {sys.argv[2]}")

    elif len(sys.argv) > 1 and sys.argv[1] == '--loop':
        # 常駐循環模式
        from config import PTCFConfig
        from main import PTCFEngine
        cfg = PTCFConfig.load()
        e = PTCFEngine()
        cfg.apply(e)
        interval = int(sys.argv[2]) if len(sys.argv) > 2 else 3600
        threshold = int(sys.argv[3]) if len(sys.argv) > 3 else 20
        auto_train_loop(engine=e, check_interval_seconds=interval,
                        new_sample_threshold=threshold)

    else:
        print("PTCF 訓練Agent — P2")
        print("=" * 40)
        print("用法:")
        print("  python trainer.py --once             單次完整訓練")
        print("  python trainer.py --scan [output]    僅參數掃描")
        print("  python trainer.py --loop [interval] [threshold]")
        print("                        常駐循環 (interval秒, 默認3600)")
        print()
        print("API:")
        print("  from trainer import scan_parameter, evaluate_params,")
        print("      run_training, save_candidate, auto_train_loop")
