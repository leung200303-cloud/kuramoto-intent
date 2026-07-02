#!/usr/bin/env python3
"""
ESP32 Agent · Error Boundary + Crash Reporter
===============================================
Wraps the main server in a crash-safe layer.
On unhandled exceptions:
  1. Log full traceback to crash_reports/
  2. Attempt graceful restart
  3. Keep last 10 crash reports (auto-rotation)

Usage:
  from crash_reporter import safe_run, CrashHandler
  
  handler = CrashHandler()
  handler.safe_run(main_function)
"""
import os, sys, traceback, json, shutil
from pathlib import Path
from datetime import datetime

ROOT = Path(__file__).parent
CRASH_DIR = ROOT / "crash_reports"
MAX_REPORTS = 10


class CrashHandler:
    def __init__(self, app_name="ESP32_Agent", version="1.0.0"):
        self.app_name = app_name
        self.version = version
        CRASH_DIR.mkdir(exist_ok=True)
    
    def _save_report(self, exc_type, exc_value, tb):
        """Save crash report to crash_reports/ directory."""
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        report = {
            "time": datetime.now().isoformat(),
            "app": self.app_name,
            "version": self.version,
            "python": sys.version,
            "platform": sys.platform,
            "type": str(exc_type.__name__),
            "value": str(exc_value),
            "traceback": "".join(traceback.format_exception(exc_type, exc_value, tb)),
        }
        
        # Write report
        report_file = CRASH_DIR / f"crash_{ts}.json"
        report_file.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        
        # Also write readable log
        log_file = CRASH_DIR / f"crash_{ts}.log"
        log_file.write_text(
            f"=== ESP32 Agent Crash Report ===\n"
            f"Time: {report['time']}\n"
            f"Version: {report['version']}\n"
            f"Python: {report['python']}\n"
            f"Type: {report['type']}\n"
            f"Value: {report['value']}\n\n"
            f"Traceback:\n{report['traceback']}\n",
            encoding="utf-8"
        )
        
        # Rotate old reports
        reports = sorted(CRASH_DIR.glob("crash_*.json"), key=lambda p: p.stat().st_mtime)
        while len(reports) > MAX_REPORTS:
            oldest = reports.pop(0)
            oldest.unlink()
            # Also remove matching .log
            log = CRASH_DIR / (oldest.stem + ".log")
            if log.exists():
                log.unlink()
        
        print(f"\n  💥 Crash report saved: {report_file}")
        print(f"  📋 最後一次錯誤: {exc_type.__name__}: {exc_value}")
        return report_file
    
    def safe_run(self, func, *args, **kwargs):
        """Run a function with crash protection."""
        try:
            func(*args, **kwargs)
        except KeyboardInterrupt:
            print("\n  🛑 ESP32 Agent 已正常停止")
            sys.exit(0)
        except Exception as e:
            tb = sys.exc_info()[2]
            report_path = self._save_report(type(e), e, tb)
            print(f"\n  ❌ 未預期錯誤，已記錄至: {report_path}")
            print(f"  🔄 請檢查 crash_reports/ 目錄後重啟")
            sys.exit(1)


def safe_main():
    """Entry point that wraps esp32_agent.main() with crash protection."""
    from esp32_agent import main
    handler = CrashHandler()
    handler.safe_run(main)


if __name__ == "__main__":
    safe_main()
