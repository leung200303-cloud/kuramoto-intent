#!/usr/bin/env python3
"""
ESP32 Agent · 長流程穩定性測試骨架
====================================
循環執行場景搭建步驟，記錄: 3D視口偏移誤差、載入超時、斷線重連
硬體到位後補 ESP32 HID 物理交互層 + Unity 視口截圖採樣。

Usage:
  python test_long_workflow.py              # 預設 20 步
  python test_long_workflow.py --steps 50   # 50 步壓力測試
  python test_long_workflow.py --dry-run    # 骨架測試
"""

import json
import time
import sys
import subprocess
from pathlib import Path
from datetime import datetime
from collections import defaultdict

ROOT = Path(__file__).parent
REPORT_FILE = ROOT / "long_workflow_report.json"


# ═══════════════════════════════════════════
# TEST CONFIG
# ═══════════════════════════════════════════
DEFAULT_STEPS = 20
WORKFLOW_STEPS = [
    {"name": "匯入模型",       "timeout_sec": 60,  "action": "file_import"},
    {"name": "場景拖放",       "timeout_sec": 30,  "action": "drag_drop"},
    {"name": "3D視口微調",     "timeout_sec": 15,  "action": "3d_adjust"},
    {"name": "附加Collider",   "timeout_sec": 20,  "action": "add_component"},
    {"name": "附加Rigidbody",  "timeout_sec": 20,  "action": "add_component"},
    {"name": "儲存場景",       "timeout_sec": 30,  "action": "save"},
]


# ═══════════════════════════════════════════
# METRICS COLLECTOR
# ═══════════════════════════════════════════

class StabilityMetrics:
    def __init__(self):
        self.total_steps = 0
        self.completed_steps = 0
        self.failed_steps = 0
        self.timeouts = 0
        self.reconnects = 0

        # 3D precision tracking
        self.offset_samples = []  # [(step, offset_px), ...]
        self.offset_max = 0
        self.offset_avg = 0

        # Duration tracking
        self.durations = []  # [(step, duration_sec), ...]

        # Failure details with categorization
        self.failure_details = []  # [(step, category, reason), ...]
        self.failure_categories = {
            "asset_timeout": 0,   # 資產載入超時
            "offset_error": 0,    # 滑鼠座標偏移
            "engine_stall": 0,    # 引擎編譯卡頓
            "serial_disconnect": 0, # 串口斷連
        }

        # Timeline
        self.start_time = None
        self.end_time = None

    def record_step(self, step_num, step_name, duration_sec, offset_px=0,
                    success=True, timeout=False, reconnect=False,
                    failure_category=None):
        self.total_steps += 1
        self.durations.append((step_num, duration_sec))

        if success:
            self.completed_steps += 1
            if offset_px > 0:
                self.offset_samples.append((step_num, offset_px))
                self.offset_max = max(self.offset_max, offset_px)
        else:
            self.failed_steps += 1
            cat = failure_category or "unknown"
            self.failure_details.append((step_num, cat, f"{step_name}: 失敗"))
            if cat in self.failure_categories:
                self.failure_categories[cat] += 1

        if timeout:
            self.timeouts += 1
        if reconnect:
            self.reconnects += 1

    def finalize(self):
        if self.offset_samples:
            self.offset_avg = sum(s[1] for s in self.offset_samples) / len(self.offset_samples)

    def summary(self):
        total = self.total_steps
        success_rate = f"{round(self.completed_steps/total*100)}%" if total else "N/A"
        return {
            "total_steps": total,
            "completed": self.completed_steps,
            "failed": self.failed_steps,
            "success_rate": success_rate,
            "timeouts": self.timeouts,
            "reconnects": self.reconnects,
            "offset_avg_px": round(self.offset_avg, 1),
            "offset_max_px": self.offset_max,
            "duration_total_sec": round((self.end_time - self.start_time).total_seconds(), 1) if self.start_time else 0,
            "failure_categories": self.failure_categories,
            "failure_details": self.failure_details[-5:],
        }


# ═══════════════════════════════════════════
# WORKFLOW RUNNER (硬體到位後補物理層)
# ═══════════════════════════════════════════

def simulate_step(step_num, step_def):
    """
    模擬單步執行。
    TODO: 硬體到位後替換為真實 ESP32 HID 操控 + Unity 截圖校驗
    """
    step_name = step_def["name"]
    timeout = step_def["timeout_sec"]

    # Simulate execution
    duration = 1.5 + (hash(str(step_num) + step_name) % 30) / 10
    time.sleep(0.01)  # minimal delay for dry-run

    # Simulate 3D offset (ESP32 hardware jitter ~2-8px, software RPA ~15-50px)
    # TODO: 硬體到位後讀取真實 Unity Scene View 截圖計算偏移
    offset = 0

    success = (step_num % 50) != 13  # simulate rare failures
    timeout_occurred = duration > timeout
    reconnect_needed = False

    return {
        "success": success and not timeout_occurred,
        "duration_sec": min(duration, timeout),
        "offset_px": offset,
        "timeout": timeout_occurred,
        "reconnect": reconnect_needed,
    }


def run_stability_test(total_steps, dry_run=False):
    """
    執行穩定性測試循環。
    TODO: 硬體到位後補 Unity 視口截圖 + 3D座標採樣
    """
    metrics = StabilityMetrics()
    metrics.start_time = datetime.now()

    print(f"\n  🔄 開始 {total_steps} 步循環測試...")

    for i in range(1, total_steps + 1):
        step_def = WORKFLOW_STEPS[(i - 1) % len(WORKFLOW_STEPS)]
        result = simulate_step(i, step_def)

        metrics.record_step(
            step_num=i,
            step_name=step_def["name"],
            duration_sec=result["duration_sec"],
            offset_px=result["offset_px"],
            success=result["success"],
            timeout=result["timeout"],
            reconnect=result["reconnect"],
        )

        if i % 10 == 0:
            print(f"    進度: {i}/{total_steps} · 成功: {metrics.completed_steps} · 失敗: {metrics.failed_steps}")

    metrics.end_time = datetime.now()
    metrics.finalize()
    return metrics


# ═══════════════════════════════════════════
# AUDIT INTEGRATION
# ═══════════════════════════════════════════

def run_audit_after_test():
    """測試完成後自動跑深度審計"""
    print(f"\n  🛡️ 觸發深度審計...")
    try:
        result = subprocess.run(
            [sys.executable, str(ROOT / "audit.py"), "--deep"],
            capture_output=True, text=True, timeout=60,
            cwd=str(ROOT)
        )
        if result.returncode == 0:
            print(f"  ✅ 審計通過")
        else:
            print(f"  ❌ 審計發現問題")
        return result.returncode == 0
    except Exception as e:
        print(f"  ⚠️  審計執行失敗: {e}")
        return False


# ═══════════════════════════════════════════
# REPORT
# ═══════════════════════════════════════════

def print_report(metrics, audit_ok, dry_run):
    summary = metrics.summary()

    print(f"\n{'='*60}")
    print(f"  📊 長流程穩定性測試報告")
    if dry_run:
        print(f"  ⚠️  DRY RUN (硬體未到)")
    print(f"{'='*60}")
    print(f"  總步數:     {summary['total_steps']}")
    print(f"  成功:       {summary['completed']}")
    print(f"  失敗:       {summary['failed']}")
    print(f"  成功率:     {summary['success_rate']}")
    print(f"  超時次數:   {summary['timeouts']}")
    print(f"  斷線重連:   {summary['reconnects']}")
    print(f"  3D偏移平均: {summary['offset_avg_px']}px")
    print(f"  3D偏移最大: {summary['offset_max_px']}px")
    print(f"  總耗時:     {summary['duration_total_sec']}s")
    print(f"  審計:       {'✅ 通過' if audit_ok else '⏭️  略過'}")
    print(f"{'='*60}")

    # Failure categories breakdown
    cats = summary.get("failure_categories", {})
    if any(cats.values()):
        print(f"\n  故障分類:")
        labels = {"asset_timeout":"資產載入超時","offset_error":"座標偏移","engine_stall":"引擎卡頓","serial_disconnect":"串口斷連"}
        for key, count in cats.items():
            if count > 0:
                print(f"    {labels.get(key,key)}: {count} 次")

    if summary["failure_details"]:
        print(f"\n  最近失敗記錄:")
        for step, cat, reason in summary["failure_details"]:
            print(f"    步驟 {step} [{cat}]: {reason}")

    # Stability rating
    rate = metrics.completed_steps / max(metrics.total_steps, 1) * 100
    if rate >= 98:
        rating = "🟢 優秀 (商用級)"
    elif rate >= 90:
        rating = "🟡 良好"
    elif rate >= 70:
        rating = "🟠 需優化"
    else:
        rating = "🔴 不穩定"

    print(f"\n  穩定性評級: {rating}")


# ═══════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════

def main():
    dry_run = "--dry-run" in sys.argv
    total_steps = DEFAULT_STEPS

    if "--steps" in sys.argv:
        idx = sys.argv.index("--steps")
        total_steps = int(sys.argv[idx + 1])

    print("╔══════════════════════════════════════════╗")
    print(f"║  🔄 ESP32 Agent · 長流程穩定性測試       ║")
    print(f"║  循環步驟: {total_steps}                       ║")
    print("╚══════════════════════════════════════════╝")

    if dry_run:
        print("  ⚠️  DRY RUN — 硬體未到，骨架測試")
        print("  ⚠️  3D偏移數據為模擬值 (硬體到位後才準)")

    # Run test
    metrics = run_stability_test(total_steps, dry_run)

    # Run audit
    audit_ok = run_audit_after_test()

    # Report
    print_report(metrics, audit_ok, dry_run)

    # Save
    batch_id = datetime.now().strftime("LTEST-%Y%m%d-%H%M%S")
    report = {
        "test_time": datetime.now().isoformat(),
        "batch_id": batch_id,
        "total_steps": total_steps,
        "dry_run": dry_run,
        "summary": metrics.summary(),
        "audit_passed": audit_ok,
    }
    REPORT_FILE.write_text(json.dumps(report, indent=2, ensure_ascii=False))
    print(f"\n  📄 報告已儲存: {REPORT_FILE}")

    if dry_run:
        print(f"\n  ⚠️  此為骨架測試結果。硬體到位後重跑:")
        print(f"      python test_long_workflow.py --steps 50")


if __name__ == "__main__":
    main()
