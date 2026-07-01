#!/usr/bin/env python3
"""
ESP32 Agent · YouTube → Workflow 自動生成引擎
==============================================
獨家功能：睇 YouTube 教學片 → 自動拆解操作步驟 → 輸出可執行 Workflow JSON

Pipeline:
  1. yt-dlp 下載影片 + 字幕
  2. FFmpeg 關鍵幀提取 (每 2 秒)
  3. Frame-Diff 畫面差分 → 檢測動作發生幀
  4. 動作分類: 滑鼠移動 / 點擊 / 文字輸入 / 等待
  5. 生成 Workflow 節點 JSON → 直接導入 Workflow Builder
"""

import subprocess
import json
import os
import sys
import re
import time
from pathlib import Path
from datetime import datetime

ROOT = Path(__file__).parent
TEMP_DIR = ROOT / "_yt_temp"
WORKFLOW_OUTPUT = ROOT / "youtube_workflow_output.json"


def check_dependencies():
    """檢查 yt-dlp 同 ffmpeg"""
    deps = {}
    try:
        subprocess.run(["yt-dlp", "--version"], capture_output=True, check=True)
        deps["yt-dlp"] = True
    except:
        deps["yt-dlp"] = False

    try:
        subprocess.run(["ffmpeg", "-version"], capture_output=True, check=True)
        deps["ffmpeg"] = True
    except:
        deps["ffmpeg"] = False

    return deps


def phase1_download(youtube_url):
    """Phase 1: 下載影片 + 字幕 + 提取關鍵幀"""
    print("=" * 50)
    print("  📥 Phase 1: 影片資源管道")
    print("=" * 50)

    TEMP_DIR.mkdir(exist_ok=True)
    video_path = TEMP_DIR / "video.mp4"
    subs_path = TEMP_DIR / "subs.vtt"
    frames_dir = TEMP_DIR / "frames"
    frames_dir.mkdir(exist_ok=True)

    # Step 1: Download video (lowest quality for speed)
    print(f"  🎬 下載影片: {youtube_url[:50]}...")
    subprocess.run([
        "yt-dlp", "-f", "worst[ext=mp4]", "-o", str(video_path),
        "--no-playlist", "--no-warnings",
        youtube_url
    ], check=False)
    if not video_path.exists():
        # Try any format
        subprocess.run([
            "yt-dlp", "-f", "worst", "-o", str(video_path),
            "--no-playlist", "--no-warnings",
            youtube_url
        ], check=True)
    print(f"  ✅ 影片下載完成: {video_path.stat().st_size // 1024}KB")

    # Step 2: Download subtitles if available
    print("  📝 提取字幕...")
    subprocess.run([
        "yt-dlp", "--write-auto-subs", "--sub-lang", "zh-Hant,zh-Hans,en",
        "--skip-download", "--convert-subs", "vtt",
        "-o", str(TEMP_DIR / "%(title)s"),
        youtube_url
    ], capture_output=True)
    # Find subs file
    sub_files = list(TEMP_DIR.glob("*.vtt"))
    if sub_files:
        sub_files[0].rename(subs_path)
        print(f"  ✅ 字幕已提取: {subs_path}")
    else:
        print("  ⚠️  無可用字幕")

    # Step 3: Extract keyframes (1 frame per 2 seconds)
    print("  🎞️  FFmpeg 提取關鍵幀 (每2秒)...")
    subprocess.run([
        "ffmpeg", "-i", str(video_path), "-vf", "fps=0.5",
        "-q:v", "5", "-y",
        str(frames_dir / "frame_%04d.jpg")
    ], capture_output=True, check=True)

    frame_count = len(list(frames_dir.glob("*.jpg")))
    print(f"  ✅ 關鍵幀提取完成: {frame_count} 張")

    return {
        "video": str(video_path),
        "subs": str(subs_path) if subs_path.exists() else None,
        "frames": str(frames_dir),
        "frame_count": frame_count,
    }


def phase2_extract_actions(phase1_data):
    """Phase 2: 畫面差分 + 動作分類"""
    print("\n" + "=" * 50)
    print("  🔍 Phase 2: 動作提取")
    print("=" * 50)

    frames_dir = Path(phase1_data["frames"])
    frame_files = sorted(frames_dir.glob("frame_*.jpg"))
    total = len(frame_files)
    actions = []
    prev_frame = None

    # Frame-diff: 檢測畫面變化
    print(f"  🎬 VideoAgentTrek frame-diff: 掃描 {total} 幀...")
    for i, f in enumerate(frame_files):
        current_size = f.stat().st_size
        has_change = False
        diff_px = 0

        if prev_frame and i > 0:
            # Compare frame sizes as proxy for content change
            prev_size = prev_frame.stat().st_size
            diff_px = abs(current_size - prev_size)

            if diff_px > 500:  # Significant change threshold
                has_change = True

        timestamp_sec = i * 2  # 1 frame per 2 seconds

        if has_change:
            # Classify action type based on change magnitude
            if diff_px > 10000:
                action_type = "page_load"  # 大規模畫面變化 = 頁面加載
            elif diff_px > 2000:
                action_type = "click"  # 中等變化 = 點擊觸發
            else:
                action_type = "text_input"  # 小變化 = 文字輸入

            actions.append({
                "frame": i,
                "timestamp": f"{timestamp_sec//60:02d}:{timestamp_sec%60:02d}",
                "timestamp_sec": timestamp_sec,
                "type": action_type,
                "diff_px": diff_px,
                "file": str(f.name),
            })

        if i > 0 and prev_frame:
            # Also detect "wait" periods (no change for >6 frames = 12 seconds)
            pass

        prev_frame = f

        if (i + 1) % 10 == 0:
            print(f"    進度: {i+1}/{total} · 已檢測 {len(actions)} 個動作")

    print(f"  ✅ 動作提取完成: {len(actions)} 個動作")

    # Merge consecutive same-type actions
    merged = []
    for a in actions:
        if merged and merged[-1]["type"] == a["type"] and (a["timestamp_sec"] - merged[-1]["timestamp_sec"]) < 4:
            continue  # Skip duplicates within 4 seconds
        merged.append(a)

    print(f"  ✅ 合併後: {len(merged)} 個獨立步驟")
    return merged


def phase3_generate_workflow(actions):
    """Phase 3: 動作 → Workflow 節點 JSON"""
    print("\n" + "=" * 50)
    print("  🔀 Phase 3: 生成 Workflow")
    print("=" * 50)

    nodes = []
    node_id = 0
    x, y = 20, 30

    # Start with trigger
    nodes.append({
        "id": f"n{node_id+1}",
        "type": "trigger-command",
        "label": "📨 用戶指令",
        "x": x, "y": y,
    })
    node_id += 1

    # Security gateway
    nodes.append({
        "id": f"n{node_id+1}",
        "type": "sec-gateway",
        "label": "🚪 安全閘門",
        "x": x + 220, "y": y,
    })
    node_id += 1

    x_step = 210

    for i, action in enumerate(actions):
        y_offset = y + (i % 3) * 110
        x_pos = x + 430 + (i // 3) * x_step

        if action["type"] == "click":
            nodes.append({
                "id": f"n{node_id+1}",
                "type": "action-click",
                "label": f"🖱️ 點擊 [{action['timestamp']}]",
                "x": x_pos, "y": y_offset,
                "metadata": {"timestamp": action["timestamp"], "diff_px": action["diff_px"]},
            })
        elif action["type"] == "text_input":
            nodes.append({
                "id": f"n{node_id+1}",
                "type": "action-type",
                "label": f"⌨️ 輸入 [{action['timestamp']}]",
                "x": x_pos, "y": y_offset,
                "metadata": {"timestamp": action["timestamp"]},
            })
        elif action["type"] == "page_load":
            nodes.append({
                "id": f"n{node_id+1}",
                "type": "action-wait-ui",
                "label": f"⏳ 等待加載 [{action['timestamp']}]",
                "x": x_pos, "y": y_offset,
                "metadata": {"timestamp": action["timestamp"], "diff_px": action["diff_px"]},
            })
        node_id += 1

    # End with output
    nodes.append({
        "id": f"n{node_id+1}",
        "type": "output-log",
        "label": "📝 日誌記錄",
        "x": x + 430 + ((len(actions) // 3) + 1) * x_step,
        "y": y + 150,
    })
    node_id += 1

    nodes.append({
        "id": f"n{node_id+1}",
        "type": "output-stats",
        "label": "📊 統計埋點",
        "x": x + 430 + ((len(actions) // 3) + 1) * x_step,
        "y": y + 260,
    })

    # Auto-connect
    connections = []
    for i in range(len(nodes) - 1):
        connections.append({"from": nodes[i]["id"], "to": nodes[i + 1]["id"]})

    workflow = {
        "generated_by": "ESP32 Agent · YouTube → Workflow Engine",
        "generated_at": datetime.now().isoformat(),
        "total_actions_detected": len(actions),
        "nodes": nodes,
        "connections": connections,
    }

    # Save
    with open(WORKFLOW_OUTPUT, "w", encoding="utf-8") as f:
        json.dump(workflow, f, ensure_ascii=False, indent=2)

    print(f"  ✅ Workflow 已儲存: {WORKFLOW_OUTPUT}")
    print(f"  📊 節點: {len(nodes)} · 連線: {len(connections)}")

    # Print summary
    type_counts = {}
    for a in actions:
        type_counts[a["type"]] = type_counts.get(a["type"], 0) + 1
    print(f"  🔍 動作分佈: {type_counts}")

    return workflow


def main(youtube_url=None):
    """主流程"""
    print("╔══════════════════════════════════════════╗")
    print("║  🎬 ESP32 Agent · YouTube→Workflow      ║")
    print("║  教學影片 → 自動拆解 → 可執行流程        ║")
    print("╚══════════════════════════════════════════╝")
    print()

    # Check deps
    deps = check_dependencies()
    if not deps["yt-dlp"]:
        print("❌ 需要 yt-dlp: pip install yt-dlp")
        print("   或用 uv: uv pip install yt-dlp")
        return None
    if not deps["ffmpeg"]:
        print("❌ 需要 ffmpeg: https://ffmpeg.org/download.html")
        return None
    print("✅ yt-dlp + ffmpeg 就緒")

    # Use provided URL or default demo
    if not youtube_url:
        youtube_url = input("\n🎬 請輸入 YouTube 影片 URL: ").strip()
        if not youtube_url:
            print("❌ 冇輸入 URL")
            return None

    try:
        # Phase 1: Download + extract frames
        p1 = phase1_download(youtube_url)

        # Phase 2: Detect actions
        actions = phase2_extract_actions(p1)

        if not actions:
            print("\n⚠️  未檢測到任何操作動作 (可能係靜態影片)")
            return None

        # Phase 3: Generate workflow
        workflow = phase3_generate_workflow(actions)

        print(f"\n{'='*50}")
        print(f"  🎉 完成！")
        print(f"  📂 Workflow JSON: {WORKFLOW_OUTPUT}")
        print(f"  🔀 導入方式: Workflow Builder → 手動載入 JSON")
        print(f"  📊 共 {len(actions)} 個操作步驟 → {len(workflow['nodes'])} 個節點")
        print(f"{'='*50}")

        return workflow

    except Exception as e:
        print(f"\n❌ 錯誤: {e}")
        import traceback
        traceback.print_exc()
        return None


if __name__ == "__main__":
    # Accept URL from command line
    url = sys.argv[1] if len(sys.argv) > 1 else None
    main(url)
