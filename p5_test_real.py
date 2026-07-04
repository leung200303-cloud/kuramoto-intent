#!/usr/bin/env python3
"""
P5 Real Dry-Run Test — 用真 PTCFEngine 執行關鍵測試
=====================================================
對比 p5_test_mock.py（MockEngine ~39s），此版本使用真引擎。
每組 PTCF call ~30-60s，所以只測試 3 項最關鍵項目，
使用精簡 grid（2 combos）避免 timeout。

模式: Dry-Run（只測試骨架通暢，不追求 full coverage）
Timeout: 600s
"""
import os, sys, json, time, datetime, shutil, glob, traceback, contextlib

# ── PTCF Verbose Output Suppression ────────────────────────
@contextlib.contextmanager
def suppress_ptcf_stdout():
    """Redirect PTCF/internal stdout to devnull to avoid flooding test output.
    Only suppresses prints from PTCF engine modules, not the test itself."""
    save_stdout = sys.stdout
    devnull = open(os.devnull, 'w')
    try:
        sys.stdout = devnull
        yield
    finally:
        sys.stdout = save_stdout
        devnull.close()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

CANDIDATES_DIR = os.path.join(BASE_DIR, 'candidates')
SAMPLES_DIR = os.path.join(BASE_DIR, 'training_samples')
VERSIONS_DIR = os.path.join(BASE_DIR, 'versions')
TRAINING_LOG_PATH = os.path.join(BASE_DIR, 'training_log.json')
AUDIT_TRAIL_PATH = os.path.join(BASE_DIR, 'audit_trail.json')
CHANGE_LOG_PATH = os.path.join(BASE_DIR, 'change_log.md')
TRACEABILITY_PATH = os.path.join(BASE_DIR, 'traceability.md')

# ── 真引擎工廠 ──────────────────────────────────────────
def create_real_engine():
    """建立一個真正嘅 PTCFEngine，載入 config 並 apply。"""
    from config import PTCFConfig
    from main import PTCFEngine
    cfg = PTCFConfig.load()
    engine = PTCFEngine()
    cfg.apply(engine)
    return engine

# ── 精簡參數 Grid（2 combos = kappa_0 × gamma_tau） ─────
QUICK_GRID = {
    "kappa_0":   [7.0, 7.5],
    "gamma_tau": [0.3],
}

# ── Test Results ──────────────────────────────────────────
results = {
    "test_name": "P5 Real Engine Dry-Run Test Report",
    "project": "E:/hermes-visual-demo/ 自動煉製工廠 v1.0",
    "timestamp": datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S'),
    "summary": {"pass": 0, "fail": 0, "total": 0},
    "sections": [],
}

def report(pass_or_fail, item, detail=""):
    status = "PASS" if pass_or_fail else "FAIL"
    results["summary"]["total"] += 1
    if pass_or_fail: results["summary"]["pass"] += 1
    else: results["summary"]["fail"] += 1
    print(f"  [{'OK' if pass_or_fail else 'XX'}] {status} | {item}")
    if detail: print(f"         {detail}")
    return {"item": item, "status": status, "detail": detail}

def section(title):
    print(f"\n{'='*70}\n  [P5-REAL] {title}\n{'='*70}")
    sec = {"title": title, "tests": []}
    results["sections"].append(sec)
    return sec

def json_validate(data, label="data"):
    try: json.dumps(data, ensure_ascii=False); return True
    except: return False

# ══════════════════════════════════════════════════════════
#  Test 1: Stability (1 cycle — collect→train→audit→package)
# ══════════════════════════════════════════════════════════
def test_stability_cycle():
    sec = section("1. Stability — 1 real cycle (collect→train→audit→package)")
    from collector import run_standard_tests
    from trainer import run_training
    from auditor import audit_new_candidates, get_baseline, _load_all_samples
    from packager import load_qualified_candidate

    start = time.time()
    print(f"\n  [Cycle] REAL CYCLE 1/1")
    try:
        # ── Step 1: Collect ──
        print("    Phase: Collecting 5 standard samples...")
        eng_collect = create_real_engine()
        samples = run_standard_tests(eng_collect)
        r = report(len(samples) >= 5, "1a. Collection produced >=5 samples",
                   f"Got: {len(samples)}")
        sec["tests"].append(r)

        # ── Step 2: Train ──
        print("    Phase: Training with 2-grid combos...")
        with suppress_ptcf_stdout():
            eng_train = create_real_engine()
            tr = run_training(engine=eng_train, samples=samples,
                              params_grid=QUICK_GRID)
        has_candidates = len(tr.get("top_candidates", [])) > 0
        r = report(has_candidates, "1b. Training produced candidates",
                   f"Top candidates: {len(tr.get('top_candidates',[]))}")
        sec["tests"].append(r)

        # ── Step 3: Audit ──
        print("    Phase: Auditing candidates...")
        with suppress_ptcf_stdout():
            eng_audit = create_real_engine()
            all_samp = _load_all_samples()
            bl = get_baseline(engine=eng_audit, samples=all_samp)
            ar = audit_new_candidates(engine=eng_audit, samples=all_samp,
                                      baseline=bl)
        total_audited = len(ar)
        r = report(total_audited >= 0, "1c. Audit completed",
                   f"Results: {total_audited} items")
        sec["tests"].append(r)

        # ── Step 4: Package ──
        print("    Phase: Checking staged candidates...")
        staging = load_qualified_candidate()
        r = report(isinstance(staging, list), "1d. load_qualified_candidate returns list",
                   f"Staging count: {len(staging)}")
        sec["tests"].append(r)

        elapsed = time.time() - start
        r = report(elapsed < 600, "1e. Full cycle within 600s",
                   f"Time: {elapsed:.1f}s")
        sec["tests"].append(r)

    except Exception as e:
        elapsed = time.time() - start
        r = report(False, "1f. Cycle crashed",
                   f"Error: {e} at {elapsed:.1f}s")
        traceback.print_exc()
        sec["tests"].append(r)

# ══════════════════════════════════════════════════════════
#  Test 2: Collection (5 samples + recovery logging)
# ══════════════════════════════════════════════════════════
def test_collector():
    sec = section("2. Collection Test — 5 real samples")
    from collector import run_standard_tests

    with suppress_ptcf_stdout():
        engine = create_real_engine()
        samples = run_standard_tests(engine)

    r = report(len(samples) == 5, "2a. Exactly 5 samples",
               f"Got: {len(samples)}")
    sec["tests"].append(r)

    all_keys = all(k in s for k in ["id", "input", "output", "recovery_pct",
                                     "level_tag"] for s in samples)
    r = report(all_keys, "2b. All have required fields (id/input/output/recovery_pct/level_tag)")
    sec["tests"].append(r)

    valid = all(s["level_tag"] in ["优质", "边界", "困难"] for s in samples)
    r = report(valid, "2c. level_tag classified correctly",
               f"Tags: {[s['level_tag'] for s in samples]}")
    sec["tests"].append(r)

    valid_rec = all(0 <= s["recovery_pct"] <= 100 for s in samples)
    r = report(valid_rec, "2d. recovery_pct in [0, 100]",
               f"Values: {[round(s['recovery_pct'],1) for s in samples]}")
    sec["tests"].append(r)

    r = report(json_validate(samples), "2e. JSON serializable")
    sec["tests"].append(r)

    # Check files on disk
    saved = sum(len(glob.glob(os.path.join(SAMPLES_DIR, lv, "*.json")))
                for lv in ["优质", "边界", "困难"])
    r = report(saved >= 5, "2f. Samples saved to disk",
               f"Total on disk: {saved}")
    sec["tests"].append(r)

    # Log recovery details for dry-run analysis
    print(f"\n  ── Collection Recovery Details ──")
    for s in samples:
        print(f"    {s['id']:25s}  tag={s['level_tag']:4s}  "
              f"rec={s['recovery_pct']:5.1f}%  "
              f"conf={s.get('confidence',0):.3f}")
    print(f"  ────────────────────────────────\n")

# ══════════════════════════════════════════════════════════
#  Test 3: Training (2 grid combos, check candidate structure)
# ══════════════════════════════════════════════════════════
def test_trainer():
    sec = section("3. Training Test — 2 grid combos, candidate package structure")
    from trainer import run_training

    with suppress_ptcf_stdout():
        engine = create_real_engine()
        result = run_training(engine=engine, params_grid=QUICK_GRID)

    has_err = "error" in result
    r = report(not has_err, "3a. run_training completed without error",
               f"error={result.get('error','None')}")
    sec["tests"].append(r)
    if has_err:
        print(f"  TRAINING ERROR: {result.get('error')}")
        return result

    has_sid = bool(result.get("session_id"))
    r = report(has_sid, "3b. Has session_id",
               f"id={result.get('session_id')}")
    sec["tests"].append(r)

    cands = result.get("top_candidates", [])
    r = report(len(cands) >= 1, "3c. At least 1 candidate",
               f"Got: {len(cands)}")
    sec["tests"].append(r)

    cf = glob.glob(os.path.join(CANDIDATES_DIR, "candidate_*.json"))
    r = report(len(cf) >= 1, "3d. candidates/ directory has JSON files",
               f"Files: {cf}")
    sec["tests"].append(r)

    if cands:
        req = ["candidate_id", "params", "avg_recovery", "avg_r_t",
               "weighted_score"]
        valid = all(k in cands[0] for k in req)
        r = report(valid, "3e. Top candidate has all required fields",
                   f"Top1: {cands[0].get('candidate_id')} "
                   f"score={cands[0].get('weighted_score','N/A')}")
    else:
        r = report(False, "3e. No candidates to inspect")
    sec["tests"].append(r)

    r = report(json_validate(result), "3f. JSON serializable")
    sec["tests"].append(r)

    if cands:
        present_params = list(cands[0].get("params", {}).keys())
        # 每個 gridded 嘅參數都應該存在候選包入面
        gridded = list(QUICK_GRID.keys())
        has_gridded = all(p in present_params for p in gridded)
        r = report(has_gridded, "3g. Gridded params present in candidate",
                   f"Expected: {gridded}, Got: {present_params}")
    else:
        r = report(False, "3g. No candidates for params check")
    sec["tests"].append(r)

    # Log candidate details
    print(f"\n  ── Training Candidates ──")
    for i, c in enumerate(cands):
        print(f"    #{i+1}: {c.get('candidate_id','')}  "
              f"rec={c.get('avg_recovery','?'):>5}%  "
              f"score={c.get('weighted_score','?')}")
    print(f"  ─────────────────────────\n")

# ══════════════════════════════════════════════════════════
#  Main
# ══════════════════════════════════════════════════════════
def generate_report():
    now = datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S')
    rp = os.path.join(BASE_DIR, "p5_test_real_report.md")
    s = results["summary"]
    total_status = "ALL PASS" if s["fail"] == 0 else f"{s['fail']} FAILURES"
    lines = [
        "# P5 Real Engine Dry-Run Test Report",
        "",
        f"**Project**: {results['project']}",
        f"**Timestamp**: {now}",
        f"**Mode**: Real PTCF Engine (Dry-Run, ~5-10min runtime)",
        f"**Status**: {total_status}",
        f"**Totals**: {s['total']} tests | PASS={s['pass']} | FAIL={s['fail']}",
        "", "---", "",
    ]
    for sec in results["sections"]:
        lines.append(f"## {sec['title']}")
        lines.append("")
        for t in sec["tests"]:
            sym = "OK" if t["status"] == "PASS" else "XX"
            lines.append(f"- [{sym}] {t['status']} {t['item']}")
            if t.get("detail"):
                lines.append(f"  - {t['detail']}")
        lines.append("")
    lines.append("---")
    lines.append(f"*Report: {now} | Real PTCFEngine Dry-Run*")
    with open(rp, 'w', encoding='utf-8') as f:
        f.write("\n".join(lines))
    print(f"\n[DONE] Report: {rp}")

def main():
    # Import all modules up front to catch import errors early
    import collector, trainer, auditor, packager

    results["timestamp"] = datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S')
    print(f"\n{'#'*70}")
    print(f"#  P5 Real Engine Dry-Run Test (real PTCF engine)")
    print(f"#  Grid: {QUICK_GRID}")
    print(f"#  Expected runtime: ~5-10 min (600s timeout)")
    print(f"{'#'*70}\n")

    # ── 只跑 3 項關鍵測試 ──
    test_collector()
    test_trainer()
    test_stability_cycle()

    s = results["summary"]
    print(f"\n{'='*70}")
    print(f"  SUMMARY: {s['total']} total | PASS={s['pass']} | FAIL={s['fail']}")
    print(f"{'='*70}")
    generate_report()

    return s["fail"] == 0

if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
