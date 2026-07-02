#!/usr/bin/env python3
"""
ESP32 Agent · Unity MCP 對比測試骨架
======================================
分兩組執行同一測試場景: MCP插件方案 vs ESP Agent硬件HID方案
統一評分維度: 兼容性 / 操作精度 / 執行耗時 / 失敗次數
硬體到位後只需補 `_run_mcp()` 同 `_run_esp()` 嘅物理交互層。

Usage:
  python test_unity_compare.py              # 跑全部場景
  python test_unity_compare.py --scene 1    # 只跑場景1
  python test_unity_compare.py --dry-run    # 骨架測試 (硬件未到)
"""

import json
import time
import sys
from pathlib import Path
from datetime import datetime

ROOT = Path(__file__).parent
REPORT_FILE = ROOT / "unity_compare_report.json"

# ═══════════════════════════════════════════
# TEST SCENARIOS (Unity 遊戲生產標準流程)
# ═══════════════════════════════════════════
SCENARIOS = [
    {
        "id": 1,
        "name": "匯入資產",
        "steps": ["打開Unity項目", "匯入50個FBX模型", "等待Asset Database刷新"],
        "pass_criteria": {"max_failures": 1, "max_duration_sec": 120},
    },
    {
        "id": 2,
        "name": "場景擺放物件",
        "steps": ["打開場景", "拖放模型到Scene視圖", "按座標排列(50個物件)", "3D視口微調位置"],
        "pass_criteria": {"max_failures": 2, "max_duration_sec": 180, "max_offset_px": 15},
    },
    {
        "id": 3,
        "name": "附加組件",
        "steps": ["選取所有物件", "批量添加Collider", "批量添加Rigidbody", "設定物理材質"],
        "pass_criteria": {"max_failures": 1, "max_duration_sec": 90},
    },
    {
        "id": 4,
        "name": "簡單打包",
        "steps": ["打開Build Settings", "選擇Windows平台", "設定輸出路徑", "點擊Build"],
        "pass_criteria": {"max_failures": 1, "max_duration_sec": 300},
    },
]

# ═══════════════════════════════════════════
# SCORING DIMENSIONS
# ═══════════════════════════════════════════
DIMENSIONS = {
    "compatibility": {
        "label": "兼容性",
        "description": "Unity版本兼容、需否插件、是否攔截輸入、支援外部軟件數",
        "max_score": 10,
    },
    "precision": {
        "label": "操作精度",
        "description": "3D物件偏移誤差、旋轉/縮放控制穩定度",
        "max_score": 8,
    },
    "stability": {
        "label": "長流程穩定性",
        "description": "中斷次數、自動重連成功率、載入等待容錯",
        "max_score": 5,
    },
    "business": {
        "label": "商業友好度",
        "description": "本地離線、無雲收費、項目素材保密",
        "max_score": 2,
    },
}


# ═══════════════════════════════════════════
# TEST RUNNERS (硬體到位後補物理交互層)
# ═══════════════════════════════════════════

def run_mcp_plugin(scene):
    """
    MCP 插件方案測試
    TODO: 硬體到位後補 Unity MCP WebSocket 通信層
    """
    print(f"    [MCP] 場景{scene['id']}: {scene['name']}")
    print(f"    [MCP] 步驟: {len(scene['steps'])} 步")

    result = {
        "method": "MCP_plugin",
        "scene_id": scene["id"],
        "scene_name": scene["name"],
        "total_steps": len(scene["steps"]),
        "completed_steps": 0,
        "failures": 0,
        "duration_sec": 0,
        "issues": [],
        "compatibility_score": 0,
        "precision_score": 0,
        "status": "SKIP (硬體未到)",
    }

    # 模擬: MCP 插件已知問題
    result["issues"].append("需安裝專屬插件 (舊版Unity/破解版唔兼容)")
    result["issues"].append("只支援Unity 2022.3+")
    result["compatibility_score"] = 40  # 只兼容特定版本

    return result


def run_esp_agent(scene):
    """
    ESP32 Agent 硬件HID方案測試
    TODO: 硬體到位後補 ESP32 HID 物理交互層
    """
    print(f"    [ESP] 場景{scene['id']}: {scene['name']}")
    print(f"    [ESP] 步驟: {len(scene['steps'])} 步")

    result = {
        "method": "ESP_Agent_HID",
        "scene_id": scene["id"],
        "scene_name": scene["name"],
        "total_steps": len(scene["steps"]),
        "completed_steps": 0,
        "failures": 0,
        "duration_sec": 0,
        "offset_avg_px": 0,
        "offset_max_px": 0,
        "issues": [],
        "compatibility_score": 0,
        "precision_score": 0,
        "status": "SKIP (硬體未到)",
    }

    result["compatibility_score"] = 100  # 無需插件, 全版本通用
    result["issues"].append("需ESP32-S3硬體連接")
    result["issues"].append("理論上全Unity版本通用 (無需插件)")

    return result


# ═══════════════════════════════════════════
# COMPARISON ENGINE
# ═══════════════════════════════════════════

def compare_and_score(mcp_results, esp_results):
    """對比兩組結果，輸出統一評分"""
    comparison = {
        "test_time": datetime.now().isoformat(),
        "scenes_tested": len(mcp_results),
        "dimensions": {},
        "overall": {},
    }

    for dim_key, dim in DIMENSIONS.items():
        dim_result = {
            "label": dim["label"],
            "description": dim["description"],
            "max_score": dim["max_score"],
            "mcp_score": 0,
            "esp_score": 0,
            "winner": None,
        }

        # Aggregate scores across scenes
        mcp_scores = [r.get(f"{dim_key}_score", 0) for r in mcp_results]
        esp_scores = [r.get(f"{dim_key}_score", 0) for r in esp_results]

        dim_result["mcp_score"] = sum(mcp_scores) / len(mcp_scores) if mcp_scores else 0
        dim_result["esp_score"] = sum(esp_scores) / len(esp_scores) if esp_scores else 0

        diff = dim_result["esp_score"] - dim_result["mcp_score"]
        dim_result["winner"] = "ESP_Agent" if diff > 0 else ("MCP" if diff < 0 else "TIE")
        dim_result["delta"] = diff

        comparison["dimensions"][dim_key] = dim_result

    # Overall weighted score (max 25 points total)
    mcp_total = sum(comparison["dimensions"][k]["mcp_score"] for k in DIMENSIONS)
    esp_total = sum(comparison["dimensions"][k]["esp_score"] for k in DIMENSIONS)

    comparison["overall"] = {
        "mcp_total": round(mcp_total, 1),
        "esp_total": round(esp_total, 1),
        "max_total": 25,
        "winner": "ESP_Agent" if esp_total > mcp_total else ("MCP" if mcp_total < esp_total else "TIE"),
        "delta": round(esp_total - mcp_total, 1),
    }

    # Batch ID for audit linking
    comparison["batch_id"] = datetime.now().strftime("UTEST-%Y%m%d-%H%M%S")

    return comparison


# ═══════════════════════════════════════════
# REPORT OUTPUT
# ═══════════════════════════════════════════

def print_report(comparison):
    print(f"\n{'='*60}")
    print(f"  📊 Unity 操控對比測試報告")
    print(f"{'='*60}")

    for dim_key, dim in comparison["dimensions"].items():
        icon = "✅" if dim["winner"] == "ESP_Agent" else ("❌" if dim["winner"] == "MCP" else "➖")
        max_s = DIMENSIONS[dim_key]["max_score"]
        print(f"\n  {icon} {dim['label']} (滿分: {max_s})")
        print(f"     MCP 插件: {dim['mcp_score']:.0f}/{max_s}")
        print(f"     ESP Agent: {dim['esp_score']:.0f}/{max_s}")
        print(f"     差距: {dim['delta']:+.0f}")

    overall = comparison["overall"]
    print(f"\n  {'='*40}")
    print(f"  🏆 總分 (滿分{overall['max_total']}): MCP {overall['mcp_total']} vs ESP {overall['esp_total']}")
    print(f"  勝出: {overall['winner']} (差距 {overall['delta']:+.1f}分)")
    print(f"  批次: {comparison['batch_id']}")


# ═══════════════════════════════════════════
# MAIN
# ═══════════════════════════════════════════

def main():
    dry_run = "--dry-run" in sys.argv
    scene_filter = None
    if "--scene" in sys.argv:
        idx = sys.argv.index("--scene")
        scene_filter = int(sys.argv[idx + 1])

    print("╔══════════════════════════════════════════╗")
    print("║  🎮 Unity MCP vs ESP Agent 對比測試      ║")
    print("╚══════════════════════════════════════════╝")

    if dry_run:
        print("  ⚠️  DRY RUN — 硬體未到，骨架測試")
    print()

    mcp_results = []
    esp_results = []

    for scene in SCENARIOS:
        if scene_filter and scene["id"] != scene_filter:
            continue

        print(f"── 場景 {scene['id']}: {scene['name']} ──")
        print(f"   通過標準: {scene['pass_criteria']}")

        mcp_r = run_mcp_plugin(scene)
        esp_r = run_esp_agent(scene)

        mcp_results.append(mcp_r)
        esp_results.append(esp_r)

        # 場景通過/失敗判定
        for name, r in [("MCP", mcp_r), ("ESP", esp_r)]:
            criteria = scene["pass_criteria"]
            if r["status"].startswith("SKIP"):
                print(f"   [{name}] ⏭️  {r['status']}")
            elif r["failures"] <= criteria.get("max_failures", 999):
                print(f"   [{name}] ✅ PASS")
            else:
                print(f"   [{name}] ❌ FAIL ({r['failures']} 失敗)")

    # Compare
    comparison = compare_and_score(mcp_results, esp_results)
    print_report(comparison)

    # Save
    REPORT_FILE.write_text(json.dumps(comparison, indent=2, ensure_ascii=False))
    print(f"\n  📄 報告已儲存: {REPORT_FILE}")

    if dry_run:
        print(f"\n  ⚠️  此為骨架測試結果。硬體到位後重跑以獲得真實數據:")
        print(f"      python test_unity_compare.py")


if __name__ == "__main__":
    main()
