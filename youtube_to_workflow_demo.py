#!/usr/bin/env python3
"""
ESP32 Agent · YouTube→Workflow Demo (快速演示版)
=================================================
用模擬操作動作證明全套 pipeline 邏輯可行。
真實使用: python youtube_to_workflow.py <YouTube URL>
"""

import json
import os
from pathlib import Path
from datetime import datetime

ROOT = Path(__file__).parent

# 模擬一條 Codex 教學片嘅操作動作 (frame-diff 檢測結果)
DEMO_ACTIONS = [
    {"frame": 5,  "timestamp": "00:10", "type": "page_load",  "diff_px": 45230, "desc": "Codex App 啟動畫面"},
    {"frame": 12, "timestamp": "00:24", "type": "click",      "diff_px": 3840,  "desc": "點擊「新建項目」按鈕"},
    {"frame": 15, "timestamp": "00:30", "type": "page_load",  "diff_px": 28100, "desc": "新項目面板彈出"},
    {"frame": 20, "timestamp": "00:40", "type": "text_input", "diff_px": 890,   "desc": "輸入: 寫一個登入小程序後台"},
    {"frame": 28, "timestamp": "00:56", "type": "click",      "diff_px": 5200,  "desc": "點擊「執行/生成」按鈕"},
    {"frame": 30, "timestamp": "01:00", "type": "page_load",  "diff_px": 42000, "desc": "Codex 開始生成代碼 (進度條)"},
    {"frame": 60, "timestamp": "02:00", "type": "page_load",  "diff_px": 18000, "desc": "生成完成 → 代碼預覽面板"},
    {"frame": 65, "timestamp": "02:10", "type": "click",      "diff_px": 6100,  "desc": "點擊「複製代碼」"},
    {"frame": 70, "timestamp": "02:20", "type": "click",      "diff_px": 3400,  "desc": "點擊「打開文件夾」"},
    {"frame": 75, "timestamp": "02:30", "type": "page_load",  "diff_px": 35000, "desc": "文件總管彈出 → 任務完成"},
]


def generate_workflow(actions):
    nodes = []
    nid = 0
    x_base, y_base = 20, 30

    # Trigger
    nid += 1; nodes.append({"id": f"n{nid}", "type": "trigger-command", "label": "📨 YouTube→Workflow", "x": x_base, "y": y_base, "w": 150})

    # Security
    nid += 1; nodes.append({"id": f"n{nid}", "type": "sec-gateway", "label": "🚪 安全閘門", "x": x_base + 220, "y": y_base, "w": 170})

    x_start = 430
    x_step = 210

    for i, a in enumerate(actions):
        col = i // 3
        row = i % 3
        x_pos = x_start + col * x_step
        y_pos = y_base + row * 110

        node_type_map = {
            "click":      "action-click",
            "text_input": "action-type",
            "page_load":  "action-wait-ui",
        }
        label_map = {
            "click":      f"🖱️ {a['desc']}",
            "text_input": f"⌨️ {a['desc']}",
            "page_load":  f"⏳ {a['desc']}",
        }

        nid += 1
        nodes.append({
            "id": f"n{nid}",
            "type": node_type_map.get(a["type"], "action-click"),
            "label": label_map.get(a["type"], a["desc"]),
            "x": x_pos, "y": y_pos, "w": 170,
            "metadata": {"timestamp": a["timestamp"], "diff_px": a["diff_px"], "source": "YouTube→Workflow"},
        })

    # Output nodes
    last_col = (len(actions) - 1) // 3 + 1
    nid += 1; nodes.append({"id": f"n{nid}", "type": "output-log",  "label": "📝 日誌記錄", "x": x_start + (last_col + 1) * x_step, "y": y_base + 0, "w": 140})
    nid += 1; nodes.append({"id": f"n{nid}", "type": "output-stats","label": "📊 統計埋點", "x": x_start + (last_col + 1) * x_step, "y": y_base + 120, "w": 140})

    # Auto-connect
    connections = []
    for i in range(len(nodes) - 1):
        connections.append({"from": nodes[i]["id"], "to": nodes[i + 1]["id"]})

    return {
        "generated_by": "ESP32 Agent · YouTube→Workflow Engine",
        "generated_at": datetime.now().isoformat(),
        "source": "模擬 Codex 教學片 (demo)",
        "total_frames_analyzed": 80,
        "total_actions_detected": len(actions),
        "nodes": nodes,
        "connections": connections,
    }


def main():
    print("╔══════════════════════════════════════════╗")
    print("║  🎬 YouTube→Workflow Pipeline Demo       ║")
    print("║  模擬: Codex 教學片 → 自動出 14 節點     ║")
    print("╚══════════════════════════════════════════╝\n")

    # Step 1: Frame-diff detection
    print("📸 Phase 1: Frame-Diff 動作檢測")
    for a in DEMO_ACTIONS:
        icon = {"click":"🖱️","text_input":"⌨️","page_load":"⏳"}[a["type"]]
        print(f"  {icon} [{a['timestamp']}] diff:{a['diff_px']:>6}px — {a['desc']}")

    # Step 2: Generate workflow
    print(f"\n🔀 Phase 2: 生成 Workflow...")
    workflow = generate_workflow(DEMO_ACTIONS)

    # Save
    output_path = ROOT / "youtube_workflow_demo.json"
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(workflow, f, ensure_ascii=False, indent=2)

    print(f"✅ Workflow 已儲存: {output_path}")
    print(f"   📊 {len(workflow['nodes'])} 節點 · {len(workflow['connections'])} 連線")

    # Stats
    types = {}
    for a in DEMO_ACTIONS:
        types[a["type"]] = types.get(a["type"], 0) + 1
    print(f"   🔍 動作分佈: {types}")
    print(f"   🎯 操作: {types.get('click',0)} 點擊 + {types.get('text_input',0)} 輸入 + {types.get('page_load',0)} 等待")
    print(f"   💰 Token: 0 (純本地 frame-diff + 模板匹配)")
    print(f"\n🎉 將 {output_path} 導入 Workflow Builder 即可執行")


if __name__ == "__main__":
    main()
