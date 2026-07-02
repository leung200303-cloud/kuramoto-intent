#!/usr/bin/env python3
"""
ESP32 Agent v1.0 — Vision Engine
=================================
Three-tier recognition pipeline:
  1. UIA (Windows UI Automation) — fastest, native controls
  2. Template Match (OpenCV) — known icons, self-healing cache
  3. Holo VLM (local llama-server) — universal fallback, semantic vision

Self-Healing Memory:
  VLM识别成功 → auto-crop icon → save to template_lib/ → next time direct match

Usage:
  from vision_engine import VisionRouter
  vr = VisionRouter()
  result = vr.find_element("登录按钮")
  vr.click(result)  # via ESP32 HID
"""

import os
import json
import time
import hashlib
from pathlib import Path
from datetime import datetime
from typing import Optional, Dict, Any, Tuple

import cv2
import numpy as np
from PIL import ImageGrab, Image

# ═══════════════════════════════════════════
# Config
# ═══════════════════════════════════════════
ROOT_DIR = Path(__file__).parent
TEMPLATE_DIR = ROOT_DIR / "template_lib"
TEMPLATE_INDEX = TEMPLATE_DIR / "index.json"
VLM_PORT = 1234  # Holo 3.1 llama-server
VLM_MODEL = "Holo-3.1-4B.Q8_0.gguf"

# ═══════════════════════════════════════════
# Tier 1: UIA Reader
# ═══════════════════════════════════════════

class UIAReader:
    """Windows UI Automation — read native control tree."""
    
    def __init__(self):
        import uiautomation as uia
        self.uia = uia
    
    def find_by_name(self, name: str, partial: bool = True) -> Optional[Dict]:
        """Find a UI element by name/text."""
        try:
            import uiautomation as uia
            if partial:
                control = uia.ControlFromCursor()
                # Search from desktop
                desktop = uia.GetRootControl()
                found = desktop.Control(SubName=name)
                if found.Exists(0, 0):
                    rect = found.BoundingRectangle
                    return {
                        "tier": "uia",
                        "name": found.Name,
                        "control_type": found.ControlTypeName,
                        "x": rect.left + rect.width() // 2,
                        "y": rect.top + rect.height() // 2,
                        "width": rect.width(),
                        "height": rect.height(),
                        "automation_id": found.AutomationId,
                    }
        except Exception:
            pass
        return None
    
    def find_by_type(self, control_type: str) -> list:
        """Find all controls of a specific type."""
        results = []
        try:
            import uiautomation as uia
            desktop = uia.GetRootControl()
            
            def walk(ctrl, depth=0):
                if depth > 10:
                    return
                try:
                    if ctrl.ControlTypeName == control_type:
                        rect = ctrl.BoundingRectangle
                        results.append({
                            "name": ctrl.Name,
                            "control_type": ctrl.ControlTypeName,
                            "x": rect.left + rect.width() // 2,
                            "y": rect.top + rect.height() // 2,
                        })
                    for child in ctrl.GetChildren():
                        walk(child, depth + 1)
                except:
                    pass
            
            walk(desktop)
        except Exception as e:
            pass
        return results
    
    def read_active_window(self) -> Dict:
        """Read all interactive elements in the active window."""
        try:
            import uiautomation as uia
            win = uia.GetForegroundControl()
            elements = []
            
            def walk(ctrl, depth=0):
                if depth > 8:
                    return
                try:
                    if ctrl.IsEnabled and ctrl.IsKeyboardFocusable or ctrl.ControlTypeName in (
                        'Button', 'Edit', 'Hyperlink', 'ListItem', 'CheckBox',
                        'ComboBox', 'MenuItem', 'TabItem', 'TreeItem'
                    ):
                        rect = ctrl.BoundingRectangle
                        elements.append({
                            "name": ctrl.Name or "",
                            "type": ctrl.ControlTypeName,
                            "x": rect.left + rect.width() // 2,
                            "y": rect.top + rect.height() // 2,
                            "width": rect.width(),
                            "height": rect.height(),
                        })
                    for child in ctrl.GetChildren():
                        walk(child, depth + 1)
                except:
                    pass
            
            walk(win)
            return {
                "window_title": win.Name,
                "element_count": len(elements),
                "elements": elements[:50],  # limit
            }
        except Exception as e:
            return {"error": str(e), "element_count": 0, "elements": []}


# ═══════════════════════════════════════════
# Tier 2: Template Matcher (OpenCV)
# ═══════════════════════════════════════════

class TemplateMatcher:
    """OpenCV template matching with self-healing icon cache."""
    
    def __init__(self):
        TEMPLATE_DIR.mkdir(parents=True, exist_ok=True)
        self.index = self._load_index()
    
    def _load_index(self) -> Dict:
        if TEMPLATE_INDEX.exists():
            try:
                return json.loads(TEMPLATE_INDEX.read_text(encoding='utf-8'))
            except:
                pass
        return {"icons": {}, "stats": {"total_matches": 0, "total_misses": 0}}
    
    def _save_index(self):
        TEMPLATE_INDEX.write_text(json.dumps(self.index, ensure_ascii=False, indent=2))
    
    def match(self, icon_name: str, screen_img=None, threshold: float = 0.75) -> Optional[Dict]:
        """Match an icon by name against the current screen (multi-scale)."""
        if icon_name not in self.index["icons"]:
            self.index["stats"]["total_misses"] += 1
            return None
        
        entry = self.index["icons"][icon_name]
        template_path = TEMPLATE_DIR / entry["file"]
        
        if not template_path.exists():
            del self.index["icons"][icon_name]
            self._save_index()
            return None
        
        template = cv2.imread(str(template_path))
        if template is None:
            return None
        
        if screen_img is None:
            screen_img = self._capture_screen()
        
        # Multi-scale matching (0.8x ~ 1.2x, handles icon size variations)
        best_val, best_loc, best_scale = -1, (0, 0), 1.0
        th, tw = template.shape[:2]
        
        for scale in [0.8, 0.9, 1.0, 1.1, 1.2]:
            try:
                scaled = cv2.resize(template, (int(tw*scale), int(th*scale)))
                if scaled.shape[0] > screen_img.shape[0] or scaled.shape[1] > screen_img.shape[1]:
                    continue
                result = cv2.matchTemplate(screen_img, scaled, cv2.TM_CCOEFF_NORMED)
                _, max_val, _, max_loc = cv2.minMaxLoc(result)
                if max_val > best_val:
                    best_val, best_loc, best_scale = max_val, max_loc, scale
            except:
                continue
        
        if best_val >= threshold:
            sh, sw = int(th*best_scale), int(tw*best_scale)
            center_x = best_loc[0] + sw // 2
            center_y = best_loc[1] + sh // 2
            
            # Update stats
            self.index["stats"]["total_matches"] += 1
            entry["last_match"] = datetime.now().isoformat()
            entry["match_count"] = entry.get("match_count", 0) + 1
            entry["last_scale"] = round(best_scale, 2)
            self._save_index()
            
            return {
                "tier": "template",
                "icon_name": icon_name,
                "confidence": round(float(best_val), 3),
                "x": center_x,
                "y": center_y,
                "width": sw,
                "height": sh,
                "scale": round(best_scale, 2),
            }
        
        self.index["stats"]["total_misses"] += 1
        return None
    
    def cache_icon(self, icon_name: str, region: Tuple[int, int, int, int], screen_img=None):
        """Store a new icon in the template library (self-healing, hash-dedup, LRU)."""
        x, y, w, h = region
        
        if screen_img is None:
            screen_img = self._capture_screen()
        
        # Crop the icon region
        icon_img = screen_img[y:y+h, x:x+w]
        if icon_img.size == 0:
            return False
        
        # Hash-based dedup
        icon_hash = hashlib.md5(icon_img.tobytes()).hexdigest()[:12]
        
        # Check if identical icon already cached
        for name, entry in list(self.index["icons"].items()):
            if entry.get("hash") == icon_hash:
                # Update existing entry (same icon, different name → merge)
                self.index["icons"][icon_name] = entry
                entry["aliases"] = entry.get("aliases", []) + [name]
                self._save_index()
                return True
        
        # LRU eviction: keep max 200 icons
        max_icons = 200
        if len(self.index["icons"]) >= max_icons:
            # Remove oldest (least recently matched)
            sorted_icons = sorted(
                self.index["icons"].items(),
                key=lambda x: x[1].get("last_match", x[1].get("added", "")),
            )
            for old_name, _ in sorted_icons[: max(1, len(sorted_icons) - max_icons + 1)]:
                old_file = TEMPLATE_DIR / self.index["icons"][old_name]["file"]
                if old_file.exists():
                    old_file.unlink()
                del self.index["icons"][old_name]
        
        # Generate safe filename
        safe_name = "".join(c if c.isalnum() or c in '_-' else '_' for c in icon_name)
        safe_name = safe_name[:40]
        filename = f"{safe_name}_{int(time.time())}.png"
        filepath = TEMPLATE_DIR / filename
        
        cv2.imwrite(str(filepath), icon_img)
        
        self.index["icons"][icon_name] = {
            "file": filename,
            "added": datetime.now().isoformat(),
            "last_match": datetime.now().isoformat(),
            "match_count": 1,
            "hash": icon_hash,
            "source": "vlm_cache",
            "region": [x, y, w, h],
        }
        self._save_index()
        return True
    
    def list_icons(self) -> list:
        return list(self.index["icons"].keys())
    
    def _capture_screen(self) -> np.ndarray:
        img = ImageGrab.grab()
        return cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)


# ═══════════════════════════════════════════
# Tier 3: Holo VLM Fallback
# ═══════════════════════════════════════════

class HoloVLM:
    """Holo 3.1 local VLM — universal semantic screen analysis."""
    
    def __init__(self, port: int = VLM_PORT, model: str = VLM_MODEL):
        self.port = port
        self.model = model
        self._available = None
    
    @property
    def available(self) -> bool:
        if self._available is None:
            self._available = self._check_server()
        return self._available
    
    def _check_server(self) -> bool:
        try:
            import urllib.request
            resp = urllib.request.urlopen(f'http://127.0.0.1:{self.port}/health', timeout=2)
            return resp.status == 200
        except:
            return False
    
    def analyze(self, prompt: str, region: Optional[Tuple[int,int,int,int]] = None) -> Dict:
        """
        Send screenshot to VLM for semantic analysis.
        
        Args:
            prompt: What to find (e.g., "登录按钮", "搜索框")
            region: Optional (x, y, w, h) to crop and send
        
        Returns:
            {"tier": "vlm", "description": "...", "confidence": 0.9, "x": int, "y": int}
        """
        import urllib.request
        import base64
        from io import BytesIO
        
        # Capture screen
        img = ImageGrab.grab()
        if region:
            img = img.crop(region)
        
        # Encode to base64
        buf = BytesIO()
        img.save(buf, format='PNG')
        img_b64 = base64.b64encode(buf.getvalue()).decode()
        
        # Build VLM request
        payload = {
            "model": self.model,
            "messages": [{
                "role": "user",
                "content": [
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/png;base64,{img_b64}"}
                    },
                    {
                        "type": "text",
                        "text": (
                            f"你在這個屏幕截圖中尋找: \"{prompt}\"。"
                            f"如果找到，請返回 JSON 格式: "
                            f'{{"found":true,"label":"元素名稱","x":中心x坐標,"y":中心y坐標,"width":寬度,"height":高度}}'
                            f"如果找不到，返回: {{\"found\":false}}"
                            f"只返回 JSON，不要其他文字。"
                        )
                    }
                ]
            }],
            "max_tokens": 500,
            "temperature": 0.1,
        }
        
        try:
            data = json.dumps(payload).encode()
            req = urllib.request.Request(
                f'http://127.0.0.1:{self.port}/v1/chat/completions',
                data=data,
                headers={'Content-Type': 'application/json'}
            )
            resp = urllib.request.urlopen(req, timeout=30)
            result = json.loads(resp.read())
            
            content = result['choices'][0]['message']['content']
            
            # Extract JSON from response (may have markdown wrapper)
            if '```json' in content:
                content = content.split('```json')[1].split('```')[0]
            elif '```' in content:
                content = content.split('```')[1].split('```')[0]
            
            parsed = json.loads(content.strip())
            
            if parsed.get('found'):
                return {
                    "tier": "vlm",
                    "label": parsed.get('label', prompt),
                    "confidence": 0.85,
                    "x": int(parsed['x']),
                    "y": int(parsed['y']),
                    "width": parsed.get('width', 50),
                    "height": parsed.get('height', 30),
                }
            return {"tier": "vlm", "found": False}
            
        except Exception as e:
            return {"tier": "vlm", "error": str(e), "found": False}


# ═══════════════════════════════════════════
# Vision Router — Orchestrator
# ═══════════════════════════════════════════

class VisionRouter:
    """
    Three-tier vision router:
      Tier 1 → UIA (fast, native controls)
      Tier 2 → Template Match (known icons, self-healing cache)
      Tier 3 → Holo VLM (universal fallback)
    
    Self-healing: VLM success → auto-cache icon → next time Tier 2 hits.
    """
    
    def __init__(self, enable_vlm: bool = True):
        self.uia = UIAReader()
        self.matcher = TemplateMatcher()
        self.vlm = HoloVLM() if enable_vlm else None
        self.stats = {"uia": 0, "template": 0, "vlm": 0, "miss": 0}
        # Idle sleep state (vision_engine.py idle_sleep)
        self._last_call_time = time.time()
        self._enable_vlm = enable_vlm
        self._vlm_unloaded = False

    def idle_sleep(self, idle_threshold: float = 60.0) -> bool:
        """
        Unload VLM model to free VRAM after continuous idle period.
        The model is auto-reloaded on the next find() call.

        Call this periodically from a background timer / event loop.
        Returns True if the model was unloaded this call.

        Args:
            idle_threshold: Seconds of inactivity before unloading (default 60)
        """
        if self.vlm is None:
            return False
        now = time.time()
        if now - self._last_call_time >= idle_threshold:
            self.vlm = None        # Release VLM reference → frees VRAM
            self._vlm_unloaded = True
            return True
        return False

    def _ensure_vlm(self):
        """Auto-reload VLM if it was unloaded by idle_sleep()."""
        if self._vlm_unloaded and self._enable_vlm and self.vlm is None:
            self.vlm = HoloVLM()
            self._vlm_unloaded = False

    def find(self, target: str, enable_vlm: bool = True) -> Optional[Dict]:
        """
        Find a UI element by name/description.
        Auto-routes through the 3-tier pipeline.

        Note: if the VLM model was previously unloaded by idle_sleep(),
        it is automatically reloaded here.

        Args:
            target: Element to find (e.g., "登录", "提交按钮", "搜索框")
            enable_vlm: Allow VLM fallback (set False to save GPU)

        Returns:
            {"tier": "uia|template|vlm", "x": int, "y": int, ...}
        """
        self._last_call_time = time.time()
        self._ensure_vlm()

        # Tier 1: UIA
        result = self.uia.find_by_name(target, partial=True)
        if result:
            self.stats["uia"] += 1
            result["tier"] = "uia"
            return result
        
        # Tier 2: Template Match
        result = self.matcher.match(target)
        if result:
            self.stats["template"] += 1
            return result
        
        # Tier 3: VLM
        if enable_vlm and self.vlm and self.vlm.available:
            result = self.vlm.analyze(target)
            if result.get("found"):
                self.stats["vlm"] += 1
                
                # Self-healing: cache the VLM result
                x, y = result.get('x', 0), result.get('y', 0)
                w, h = result.get('width', 60), result.get('height', 30)
                self.matcher.cache_icon(
                    target,
                    (max(0, x - w//2), max(0, y - h//2), w, h)
                )
                return result
            
            self.stats["miss"] += 1
            return {"tier": "vlm", "found": False, "target": target}
        
        self.stats["miss"] += 1
        return None
    
    def read_screen(self) -> Dict:
        """Read all interactive elements on screen (UIA + quick scan)."""
        return self.uia.read_active_window()
    
    def get_stats(self) -> Dict:
        """Get vision pipeline statistics."""
        total = sum(self.stats.values())
        return {
            **self.stats,
            "total": total,
            "template_lib_size": len(self.matcher.list_icons()),
            "vlm_available": self.vlm.available if self.vlm else False,
            "hit_rate": round((self.stats["uia"] + self.stats["template"]) / max(total, 1) * 100, 1),
        }


# ═══════════════════════════════════════════
# Integration helper — convert vision result to HID actions
# ═══════════════════════════════════════════

def vision_to_hid_actions(result: Dict) -> list:
    """
    Convert a vision result into HID action commands.
    
    Returns list of (action_type, params) tuples ready for ESP32HID.
    """
    if not result or result.get("found") == False:
        return [("error", {"msg": "target not found"})]
    
    x, y = result.get("x", 0), result.get("y", 0)
    actions = []
    
    # Move mouse to target center
    actions.append(("move", {"dx": x - 960, "dy": y - 540}))  # approximate center
    
    # Click
    actions.append(("click", {"btn": "left"}))
    
    return actions


# ═══════════════════════════════════════════
# Self-test
# ═══════════════════════════════════════════
if __name__ == "__main__":
    print("=== Vision Engine Self-Test ===\n")
    
    vr = VisionRouter(enable_vlm=False)
    
    # Test 1: UIA
    print("[TEST 1] UIA Read Active Window")
    screen = vr.read_screen()
    print(f"  Window: {screen.get('window_title', 'N/A')}")
    print(f"  Elements: {screen.get('element_count', 0)}")
    if screen.get('elements'):
        for el in screen['elements'][:5]:
            print(f"    [{el['type']}] {el['name'][:30]}")
    
    # Test 2: Template Match
    print(f"\n[TEST 2] Template Library: {len(vr.matcher.list_icons())} icons")
    
    # Test 3: Stats
    print(f"\n[TEST 3] Pipeline Stats:")
    stats = vr.get_stats()
    print(f"  UIA: {stats['uia']} | Template: {stats['template']} | VLM: {stats['vlm']} | Miss: {stats['miss']}")
    print(f"  Template lib: {stats['template_lib_size']} icons")
    print(f"  VLM available: {stats['vlm_available']}")
    
    print("\n=== Vision Engine Ready ===")
