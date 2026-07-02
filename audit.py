#!/usr/bin/env python3
"""
ESP32 Agent · 定期審計引擎
============================
Usage:
  python audit.py              # 日常輕檢查 (CLI)
  python audit.py --deep       # 深度審計
  python audit.py --json       # JSON 輸出 (API 用)
"""
import os, json, time, sys, py_compile
from pathlib import Path
from datetime import datetime, timedelta
from collections import Counter

ROOT = Path(__file__).parent
LOG_FILE = ROOT / "workflow_log.txt"
AUDIT_LOG = ROOT / "security_audit.log"
REPORT_FILE = ROOT / "audit_report.json"
BASELINE_FILE = ROOT / ".audit_baseline.json"

PASS = FAIL = SKIP = 0
_JSON = []  # Structured results for --json output


def header(title):
    print(f"\n{'='*55}\n  {title}\n{'='*55}")


def check(msg, ok, detail=""):
    global PASS, FAIL, SKIP
    _JSON.append({"name": msg, "ok": ok, "detail": detail})
    if ok is None:
        SKIP += 1; print(f"  ⏭️  {msg}")
    elif ok:
        PASS += 1; print(f"  ✅ {msg}" + (f" — {detail}" if detail else ""))
    else:
        FAIL += 1; print(f"  ❌ {msg}" + (f" — {detail}" if detail else ""))


# ═══════════════════════════════════════════
# PHASE 1: 代碼掃描
# ═══════════════════════════════════════════
def scan_code():
    header("🔍 Phase 1: 代碼掃描")
    for f in ["esp32_agent.py", "workflow_esp32_agent.py",
               "app-shell.html", "esp32-workflow-builder.html", "mobile.html"]:
        p = ROOT / f
        check(f"檔案存在: {f}", p.exists(),
              f"{p.stat().st_size//1024}KB" if p.exists() else "缺失")
    for py_file in sorted(ROOT.glob("*.py")):
        if py_file.name.startswith("_"): continue
        try:
            py_compile.compile(str(py_file), doraise=True)
            check(f"語法正確: {py_file.name}", True)
        except py_compile.PyCompileError as e:
            check(f"語法錯誤: {py_file.name}", False, str(e)[:60])
    for html_file in sorted(ROOT.glob("*.html")):
        c = html_file.read_text(encoding="utf-8", errors="replace")
        sc, cc = c.count("<script>"), c.count("</script>")
        check(f"Script 配對: {html_file.name}", sc == cc, f"{sc}開/{cc}關")
    check("架構文檔: architecture.md", (ROOT/"docs/architecture.md").exists())
    check("架構文檔: icon-recognition.md", (ROOT/"docs/icon-recognition.md").exists())


# ═══════════════════════════════════════════
# PHASE 2: 日誌分析
# ═══════════════════════════════════════════
def analyze_logs():
    header("📊 Phase 2: 日誌分析")
    if LOG_FILE.exists():
        text = LOG_FILE.read_text(encoding="utf-8")
        lines = text.strip().split("\n")
        ok_c = text.count("✅"); err_c = text.count("❌")
        rate = f"{round(ok_c/(ok_c+err_c)*100)}%" if (ok_c+err_c) else "N/A"
        check("執行日誌存在", True, f"{len(lines)} 行")
        check("✅ 成功率", ok_c > 0 or err_c == 0, rate)
        check("🧠 Brain 調用", True, f"{text.count('BRAIN')//2} 次")
        check("👁️ Vision 調用", True, f"{text.count('VISION')//2} 次")
        check("🖱️ Action 執行", True, f"{text.count('ACTION')//2} 次")
        recent_errs = [l for l in lines[-50:] if "❌" in l or "ERR" in l or "失敗" in l]
        check("近期錯誤率", len(recent_errs) < 5, f"{len(recent_errs)} 條 (最近50行)")
    else:
        check("執行日誌", None, "尚未產生")

    if AUDIT_LOG.exists():
        al = AUDIT_LOG.read_text(encoding="utf-8").strip().split("\n")
        check("安全審計日誌", True, f"{len(al)} 條記錄")
        for ip, cnt in Counter(
            l.split(" | ")[1].strip() for l in al if " | " in l
        ).most_common(3):
            check(f"  IP: {ip}", cnt < 100, f"{cnt} 次請求")
    else:
        check("安全審計日誌", None, "尚未產生")


# ═══════════════════════════════════════════
# PHASE 3: 版本基線對照
# ═══════════════════════════════════════════
def baseline_check():
    header("📦 Phase 3: 版本基線對照")
    current = {"files": {}, "time": datetime.now().isoformat()}
    for f in list(ROOT.glob("*.py")) + list(ROOT.glob("*.html")):
        if f.name.startswith("_"): continue
        current["files"][f.name] = f.stat().st_size

    if BASELINE_FILE.exists():
        bl = json.loads(BASELINE_FILE.read_text())
        changed = [n for n, s in current["files"].items()
                    if n in bl["files"] and bl["files"][n] != s]
        new_files = [n for n in current["files"] if n not in bl["files"]]
        deleted = [n for n in bl["files"] if n not in current["files"]]
        total_chg = len(changed) + len(new_files) + len(deleted)
        check("基線對照", total_chg < 5, f"變更:{len(changed)} 新增:{len(new_files)} 刪除:{len(deleted)}")
        for f in changed:
            d = current["files"][f] - bl["files"][f]
            print(f"    📝 {f}: {d:+d} bytes")
        for f in new_files: print(f"    🆕 {f}")
        for f in deleted: print(f"    ❌ {f} (已刪除)")
    else:
        check("基線", None, "首次運行 → 自動建立")
        BASELINE_FILE.write_text(json.dumps(current, indent=2, ensure_ascii=False))
        print(f"    📦 基線已儲存: {BASELINE_FILE}")


# ═══════════════════════════════════════════
# PHASE 4: 跨模塊一致性檢查
# ═══════════════════════════════════════════
def check_cross_module():
    """跨模塊一致性檢查。

    1. Git HEAD~1 vs HEAD 改動檔案對比
    2. pyserial 環境一致性（.venv vs system）
    3. 雙模型分支隔離檢查（cloud code vs local code 互相污染）

    Returns:
        dict with keys: git_changes, pyserial_consistency, model_isolation
    """
    header("🔗 Phase 4: 跨模塊一致性檢查")

    result = {
        "git_changes": {"count": 0, "files": [], "status": "ok"},
        "pyserial_consistency": {"status": "ok", "detail": ""},
        "model_isolation": {"status": "ok", "violations": [], "detail": ""},
    }

    # ── 1. Git HEAD~1 vs HEAD 比較 ──────────────────────────
    import subprocess as _sp
    from subprocess import check_output, CalledProcessError
    print("\n  [4a] Git HEAD~1 vs HEAD 改動檔案對比")

    git_dir = ROOT  # 假設 git repo 喺 project root
    changed_files = []
    try:
        output = check_output(
            ["git", "diff", "--name-only", "HEAD~1", "HEAD"],
            cwd=str(git_dir), stderr=_sp.STDOUT, timeout=10,
        ).decode("utf-8", errors="replace").strip()
        if output:
            changed_files = [f.strip() for f in output.split("\n") if f.strip()]
            result["git_changes"]["count"] = len(changed_files)
            result["git_changes"]["files"] = changed_files
            for cf in changed_files:
                print(f"    📝 {cf}")
            check(f"Git HEAD~1→HEAD 改動檔案", True, f"{len(changed_files)} 個檔案")
        else:
            check(f"Git HEAD~1→HEAD 無改動", True, "HEAD 與 HEAD~1 相同")
    except CalledProcessError as e:
        # Maybe no HEAD~1 (single commit) or not a git repo
        err_msg = e.output.decode() if e.output else str(e)
        if "ambiguous argument" in err_msg or "bad revision" in err_msg:
            check(f"Git HEAD~1 比較", None, "只有一個 commit 或 git repo 異常")
            result["git_changes"]["status"] = "skip"
        else:
            check(f"Git HEAD~1 比較", False, err_msg[:60])
            result["git_changes"]["status"] = "error"
    except FileNotFoundError:
        check(f"Git HEAD~1 比較", None, "git 未安裝或不在 PATH")
        result["git_changes"]["status"] = "skip"

    # ── 2. pyserial 環境一致性 ──────────────────────────────
    print("\n  [4b] pyserial 環境一致性檢查")
    try:
        import serial as _sys_ser
        _sys_ver = getattr(_sys_ser, "__version__", "unknown")
    except ImportError:
        _sys_ser = None
        _sys_ver = None

    # Check .venv if it exists
    venv_dirs = list(ROOT.glob(".venv")) + list(ROOT.glob("venv")) + list(ROOT.glob("env"))
    _venv_ser = None
    _venv_ver = None
    if venv_dirs:
        venv_python = venv_dirs[0] / "Scripts" / "python.exe"
        if venv_python.exists():
            try:
                _out = check_output(
                    [str(venv_python), "-c", "import serial; print(serial.__version__)"],
                    timeout=10, stderr=_sp.STDOUT,
                ).decode().strip()
                _venv_ver = _out
                _venv_ser = True
            except (CalledProcessError, FileNotFoundError, OSError):
                _venv_ser = False

    if _venv_ser is None:
        # No venv found — check system Python
        check(f"pyserial 環境一致性", None, "未發現 .venv，檢查 system Python")
        if _sys_ser:
            check(f"system pyserial 可用", True, f"version {_sys_ver}")
        else:
            check(f"system pyserial 可用", False, "連 system Python 都冇 pyserial")
        result["pyserial_consistency"]["detail"] = f"system_only:ver={_sys_ver}"
    elif _venv_ser and _sys_ser:
        if _venv_ver == _sys_ver:
            check(f"pyserial 環境一致性", True,
                  f".venv={_venv_ver} 與 system={_sys_ver} 一致")
            result["pyserial_consistency"]["detail"] = f"一致 .venv={_venv_ver} system={_sys_ver}"
        else:
            check(f"pyserial 環境一致性", False,
                  f".venv={_venv_ver} ≠ system={_sys_ver}！版本不一致")
            result["pyserial_consistency"]["status"] = "mismatch"
            result["pyserial_consistency"]["detail"] = f"不匹配 .venv={_venv_ver} system={_sys_ver}"
    elif _venv_ser and not _sys_ser:
        check(f"pyserial 環境一致性", True,
              f"僅 .venv 有 pyserial (ver={_venv_ver})，system 未安裝（可接受）")
        result["pyserial_consistency"]["detail"] = f"venv_only:ver={_venv_ver}"
    else:
        check(f"pyserial 環境一致性", False,
              ".venv 冇 pyserial 但 system 有！建議 venv 內 pip install")
        result["pyserial_consistency"]["status"] = "mismatch"
        result["pyserial_consistency"]["detail"] = "venv_missing"

    # ── 3. 雙模型分支隔離檢查 ──────────────────────────────
    print("\n  [4c] 雙模型分支隔離檢查（cloud ↔ local 互相污染）")
    violations = []

    # 3a. 檢查 model_router.py 嘅 mode 常數定義是否正確隔離
    model_router_path = ROOT / "model_router.py"
    if model_router_path.exists():
        mr_text = model_router_path.read_text(encoding="utf-8")
        # Cloud 代碼應該只喺 MODE_CLOUD 分支執行
        cloud_refs = mr_text.count("DEEPSEEK_API_URL") + mr_text.count("_call_deepseek")
        local_refs = mr_text.count("LOCAL_BASE_URL") + mr_text.count("_call_local")
        cloud_in_local = "DEEPSEEK" in mr_text.split("def _call_local")[1][:500] if "def _call_local" in mr_text else False
        local_in_cloud = "LOCAL" in mr_text.split("def _call_deepseek")[1][:500] if "def _call_deepseek" in mr_text else False

        if cloud_in_local:
            violations.append("model_router.py: _call_local() 內含 DeepSeek 引用（cloud 污染 local）")
        if local_in_cloud:
            violations.append("model_router.py: _call_deepseek() 內含 LOCAL 引用（local 污染 cloud）")
        check(f"model_router 函數隔離",
              not (cloud_in_local or local_in_cloud),
              f"cloud_refs={cloud_refs} local_refs={local_refs}" +
              (" ❌ 交叉引用發現!" if (cloud_in_local or local_in_cloud) else " ✅ 隔離良好"))

    # 3b. 檢查 esp32_agent.py 有冇 mode 混淆
    esp32_path = ROOT / "esp32_agent.py"
    if esp32_path.exists():
        esp_text = esp32_path.read_text(encoding="utf-8")
        # 確保 MODE_CLOUD 同 MODE_LOCAL 各自喺正確上下文使用
        cloud_mode_refs = esp_text.count("MODE_CLOUD")
        local_mode_refs = esp_text.count("MODE_LOCAL")
        total_model_refs = esp_text.count("model_router")
        check(f"esp32_agent 模型路由引用",
              total_model_refs > 0,
              f"MODE_CLOUD={cloud_mode_refs} MODE_LOCAL={local_mode_refs} model_router引={total_model_refs}")

    # 3c. 檢查 vision_engine.py — VLM 只應在 local 運行
    vision_path = ROOT / "vision_engine.py"
    if vision_path.exists():
        vis_text = vision_path.read_text(encoding="utf-8")
        has_vlm = "HoloVLM" in vis_text
        has_cloud_ref = "deepseek" in vis_text.lower() or "DEEPSEEK" in vis_text
        if has_vlm and has_cloud_ref:
            violations.append("vision_engine.py: VLM 模塊包含 cloud API 引用")
        check(f"vision_engine VLM 隔離",
              not (has_vlm and has_cloud_ref),
              f"HoloVLM={'✅ 存在' if has_vlm else '❌ 不存在'}" +
              (f" cloud_API={'❌ 污染!' if has_cloud_ref else '✅ 乾淨'}" if has_vlm else ""))

    # 3d. 匯總
    total_violations = len(violations)
    result["model_isolation"]["violations"] = violations
    result["model_isolation"]["detail"] = f"{total_violations} 個污染問題"

    if total_violations == 0:
        check(f"雙模型分支隔離總評", True, "✅ cloud ↔ local 完全隔離，無交叉污染")
    else:
        for v in violations:
            check(f"  污染: {v}", False)
        check(f"雙模型分支隔離總評", False, f"發現 {total_violations} 個污染點")

    return result


# ═══════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════
def run_audit(deep=False):
    """Run audit and return structured JSON results.
    Called by CLI (main) or HTTP API (/api/audit/deep)."""
    global PASS, FAIL, SKIP, _JSON
    PASS = FAIL = SKIP = 0; _JSON = []
    scan_code()
    analyze_logs()
    if deep:
        baseline_check()
        check_cross_module()
    total = PASS + FAIL + SKIP
    rate = f"{round(PASS/(PASS+FAIL)*100)}%" if (PASS+FAIL) else "N/A"
    report = {
        "mode": "深度審計" if deep else "日常輕檢查",
        "time": datetime.now().isoformat(),
        "pass": PASS, "fail": FAIL, "skip": SKIP,
        "total": total, "rate": rate,
        "score": f"{PASS}/{total}",
        "results": _JSON,
        "items": [
            {"phase": "代碼掃描", "pass": sum(1 for r in _JSON[:15] if r["ok"] is True),
             "fail": sum(1 for r in _JSON[:15] if r["ok"] is False)},
            {"phase": "日誌分析", "pass": sum(1 for r in _JSON[15:25] if r["ok"] is True),
             "fail": sum(1 for r in _JSON[15:25] if r["ok"] is False)},
        ]
    }
    if deep:
        report["baseline"] = BASELINE_FILE.exists()
    REPORT_FILE.write_text(json.dumps(report, indent=2, ensure_ascii=False))
    return report


def main():
    deep = "--deep" in sys.argv or "--report" in sys.argv
    json_out = "--json" in sys.argv
    mode = "深度審計" if deep else "日常輕檢查"
    print(f"╔{'═'*50}╗\n║  🛡️  ESP32 Agent · {mode:<30}║\n║  {datetime.now().strftime('%Y-%m-%d %H:%M:%S'):>44}║\n╚{'═'*50}╝")
    report = run_audit(deep)
    if json_out:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(f"\n{'='*55}")
        print(f"  📊 審計總結")
        print(f"  ✅ PASS: {report['pass']}  ❌ FAIL: {report['fail']}  ⏭️ SKIP: {report['skip']}")
        print(f"  通過率: {report['rate']}")
        print(f"  報告: {REPORT_FILE}")
        if not deep:
            print(f"  💡 python audit.py --deep")


if __name__ == "__main__":
    main()
