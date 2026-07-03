"""
auditor.py — P3 審計Agent模塊
================================
PTCF 自動訓練管線 Phase 3 核心審計模塊。

負責：
- audit_candidate(candidate_path, engine) — 單個候選包審計
- compare_with_baseline(candidate_result, baseline) — 對比三項指標
- audit_new_candidates() — 掃描 candidates/ 未審計嘅候選包，自動審計
- get_baseline() — 從 training_log.json 讀取當前 ACTIVE 版本基線
- audit_loop() — 常駐監控 candidates/，新包入庫自動審計

合約（參見 docs/auto-training-pipeline.md §二.3）：
  審計Agent：載入候選參數臨時啟動 PTCF 引擎 →
  跑完整壓力測試集 → 對比舊版基線三項指標 →
  合格標記待封裝，不合格直接丟棄記錄原因
"""

import os
import json
import time
import datetime
import re
import shutil
from typing import Dict, Any, Optional, List, Tuple

# ─── 路徑設定 ────────────────────────────────────────────────

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SAMPLES_DIR = os.path.join(BASE_DIR, 'training_samples')
CANDIDATES_DIR = os.path.join(BASE_DIR, 'candidates')
TRAINING_LOG_PATH = os.path.join(BASE_DIR, 'training_log.json')
AUDIT_TRAIL_PATH = os.path.join(BASE_DIR, 'audit_trail.json')

# ─── 等級目錄對照 ──────────────────────────────────────────

LEVEL_DIRS = {
    "优质": os.path.join(SAMPLES_DIR, "优质"),
    "边界": os.path.join(SAMPLES_DIR, "边界"),
    "困难": os.path.join(SAMPLES_DIR, "困难"),
}

# ─── 容錯字符（用於 recovery 計算，同 trainer.py 一致） ──

CLEAN_RE = re.compile(
    r'[\s，。！？；：,.!?;:…—、\'\"「」『』【】（）()\u3000\n\r\t]'
)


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
                if "level_tag" not in sample or not sample["level_tag"]:
                    sample["level_tag"] = level_name
                samples.append(sample)
            except (json.JSONDecodeError, OSError) as e:
                print(f"[auditor] ⚠️ 跳過損壞樣本 {fpath}: {e}")
    return samples


def _compute_recovery(input_text: str, output_text: str) -> float:
    """計算字符級別還原率（同 trainer.py evaluate_params 一致）。

    Args:
        input_text:  原始輸入文本
        output_text: 引擎解碼輸出文本

    Returns:
        float: 還原百分比 (0~100)
    """
    clean_input = CLEAN_RE.sub('', input_text)
    clean_output = CLEAN_RE.sub('', output_text)
    total_chars = len(clean_input)
    if total_chars == 0:
        return 0.0
    matched = 0
    for i, ch in enumerate(clean_input):
        if i < len(clean_output) and clean_output[i] == ch:
            matched += 1
    return (matched / total_chars) * 100.0


def _read_training_log() -> Dict[str, Any]:
    """讀取 training_log.json，若不存在返回默認結構"""
    if os.path.exists(TRAINING_LOG_PATH):
        try:
            with open(TRAINING_LOG_PATH, 'r', encoding='utf-8') as f:
                data = json.load(f)
            if isinstance(data, dict):
                if "training_sessions" not in data:
                    data["training_sessions"] = []
                return data
        except (json.JSONDecodeError, FileNotFoundError):
            pass
    return {
        "log_version": "1.0",
        "agent": "审计Agent",
        "created_at": datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S'),
        "training_sessions": [],
    }


def _read_audit_trail() -> List[Dict[str, Any]]:
    """讀取 audit_trail.json，若不存在返回空列表"""
    if os.path.exists(AUDIT_TRAIL_PATH):
        try:
            with open(AUDIT_TRAIL_PATH, 'r', encoding='utf-8') as f:
                data = json.load(f)
            if isinstance(data, list):
                return data
        except (json.JSONDecodeError, FileNotFoundError):
            pass
    return []


def _write_audit_trail(entry: Dict[str, Any]) -> None:
    """追加一條審計記錄到 audit_trail.json"""
    trail = _read_audit_trail()
    trail.append(entry)
    with open(AUDIT_TRAIL_PATH, 'w', encoding='utf-8') as f:
        json.dump(trail, f, ensure_ascii=False, indent=2, default=str)
    print(f"[auditor] 📋 審計記錄已寫入: {AUDIT_TRAIL_PATH}")


def _apply_params_to_engine(engine: Any, params: Dict[str, Any]) -> None:
    """將參數字典應用到 PTCFEngine 實例（同 trainer.py 一致）。"""
    from config import PTCFConfig

    cfg = PTCFConfig()
    for key, val in params.items():
        if hasattr(cfg, key):
            setattr(cfg, key, val)
        else:
            if hasattr(engine, f"_config_{key}"):
                setattr(engine, f"_config_{key}", val)
            elif hasattr(engine.params, key):
                setattr(engine.params, key, val)
            elif hasattr(engine, key):
                setattr(engine, key, val)

    cfg.apply(engine)


def _make_candidate_result(
    candidate_id: str,
    candidate_params: Dict[str, Any],
    samples: List[Dict[str, Any]],
    engine,
) -> Dict[str, Any]:
    """用候選參數跑全部樣本，生成評估結果字典。

    Args:
        candidate_id:     候選包 ID
        candidate_params: 候選參數字典型
        samples:          樣本列表
        engine:           已載入候選參數嘅 PTCFEngine 實例

    Returns:
        dict: {
            "candidate_id": str,
            "params": dict,
            "avg_recovery": float,
            "avg_r_t": float,
            "total_samples": int,
            "crash_count": int,
            "crashed_samples": list,
            "detail": [{"id", "input", "recovery_pct", "phase_sync", ...}],
        }
    """
    detail_list = []
    crash_count = 0
    crashed_samples = []

    for sample in samples:
        input_text = sample.get("input", "")
        if not input_text:
            continue

        # 跑引擎，捕獲崩潰
        try:
            output_text = engine.run_smart_segmented(input_text)
            crash_occurred = False
        except Exception as e:
            output_text = ""
            crash_occurred = True
            crash_count += 1
            crashed_samples.append({
                "id": sample.get("id", "unknown"),
                "error": str(e),
            })

        # 計算還原率
        recovery_pct = _compute_recovery(input_text, output_text) if not crash_occurred else 0.0

        # 相位同步
        phase_sync = float(getattr(engine.state, 'R', 0.0)) if hasattr(engine, 'state') else 0.0

        detail_list.append({
            "id": sample.get("id", "unknown"),
            "input": input_text,
            "recovery_pct": round(recovery_pct, 2),
            "phase_sync": round(phase_sync, 4),
            "level_tag": sample.get("level_tag", "边界"),
            "crashed": crash_occurred,
        })

    # 計算平均
    valid_details = [d for d in detail_list if not d["crashed"]]
    if valid_details:
        avg_recovery = sum(d["recovery_pct"] for d in valid_details) / len(valid_details)
        avg_r_t = sum(d["phase_sync"] for d in valid_details) / len(valid_details)
    else:
        avg_recovery = 0.0
        avg_r_t = 0.0

    return {
        "candidate_id": candidate_id,
        "params": candidate_params.copy(),
        "avg_recovery": round(avg_recovery, 2),
        "avg_r_t": round(avg_r_t, 4),
        "total_samples": len(samples),
        "crash_count": crash_count,
        "crashed_samples": crashed_samples,
        "detail": detail_list,
    }


# ══════════════════════════════════════════════════════════════
#  核心公開 API
# ══════════════════════════════════════════════════════════════


def get_baseline(
    engine=None,
    samples: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """從 training_log.json 讀取當前 ACTIVE 版本的基線指標。

    基線數據包含 ACTIVE 版本的加權平均還原率及每條樣本的還原率。
    優先從 training_log.json 嘅最後一次訓練會話提取；
    若無數據則以 config.py 默認參數當作基線。

    Args:
        engine:  PTCFEngine 實例（可選）。用於回退計算基線。
        samples: 樣本列表（可選）。用於回退計算基線。

    Returns:
        dict: {
            "avg_recovery": float,       # ACTIVE 版本平均還原率 (%)
            "avg_r_t": float,            # ACTIVE 版本平均相位同步分
            "version": str,              # 版本號 (e.g. "v1.00")
            "sample_recoveries": dict,   # {sample_id: recovery_pct} 每條樣本基線
            "source": str,               # 數據來源 ("training_log" 或 "config_fallback")
        }

    Note:
        - 若 training_log 無足夠數據，返回零值基線並記錄警告。
        - sample_recoveries 用於「無嚴重曲解」檢查（每條 recovery >= 基線 * 0.5）。
    """
    log = _read_training_log()
    training_sessions = log.get("training_sessions", [])

    if training_sessions:
        # 使用最後一次訓練會話嘅最佳候選
        last_session = training_sessions[-1]
        top_candidates = last_session.get("top_candidates", [])
        if top_candidates:
            best = top_candidates[0]
            baseline = {
                "avg_recovery": best.get("avg_recovery", 0.0),
                "avg_r_t": best.get("avg_r_t", 0.0),
                "version": last_session.get("base_version", "unknown"),
                "sample_recoveries": {},
                "source": "training_log",
            }

            # 嘗試從候選文件嘅 detail 中提取每條樣本基線
            candidate_id = best.get("candidate_id")
            if candidate_id:
                cand_path = os.path.join(CANDIDATES_DIR, f"{candidate_id}.json")
                if os.path.exists(cand_path):
                    try:
                        with open(cand_path, 'r', encoding='utf-8') as f:
                            cand_data = json.load(f)
                        if "detail" in cand_data:
                            baseline["sample_recoveries"] = {
                                d["id"]: d["recovery_pct"]
                                for d in cand_data["detail"]
                            }
                    except (json.JSONDecodeError, OSError):
                        pass

            print(f"[auditor] 📊 基線: version={baseline['version']}, "
                  f"avg_recovery={baseline['avg_recovery']:.1f}%, "
                  f"avg_r_t={baseline['avg_r_t']:.3f}, "
                  f"samples_with_baseline={len(baseline['sample_recoveries'])}")
            return baseline

    # ── 回退：用當前配置跑一次所有樣本產生基線 ──
    if engine is not None and samples is not None:
        print("[auditor] ⚠️ training_log 無基線數據，用當前 ACTIVE 配置跑基線...")
        # 使用 engine 嘅當前參數（即 ACTIVE 版）跑所有樣本
        active_params = {}
        for attr in ['kappa_0', 'gamma_tau', 'threshold', 'D0', 'k_S',
                     'tail_boost_mid', 'tail_boost_end', 'position_weight']:
            if hasattr(engine, f'_config_{attr}'):
                active_params[attr] = getattr(engine, f'_config_{attr}')
            elif hasattr(engine.params, attr):
                active_params[attr] = getattr(engine.params, attr)

        result = _make_candidate_result(
            "_baseline_active", active_params, samples, engine
        )
        baseline = {
            "avg_recovery": result["avg_recovery"],
            "avg_r_t": result["avg_r_t"],
            "version": "active",
            "sample_recoveries": {
                d["id"]: d["recovery_pct"] for d in result["detail"]
            },
            "source": "config_fallback",
        }
        print(f"[auditor] 📊 基線 (回退): avg_recovery={baseline['avg_recovery']:.1f}%, "
              f"avg_r_t={baseline['avg_r_t']:.3f}")
        return baseline

    # ── 完全無數據：返回零值基線 ──
    print("[auditor] ⚠️ 無法確定基線（無 training_log 也無 engine/samples）")
    return {
        "avg_recovery": 0.0,
        "avg_r_t": 0.0,
        "version": "unknown",
        "sample_recoveries": {},
        "source": "none",
    }


def compare_with_baseline(
    candidate_result: Dict[str, Any],
    baseline: Dict[str, Any],
) -> Dict[str, Any]:
    """對比候選包結果與基線，判斷三項硬性指標。

    三項硬性指標（§二.3 Process Step 3）：
    1. 還原率提升 ≥ 2%
       CANDIDATE avg_recovery > ACTIVE avg_recovery * 1.02
    2. 無解碼崩潰
       所有樣本 run_smart_segmented 唔拋 Exception
    3. 無嚴重曲解
       每個樣本 recovery >= ACTIVE recovery * 0.5

    Args:
        candidate_result: audit_candidate() 返回嘅候選評估結果字典
        baseline:         get_baseline() 返回嘅基線字典

    Returns:
        dict: {
            "verdict": str,          # "FAIL" 或 "STAGING"
            "reason": str,           # 不合格原因（合格則為 ""）
            "checks": {
                "recovery_improvement": {"pass": bool, "detail": str},
                "no_crashes":          {"pass": bool, "detail": str},
                "no_severe_misinterpret": {"pass": bool, "detail": str},
            },
            "candidate_avg_recovery": float,
            "baseline_avg_recovery": float,
            "improvement_pct": float,
        }
    """
    candidate_avg = candidate_result.get("avg_recovery", 0.0)
    baseline_avg = baseline.get("avg_recovery", 0.0)

    # ── 檢查 1: 還原率提升 ≥ 2% ──
    required_threshold = baseline_avg * 1.02
    improvement_pct = candidate_avg - baseline_avg
    recovery_improvement_pass = candidate_avg > required_threshold
    recovery_detail = (
        f"候選 avg_recovery={candidate_avg:.2f}% "
        f"(需 > {baseline_avg:.2f}% × 1.02 = {required_threshold:.2f}%), "
        f"實際提升={improvement_pct:+.2f}%"
    )

    # ── 檢查 2: 無解碼崩潰 ──
    crash_count = candidate_result.get("crash_count", 0)
    crashed_samples = candidate_result.get("crashed_samples", [])
    no_crashes_pass = crash_count == 0
    if crashed_samples:
        crash_detail = (
            f"{crash_count} 個樣本崩潰: "
            + "; ".join(f"{s['id']}: {s.get('error','')}" for s in crashed_samples)
        )
    else:
        crash_detail = f"全部 {candidate_result.get('total_samples', 0)} 個樣本無崩潰"

    # ── 檢查 3: 無嚴重曲解 ──
    # 每條樣本 recovery >= ACTIVE recovery * 0.5
    base_sample_recs = baseline.get("sample_recoveries", {})
    severe_misinterpret_pass = True
    severe_issues = []
    for detail_entry in candidate_result.get("detail", []):
        sample_id = detail_entry.get("id", "unknown")
        candidate_rec = detail_entry.get("recovery_pct", 0.0)
        # 若該樣本崩潰，recovery 為 0 → 自動失敗
        if detail_entry.get("crashed", False):
            severe_issues.append(f"{sample_id}: 崩潰 (recovery=0%)")
            severe_misinterpret_pass = False
            continue

        base_rec = base_sample_recs.get(sample_id, 0.0)
        # 如果基線沒有該樣本的 recovery 數據，以 baseline avg_recovery 代替
        if base_rec == 0.0 and baseline_avg > 0:
            base_rec = baseline_avg
        threshold = base_rec * 0.5
        if candidate_rec < threshold:
            severe_issues.append(
                f"{sample_id}: recovery={candidate_rec:.1f}% < "
                f"基線×0.5 ({base_rec:.1f}% × 0.5 = {threshold:.1f}%)"
            )
            severe_misinterpret_pass = False

    if severe_issues:
        severe_detail = " | ".join(severe_issues)
    else:
        severe_detail = f"全部樣本 recovery >= 基線×0.5"

    # ── 綜合判定 ──
    checks = {
        "recovery_improvement": {
            "pass": recovery_improvement_pass,
            "detail": recovery_detail,
        },
        "no_crashes": {
            "pass": no_crashes_pass,
            "detail": crash_detail,
        },
        "no_severe_misinterpret": {
            "pass": severe_misinterpret_pass,
            "detail": severe_detail,
        },
    }

    all_pass = recovery_improvement_pass and no_crashes_pass and severe_misinterpret_pass

    # ── 構建原因 ──
    if all_pass:
        verdict = "STAGING"
        reason = ""
    else:
        verdict = "FAIL"
        fail_reasons = []
        if not recovery_improvement_pass:
            fail_reasons.append(
                f"還原率提升不足: {candidate_avg:.2f}% vs 閾值 {required_threshold:.2f}%"
            )
        if not no_crashes_pass:
            fail_reasons.append(f"解碼崩潰: {crash_count} 個樣本異常")
        if not severe_misinterpret_pass:
            fail_reasons.append(f"嚴重曲解: {len(severe_issues)} 個樣本")
        reason = "；".join(fail_reasons)

    return {
        "verdict": verdict,
        "reason": reason,
        "checks": checks,
        "candidate_avg_recovery": candidate_avg,
        "baseline_avg_recovery": baseline_avg,
        "improvement_pct": round(improvement_pct, 2),
    }


def audit_candidate(
    candidate_path: str,
    engine,
    samples: Optional[List[Dict[str, Any]]] = None,
    baseline: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """審計單個候選參數包。

    流程（§二.3 Process）：
    1. 載入候選參數
    2. 用候選參數重建引擎並跑全部樣本
    3. 取得 ACTIVE 版本基線
    4. 對比三項指標（compare_with_baseline）
    5. 寫入 audit_trail.json
    6. 移動候選包到 candidates/pass/ 或 candidates/fail/

    Args:
        candidate_path: 候選包檔案路徑
        engine:         PTCFEngine 實例（用於獲取 ACTIVE 基線計算能力）
        samples:        樣本列表（可選，為 None 時自動載入）
        baseline:       基線字典（可選，為 None 時自動 get_baseline）

    Returns:
        dict: {
            "candidate_id": str,
            "verdict": str,         # "STAGING" 或 "FAIL"
            "reason": str,          # 不合格原因
            "avg_recovery": float,
            "baseline_avg_recovery": float,
            "improvement_pct": float,
            "checks": dict,
            "timestamp": str,
        }
    """
    # ── Step 1: 載入候選包 ──
    if not os.path.exists(candidate_path):
        raise FileNotFoundError(f"候選包唔存在: {candidate_path}")

    with open(candidate_path, 'r', encoding='utf-8') as f:
        candidate_data = json.load(f)

    candidate_id = candidate_data.get("candidate_id", os.path.basename(candidate_path))
    candidate_params = candidate_data.get("params", {})
    print(f"\n{'=' * 60}")
    print(f"[auditor] 🔍 審計開始: {candidate_id}")
    print(f"[auditor]    參數: {candidate_params}")
    print(f"{'=' * 60}")

    # ── Step 2: 載入樣本 ──
    if samples is None:
        samples = _load_all_samples()
    if not samples:
        print("[auditor] ❌ 無樣本可供審計")
        return {
            "candidate_id": candidate_id,
            "verdict": "FAIL",
            "reason": "無樣本可供審計",
            "avg_recovery": 0.0,
            "baseline_avg_recovery": 0.0,
            "improvement_pct": 0.0,
            "checks": {},
            "timestamp": datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S'),
        }

    print(f"[auditor]    樣本數: {len(samples)}")

    # ── Step 3: 用候選參數跑引擎 ──
    # 用全新引擎，應用候選參數
    from config import PTCFConfig
    from main import PTCFEngine

    fresh_engine = PTCFEngine()
    fresh_cfg = PTCFConfig.load()
    fresh_cfg.apply(fresh_engine)
    _apply_params_to_engine(fresh_engine, candidate_params)

    candidate_result = _make_candidate_result(
        candidate_id, candidate_params, samples, fresh_engine
    )
    print(f"[auditor]    候選跑分: avg_recovery={candidate_result['avg_recovery']:.1f}%, "
          f"avg_r_t={candidate_result['avg_r_t']:.3f}, "
          f"crashes={candidate_result['crash_count']}")

    # ── Step 4: 取得基線並對比 ──
    if baseline is None:
        baseline = get_baseline(engine, samples)

    comparison = compare_with_baseline(candidate_result, baseline)

    # ── Step 5: 構建審計記錄 ──
    audit_entry = {
        "candidate_id": candidate_id,
        "candidate_path": os.path.abspath(candidate_path),
        "verdict": comparison["verdict"],
        "reason": comparison["reason"],
        "avg_recovery": candidate_result["avg_recovery"],
        "baseline_avg_recovery": baseline["avg_recovery"],
        "improvement_pct": comparison["improvement_pct"],
        "checks": comparison["checks"],
        "params": candidate_params,
        "total_samples": len(samples),
        "crash_count": candidate_result["crash_count"],
        "timestamp": datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S'),
        "baseline_version": baseline.get("version", "unknown"),
    }

    # ── Step 6: 寫入 audit_trail.json ──
    _write_audit_trail(audit_entry)

    # ── Step 7: 移動候選包到 pass/ 或 fail/ ──
    verdict = comparison["verdict"]
    if verdict == "STAGING":
        target_dir = os.path.join(CANDIDATES_DIR, "pass")
    else:
        target_dir = os.path.join(CANDIDATES_DIR, "fail")

    os.makedirs(target_dir, exist_ok=True)
    target_path = os.path.join(target_dir, os.path.basename(candidate_path))

    # 如果目標路徑已存在，先刪除
    if os.path.exists(target_path):
        os.remove(target_path)
    shutil.move(candidate_path, target_path)

    summary_line = (
        f"[auditor] {'✅' if verdict == 'STAGING' else '❌'} "
        f"{candidate_id} → {verdict}"
    )
    if comparison["reason"]:
        summary_line += f" ({comparison['reason']})"
    summary_line += f" 已移至 {os.path.relpath(target_dir, BASE_DIR)}/"
    print(summary_line)
    print(f"{'=' * 60}\n")

    return {
        "candidate_id": candidate_id,
        "verdict": verdict,
        "reason": comparison["reason"],
        "avg_recovery": candidate_result["avg_recovery"],
        "baseline_avg_recovery": baseline["avg_recovery"],
        "improvement_pct": comparison["improvement_pct"],
        "checks": comparison["checks"],
        "timestamp": audit_entry["timestamp"],
    }


def audit_new_candidates(
    engine=None,
    samples: Optional[List[Dict[str, Any]]] = None,
    baseline: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """掃描 candidates/ 中未審計嘅候選包，自動審計。

    過濾邏輯：
    - 只處理 candidates/*.json（排除 pass/ fail/ 子目錄）
    - 已審計過（audit_trail.json 有記錄）嘅跳過
    - 無 detail 字段（測試用檔案）但係合法候選包亦接受

    Args:
        engine:   PTCFEngine 實例（可選）
        samples:  樣本列表（可選）
        baseline: 基線字典（可選）

    Returns:
        List[Dict]: 每條審計結果
    """
    import glob

    # 已審計嘅候選 ID 集合
    audit_trail = _read_audit_trail()
    audited_ids = {entry.get("candidate_id") for entry in audit_trail}

    # 掃描 candidates/ 根目錄下嘅 JSON（唔掃子目錄）
    candidate_files = sorted(glob.glob(os.path.join(CANDIDATES_DIR, "candidate_*.json")))

    # 過濾已審計
    unaudited = []
    for fpath in candidate_files:
        try:
            with open(fpath, 'r', encoding='utf-8') as f:
                data = json.load(f)
            cid = data.get("candidate_id", os.path.basename(fpath))
            if cid not in audited_ids:
                unaudited.append(fpath)
        except (json.JSONDecodeError, OSError):
            pass

    if not unaudited:
        print(f"[auditor] ✅ 無未審計嘅候選包 (共 {len(candidate_files)} 個已全部審計)")
        return []

    print(f"[auditor] 🔍 發現 {len(unaudited)} 個未審計候選包，開始批量審計...")

    # 若 engine 為 None，自動創建
    if engine is None:
        from config import PTCFConfig
        from main import PTCFEngine
        cfg = PTCFConfig.load()
        engine = PTCFEngine()
        cfg.apply(engine)

    # 載入樣本
    if samples is None:
        samples = _load_all_samples()

    # 取得基線
    if baseline is None:
        baseline = get_baseline(engine, samples)

    results = []
    for fpath in unaudited:
        try:
            result = audit_candidate(fpath, engine, samples, baseline)
            results.append(result)
        except Exception as e:
            print(f"[auditor] ❌ 審計失敗 {fpath}: {e}")
            results.append({
                "candidate_id": os.path.basename(fpath),
                "verdict": "FAIL",
                "reason": f"審計異常: {e}",
            })

    # 統計
    staging_count = sum(1 for r in results if r.get("verdict") == "STAGING")
    fail_count = sum(1 for r in results if r.get("verdict") == "FAIL")
    print(f"[auditor] 📊 批量審計完成: {staging_count} 合格, {fail_count} 不合格")

    return results


def audit_loop(
    engine=None,
    check_interval_seconds: int = 60,
) -> None:
    """常駐監控 candidates/，新包入庫自動審計。

    每 check_interval_seconds 秒掃描一次 candidates/，
    發現未審計嘅候選包即自動執行 audit_new_candidates()。

    支援停止條件：按 Ctrl+C 優雅終止。

    Args:
        engine:                PTCFEngine 實例（可選）
        check_interval_seconds: 監控間隔（秒），默認 60 秒
    """
    # 初始載入 engine 與樣本
    if engine is None:
        from config import PTCFConfig
        from main import PTCFEngine
        cfg = PTCFConfig.load()
        engine = PTCFEngine()
        cfg.apply(engine)

    # 預載樣本和基線
    samples = _load_all_samples()
    baseline = get_baseline(engine, samples)

    # 初始化已審計集合
    audit_trail = _read_audit_trail()
    audited_ids = {entry.get("candidate_id") for entry in audit_trail}

    print(f"\n{'#' * 60}")
    print(f"[auditor] 🚀 審計Agent常駐監控啟動")
    print(f"[auditor]    監控目錄: {CANDIDATES_DIR}")
    print(f"[auditor]    檢查間隔: {check_interval_seconds}秒")
    print(f"[auditor]    已審計: {len(audited_ids)} 個候選包")
    print(f"[auditor]    按 Ctrl+C 優雅停止")
    print(f"{'#' * 60}\n")

    try:
        while True:
            import glob

            # 掃描 candidates/ 根目錄下嘅 JSON
            candidate_files = sorted(
                glob.glob(os.path.join(CANDIDATES_DIR, "candidate_*.json"))
            )

            # 找出未審計嘅
            new_candidates = []
            for fpath in candidate_files:
                try:
                    with open(fpath, 'r', encoding='utf-8') as f:
                        data = json.load(f)
                    cid = data.get("candidate_id", os.path.basename(fpath))
                    if cid not in audited_ids:
                        new_candidates.append(fpath)
                except (json.JSONDecodeError, OSError):
                    pass

            if new_candidates:
                print(f"[auditor] 🔔 發現 {len(new_candidates)} 個新候選包")
                results = []
                for fpath in new_candidates:
                    try:
                        result = audit_candidate(fpath, engine, samples, baseline)
                        results.append(result)
                        audited_ids.add(result.get("candidate_id", ""))
                    except Exception as e:
                        print(f"[auditor] ❌ 審計失敗 {fpath}: {e}")

                staging_count = sum(1 for r in results if r.get("verdict") == "STAGING")
                fail_count = sum(1 for r in results if r.get("verdict") == "FAIL")
                print(f"[auditor] 📊 本輪審計: {staging_count} 合格, {fail_count} 不合格\n")
            else:
                # 安靜等待，唔輸出
                pass

            time.sleep(check_interval_seconds)

    except KeyboardInterrupt:
        print(f"\n[auditor] 🛑 審計Agent已優雅停止")
    except Exception as e:
        print(f"\n[auditor] ❌ 審計Agent異常終止: {e}")
        raise


# ══════════════════════════════════════════════════════════════
#  CLI 入口
# ══════════════════════════════════════════════════════════════

if __name__ == '__main__':
    import sys

    if len(sys.argv) > 1 and sys.argv[1] == '--once':
        # 單次審計所有未審計候選包
        from config import PTCFConfig
        from main import PTCFEngine
        cfg = PTCFConfig.load()
        e = PTCFEngine()
        cfg.apply(e)
        audit_new_candidates(engine=e)

    elif len(sys.argv) > 1 and sys.argv[1] == '--candidate':
        # 審計指定候選包
        if len(sys.argv) < 3:
            print("[auditor] 用法: python auditor.py --candidate <path>")
            sys.exit(1)
        candidate_path = sys.argv[2]
        if not os.path.exists(candidate_path):
            print(f"[auditor] ❌ 檔案唔存在: {candidate_path}")
            sys.exit(1)
        from config import PTCFConfig
        from main import PTCFEngine
        cfg = PTCFConfig.load()
        e = PTCFEngine()
        cfg.apply(e)
        result = audit_candidate(candidate_path, e)
        print(json.dumps(result, ensure_ascii=False, indent=2))

    elif len(sys.argv) > 1 and sys.argv[1] == '--loop':
        # 常駐循環模式
        interval = int(sys.argv[2]) if len(sys.argv) > 2 else 60
        from config import PTCFConfig
        from main import PTCFEngine
        cfg = PTCFConfig.load()
        e = PTCFEngine()
        cfg.apply(e)
        audit_loop(engine=e, check_interval_seconds=interval)

    elif len(sys.argv) > 1 and sys.argv[1] == '--baseline':
        # 顯示當前基線
        from config import PTCFConfig
        from main import PTCFEngine
        cfg = PTCFConfig.load()
        e = PTCFEngine()
        cfg.apply(e)
        samples = _load_all_samples()
        b = get_baseline(e, samples)
        print(json.dumps({
            "avg_recovery": b["avg_recovery"],
            "avg_r_t": b["avg_r_t"],
            "version": b["version"],
            "source": b["source"],
            "sample_count": len(b.get("sample_recoveries", {})),
        }, ensure_ascii=False, indent=2))

    else:
        print("PTCF 審計Agent — P3")
        print("=" * 40)
        print("用法:")
        print("  python auditor.py --once                 審計所有未審計候選包")
        print("  python auditor.py --candidate <path>     審計指定候選包")
        print("  python auditor.py --loop [interval]      常駐監控 (interval秒, 默認60)")
        print("  python auditor.py --baseline             顯示當前基線")
        print()
        print("API:")
        print("  from auditor import audit_candidate, get_baseline,")
        print("      compare_with_baseline, audit_new_candidates, audit_loop")
