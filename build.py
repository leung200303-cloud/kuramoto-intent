#!/usr/bin/env python3
"""
ESP32 Agent v1.0 — PyInstaller 打包腳本
=========================================
Usage:
  python build.py          # 打包單文件 exe
  python build.py --debug  # 打包含控制台視窗（debug用）

Output: dist/ESP32_Agent.exe
"""

import os
import sys
import shutil
from pathlib import Path

ROOT = Path(__file__).parent
DIST_DIR = ROOT / "dist"
BUILD_DIR = ROOT / "build"

# ── 打包配置 ──
APP_NAME = "ESP32_Agent"
ENTRY_POINT = str(ROOT / "esp32_agent.py")

# 要包含嘅 data files（HTML 前端 + docs）
DATA_FILES = [
    # HTML 頁面
    ("app-shell.html", "."),
    ("mobile.html", "."),
    ("landing.html", "."),
    ("esp32-workflow-builder.html", "."),
    ("demo-showcase.html", "."),
    ("demo-recording.html", "."),
    ("dashboard.html", "."),
    ("esp32-agent-editor.html", "."),
    ("interactive-editor.html", "."),
    ("github_auth_popup.html", "."),
    # Python modules
    ("workflow_esp32_agent.py", "."),
    ("vision_engine.py", "."),
    ("youtube_to_workflow.py", "."),
    ("youtube_to_workflow_demo.py", "."),
    ("audit.py", "."),
    # Docs
    ("docs", "docs"),
]

# Hidden imports — PyInstaller 自動掃唔到嘅動態 import
HIDDEN_IMPORTS = [
    "serial",
    "serial.tools.list_ports",
    "cv2",
    "numpy",
    "PIL",
    "PIL.ImageGrab",
    "collections",
    "hashlib",
]


def build():
    # Clean old builds
    if DIST_DIR.exists():
        shutil.rmtree(DIST_DIR)
    if BUILD_DIR.exists():
        shutil.rmtree(BUILD_DIR)

    debug = "--debug" in sys.argv
    console = debug  # Debug mode shows console

    cmd = [
        "pyinstaller",
        "--onefile",                    # 單文件 exe
        "--name", APP_NAME,
        "--distpath", str(DIST_DIR),
        "--workpath", str(BUILD_DIR),
        "--specpath", str(ROOT),
        "--noconfirm",
        "--icon", str(ROOT / "assets" / "icon.ico"),
    ]

    # Console / Windowed
    if console:
        cmd.append("--console")
    else:
        cmd.append("--windowed")        # 隱藏黑控制台

    # Add hidden imports
    for mod in HIDDEN_IMPORTS:
        cmd.extend(["--hidden-import", mod])

    # Add data files
    for src, dst in DATA_FILES:
        src_path = ROOT / src
        if src_path.exists():
            cmd.extend(["--add-data", f"{src_path}{os.pathsep}{dst}"])
        else:
            print(f"  ⚠️  跳過 {src}（不存在）")

    cmd.append(ENTRY_POINT)

    # Execute
    print("╔══════════════════════════════════════════╗")
    print("║  📦 ESP32 Agent — PyInstaller 打包       ║")
    print("╚══════════════════════════════════════════╝")
    print(f"  入口: {ENTRY_POINT}")
    print(f"  模式: {'debug' if debug else 'release'}")
    print(f"  輸出: {DIST_DIR / APP_NAME}.exe")
    print()

    import subprocess
    result = subprocess.run(cmd)
    if result.returncode == 0:
        exe_path = DIST_DIR / f"{APP_NAME}.exe"
        if exe_path.exists():
            size_mb = exe_path.stat().st_size / (1024 * 1024)
            print(f"\n  ✅ 打包成功！")
            print(f"  📍 {exe_path}")
            print(f"  📦 {size_mb:.1f} MB")
        print("\n  💡 雙擊 ESP32_Agent.exe 即開")
    else:
        print(f"\n  ❌ 打包失敗 (return code: {result.returncode})")


if __name__ == "__main__":
    build()
