#!/usr/bin/env python3
"""
ESP32 Agent · 定期審計引擎
============================
每日輕量掃描 + 每週深度審計 + 升級前完整檢查
對應長期營運三大常規工作: 代碼審計 / 日誌分析 / 版本管理

Usage:
  python audit.py              # 日常輕檢查
  python audit.py --deep       # 深度審計 (每週/升級前)
  python audit.py --report     # 輸出完整報告
"""

import os
import json
import time
import sys
from pathlib import Path
from datetime import datetime, timedelta
from collections import Counter

ROOT = Path(__file__).parent
LOG_FILE = ROOT / "workflow_log.txt"
AUDIT_LOG = ROOT / "security_audit.log"
REPORT_FILE = ROOT / "audit_report.json"
BASELINE_FILE = ROOT / ".audit_baseline.json"

PASS = FAIL = SKIP = 0


def header(title):
    print(f"\n{'='*55}")
    print(f"  {title}")
    print(f"{'='*55}")


def check(msg, ok, detail=""):
    global PASS, FAIL, SKIP
    if ok is None:
        SKIP += 1
        print(f"  ⏭️  {msg}")
    elif ok:
        PASS += 1
        print(f"  ✅ {msg}" + (f" — {detail}" if detail else ""))
    else:
        FAIL += 1
        print(f"  ❌ {msg}" + (f" — {detail}" if detail else ""))
    return ok


# ═══════════════════════════════════════════
# PHASE 1: 代碼掃描 (Agent Teams 自動化)
# ═══════════════════════════════════════════
def scan_code():
    header("🔍 Phase 1: 代碼掃描")

    # Check critical files exist
    critical = [
        "esp32_agent.py", "workflow_esp32_agent.py",
        "app-shell.html", "esp32-workflow-builder.html", "mobile.html",
    ]
    for f in critical:
        p = ROOT / f
        check(f"檔案存在: {f}", p.exists(),
              f"{p.stat().st_size//1024}KB" if p.exists() else "缺失")

    # Quick syntax check on Python files
    import py_compile
    for py_file in sorted(ROOT.glob("*.py")):
        if py_file.name.startswith("_"):
            continue
        try:
            py_compile.compile(str(py_file), doraise=True)
            check(f"語法正確: {py_file.name}", True)
        except py_compile.PyCompileError as e:
            check(f"語法錯誤: {py_file.name}", False, str(e)[:60])

    # Check HTML script blocks
    for html_file in sorted(ROOT.glob("*.html")):
        content = html_file.read_text(encoding="utf-8", errors="replace")
        script_count = content.count("<script>")
        close_count = content.count("</script>")
        check(f"Script tags: {html_file.name}", script_count == close_count,
              f"{script_count} open / {close_count} close")

    # Architecture drift check
    for arch_file_name in ["architecture.md", "icon-recognition.md"]:
        arch_file = ROOT / "docs" / arch_file_name
        check(f"架構文檔: {arch_file_name}", arch_file.exists())


# ═══════════════════════════════════════════
# PHASE 2: 日誌分析
# ═══════════════════════════════════════════
def analyze_logs():
    header("📊 Phase 2: 日誌分析")

    stats = {"brain": 0, "vision": 0, "action": 0, "ok": 0, "err": 0, "total": 0}

    # Workflow log
    if LOG_FILE.exists():
        text = LOG_FILE.read_text(encoding="utf-8")
        lines = text.strip().split("\n")
        stats["total"] = len(lines)
        stats["brain"] = text.count("BRAIN") // 2
        stats["vision"] = text.count("VISION") // 2
        stats["action"] = text.count("ACTION") // 2
        stats["ok"] = text.count("✅")
        stats["err"] = text.count("❌")

        rate = f"{round(stats['ok']/(stats['ok']+stats['err'])*100)}%" if (stats['ok']+stats['err']) else "N/A"
        check("執行日誌存在", True, f"{stats['total']} 行")
        check("成功率", True, rate)
        check("Brain 調用", True, f"{stats['brain']} 次")
        check("Vision 調用", True, f"{stats['vision']} 次")
        check("Action 執行", True, f"{stats['action']} 次")

        # Recent errors
        recent = [l for l in lines[-50:] if "❌" in l or "ERR" in l or "失敗" in l]
        check("近期錯誤", len(recent) < 5, f"{len(recent)} 條 (最近50行)")
    else:
        check("執行日誌", None, "尚未產生")

    # Security audit log
    if AUDIT_LOG.exists():
        audit_lines = AUDIT_LOG.read_text(encoding="utf-8").strip().split("\n")
        check("安全審計日誌", True, f"{len(audit_lines)} 條記錄")

        # IP analysis
        ips = Counter()
        for line in audit_lines:
            parts = line.split(" | ")
            if len(parts) >= 2:
                ips[parts[1].strip()] += 1

        for ip, count in ips.most_common(3):
            check(f"  IP: {ip}", count < 100, f"{count} 次請求")
    else:
        check("安全審計日誌", None, "尚未產生")


# ═══════════════════════════════════════════
# PHASE 3: 版本基線對照 (Deep mode only)
# ═══════════════════════════════════════════
def baseline_check():
    header("📦 Phase 3: 版本基線對照")

    current = {
        "files": {},
        "time": datetime.now().isoformat(),
    }

    for f in sorted(ROOT.glob("*.py")):
        if f.name.startswith("_"):
            continue
        current["files"][f.name] = f.stat().st_size

    for f in sorted(ROOT.glob("*.html")):
        current["files"][f.name] = f.stat().st_size

    # Compare with baseline
    if BASELINE_FILE.exists():
        baseline = json.loads(BASELINE_FILE.read_text())
        changed = []
        new_files = []
        deleted = []

        for name, size in current["files"].items():
            if name not in baseline["files"]:
                new_files.append(name)
            elif baseline["files"][name] != size:
                changed.append(name)

        for name in baseline["files"]:
            if name not in current["files"]:
                deleted.append(name)

        check("基線對照", len(changed) + len(new_files) + len(deleted) < 5,
              f"變更:{len(changed)} 新增:{len(new_files)} 刪除:{len(deleted)}")

        if changed:
            for f in changed:
                delta = current["files"][f] - baseline["files"][f]
                print(f"    📝 {f}: {delta:+d} bytes")
        if new_files:
            for f in new_files:
                print(f"    🆕 {f}")
        if deleted:
            for f in deleted:
                print(f"    ❌ {f} (已刪除)")
    else:
        check("基線不存在", None, "首次運行 → 自動建立")
        BASELINE_FILE.write_text(json.dumps(current, indent=2, ensure_ascii=False))
        print(f"    📦 基線已儲存: {BASELINE_FILE}")


# ═══════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════
def main():
    deep = "--deep" in sys.argv or "--report" in sys.argv
    mode = "深度審計" if deep else "日常輕檢查"

    print("╔══════════════════════════════════════════╗")
    print(f"║  🛡️  ESP32 Agent · {mode}              ║")
    print(f"║  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}                       ║")
    print("╚══════════════════════════════════════════╝")

    scan_code()
    analyze_logs()

    if deep:
        baseline_check()

    total = PASS + FAIL + SKIP
    rate = f"{round(PASS/(PASS+FAIL)*100)}%" if (PASS + FAIL) else "N/A"

    print(f"\n{'='*55}")
    print(f"  📊 審計總結")
    print(f"  ✅ PASS: {PASS}  ❌ FAIL: {FAIL}  ⏭️ SKIP: {SKIP}")
    print(f"  通過率: {rate}")
    print(f"{'='*55}")

    # Save report
    report = {
        "mode": mode,
        "time": datetime.now().isoformat(),
        "pass": PASS, "fail": FAIL, "skip": SKIP,
        "rate": rate,
    }
    REPORT_FILE.write_text(json.dumps(report, indent=2, ensure_ascii=False))
    print(f"  報告已儲存: {REPORT_FILE}")

    # Print next audit reminder
    next_daily = datetime.now() + timedelta(days=1)
    print(f"  ⏰ 下次日常檢查: {next_daily.strftime('%Y-%m-%d')}")
    if not deep:
        print(f"  ⏰ 下次深度審計: 每週日或升級前執行 --deep")
        print(f"  💡 提示: python audit.py --deep")


if __name__ == "__main__":
    main()
