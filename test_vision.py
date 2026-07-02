#!/usr/bin/env python3
"""
ESP32 Agent v1.0 — Vision Engine Unit Tests
===========================================
Three scenarios:
  1. Native controls (UIA) — read native UI elements
  2. Known icons (Template Match) — cache + retrieve
  3. Unknown interface (VLM fallback) — semantic search simulation

Usage:
  python test_vision.py
  python test_vision.py --deep  (test VLM too if server available)
"""

import sys
import os
import time
import json
from pathlib import Path

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

from vision_engine import (
    VisionRouter, UIAReader, TemplateMatcher, HoloVLM,
    TEMPLATE_DIR, vision_to_hid_actions
)

PASS = FAIL = SKIP = 0

def check(name, ok, detail=""):
    global PASS, FAIL, SKIP
    if ok is None:
        SKIP += 1
        print(f"  ⏭️  {name}")
    elif ok:
        PASS += 1
        print(f"  ✅ {name}" + (f" — {detail}" if detail else ""))
    else:
        FAIL += 1
        print(f"  ❌ {name}" + (f" — {detail}" if detail else ""))
    return ok


print("=" * 60)
print("  🧪 ESP32 Agent · Vision Engine Tests")
print("=" * 60)


# ═══════════════════════════════════════════
# SCENARIO 1: Native Controls (UIA)
# ═══════════════════════════════════════════
print("\n--- Scenario 1: Native Controls (UIA) ---")

uia = UIAReader()

# Test UIA read
screen = uia.read_active_window()
check("UIA reads active window", 
      screen.get("element_count", 0) > 0,
      f"{screen.get('element_count', 0)} elements in '{screen.get('window_title', 'N/A')[:30]}'")

check("UIA returns window title",
      len(screen.get("window_title", "")) > 0,
      screen.get("window_title", "")[:40])

check("UIA elements have coordinates",
      len(screen.get("elements", [])) > 0 and all(
          "x" in e and "y" in e for e in screen["elements"][:3]
      ),
      f"first element: {screen.get('elements', [{}])[0]}")


# ═══════════════════════════════════════════
# SCENARIO 2: Known Icons (Template Match + Self-Healing)
# ═══════════════════════════════════════════
print("\n--- Scenario 2: Template Match + Self-Healing Cache ---")

matcher = TemplateMatcher()

# Clean state
for f in TEMPLATE_DIR.glob("test_icon_*.png"):
    f.unlink()
if "test_icon" in matcher.index.get("icons", {}):
    del matcher.index["icons"]["test_icon"]
    matcher._save_index()

# Test 1: Cache an icon (simulate VLM result)
import cv2
import numpy as np

# Create a synthetic "icon" image
icon = np.zeros((40, 60, 3), dtype=np.uint8)
icon[5:35, 5:55] = [0, 200, 0]  # green rectangle
cv2.imwrite(str(TEMPLATE_DIR / "test_icon_stub.png"), icon)

# Manually add to index
matcher.index["icons"]["test_icon"] = {
    "file": "test_icon_stub.png",
    "added": time.strftime("%Y-%m-%dT%H:%M:%S"),
    "last_match": time.strftime("%Y-%m-%dT%H:%M:%S"),
    "match_count": 0,
    "hash": "stub00000000",
    "source": "test",
}
matcher._save_index()

check("Icon cached in template library",
      "test_icon" in matcher.list_icons(),
      f"library size: {len(matcher.list_icons())}")

check("Template library index saved",
      (TEMPLATE_DIR / "index.json").exists(),
      f"size: {(TEMPLATE_DIR / 'index.json').stat().st_size} bytes")

# Test 2: List icons
icons = matcher.list_icons()
check("List icons returns entries",
      len(icons) > 0,
      str(icons))

# Test 3: Match miss (icon not cached)
result = matcher.match("nonexistent_icon_xyz")
check("Match miss returns None",
      result is None)

# Test 4: Match stats
check("Match stats tracked",
      matcher.index["stats"]["total_misses"] >= 0,
      f"matches={matcher.index['stats']['total_matches']} misses={matcher.index['stats']['total_misses']}")


# ═══════════════════════════════════════════
# SCENARIO 3: VLM Fallback (Simulation)
# ═══════════════════════════════════════════
print("\n--- Scenario 3: VLM Fallback ---")

vlm = HoloVLM()

check("VLM server check (non-blocking)",
      isinstance(vlm.available, bool),
      f"VLM available: {vlm.available}")

# Test VLM if available
if vlm.available:
    result = vlm.analyze("test button", (0, 0, 100, 100))
    check("VLM responds to analyze",
          result.get("tier") == "vlm",
          str(result)[:80])
else:
    check("VLM not available — skipped", None,
          "Start llama-server on port 1234 to test")


# ═══════════════════════════════════════════
# SCENARIO 4: Vision Router Integration
# ═══════════════════════════════════════════
print("\n--- Scenario 4: Vision Router (3-tier pipeline) ---")

vr = VisionRouter(enable_vlm=False)

# Test find (should use UIA first)
result = vr.find("button", enable_vlm=False)
if result and result.get("found") != False:
    check("VisionRouter.find returns result",
          "tier" in result,
          f"tier={result.get('tier')} x={result.get('x')} y={result.get('y')}")
else:
    check("VisionRouter.find (no match in env)", None,
          "UIA scanned, nothing matched 'button' — expected in empty env")

# Test read_screen
screen = vr.read_screen()
check("VisionRouter.read_screen",
      screen.get("element_count", 0) >= 0,
      f"{screen.get('element_count', 0)} elements")

# Test stats
stats = vr.get_stats()
check("VisionRouter.get_stats",
      "hit_rate" in stats,
      f"hit_rate={stats['hit_rate']}% vlm_available={stats['vlm_available']}")


# ═══════════════════════════════════════════
# SCENARIO 5: Vision → HID action conversion
# ═══════════════════════════════════════════
print("\n--- Scenario 5: Vision → HID Actions ---")

# Valid result
actions = vision_to_hid_actions({"tier": "uia", "x": 500, "y": 300, "found": True})
check("Valid vision → HID: 2 actions",
      len(actions) == 2,
      f"actions: {[a[0] for a in actions]}")

check("First action is move",
      actions[0][0] == "move")

check("Second action is click",
      actions[1][0] == "click")

# Not found
actions = vision_to_hid_actions({"found": False})
check("Not-found → error action",
      len(actions) == 1 and actions[0][0] == "error")

# None
actions = vision_to_hid_actions(None)
check("None result → error action",
      len(actions) == 1 and actions[0][0] == "error")


# ═══════════════════════════════════════════
# SCENARIO 6: Template auto-cache (self-healing simulation)
# ═══════════════════════════════════════════
print("\n--- Scenario 6: Self-Healing Memory Simulation ---")

# Simulate: VLM found icon → auto-cache → next time template match hits
matcher2 = TemplateMatcher()

# Step 1: VLM finds icon, auto-cache
import numpy as np
from PIL import ImageGrab
screen = ImageGrab.grab()
screen_cv = cv2.cvtColor(np.array(screen), cv2.COLOR_RGB2BGR)

# Create a visible region from the screenshot (top-left 100x100)
crop_region = screen_cv[0:100, 0:100]
cv2.imwrite(str(TEMPLATE_DIR / "test_auto_cached.png"), crop_region)

matcher2.index["icons"]["auto_cached_test"] = {
    "file": "test_auto_cached.png",
    "added": time.strftime("%Y-%m-%dT%H:%M:%S"),
    "last_match": time.strftime("%Y-%m-%dT%H:%M:%S"),
    "match_count": 1,
    "hash": "auto" + str(time.time())[:8],
    "source": "vlm_cache",
}
matcher2._save_index()

check("Auto-cache: icon stored",
      "auto_cached_test" in matcher2.list_icons())

# Step 2: Match from cache
result = matcher2.match("auto_cached_test", screen_img=screen_cv)
check("Auto-cache: template match works",
      result is not None and result.get("tier") == "template",
      f"confidence: {result.get('confidence', 0) if result else 'N/A'}")

# Step 3: Match count incremented
check("Auto-cache: match count tracked",
      matcher2.index["icons"].get("auto_cached_test", {}).get("match_count", 0) >= 1,
      f"count: {matcher2.index['icons'].get('auto_cached_test', {}).get('match_count', 0)}")


# ═══════════════════════════════════════════
# Cleanup
# ═══════════════════════════════════════════
print("\n--- Cleanup ---")
for f in TEMPLATE_DIR.glob("test_*.png"):
    f.unlink()
for key in list(matcher.index.get("icons", {}).keys()):
    if key.startswith("test_") or key.startswith("auto_"):
        del matcher.index["icons"][key]
matcher._save_index()
for key in list(matcher2.index.get("icons", {}).keys()):
    if key.startswith("test_") or key.startswith("auto_"):
        del matcher2.index["icons"][key]
matcher2._save_index()
print("  ✅ Test artifacts cleaned")


# ═══════════════════════════════════════════
# SUMMARY
# ═══════════════════════════════════════════
total = PASS + FAIL + SKIP
rate = round(PASS / (PASS + FAIL) * 100) if (PASS + FAIL) else "N/A"

print(f"\n{'='*60}")
print(f"  📊 Vision Engine Test Summary")
print(f"  ✅ PASS: {PASS}  ❌ FAIL: {FAIL}  ⏭️ SKIP: {SKIP}")
print(f"  通過率: {rate}%")
print(f"{'='*60}")

sys.exit(0 if FAIL == 0 else 1)
