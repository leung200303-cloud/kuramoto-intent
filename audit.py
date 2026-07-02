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
