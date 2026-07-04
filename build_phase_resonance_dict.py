#!/usr/bin/env python3
"""Build phase_resonance_dict.json from existing semantic_primitives.json

P2 helper: synthesize phase spectrum signatures from existing data.
Each primitive's decodable text → stable phase angles + frequency spectrum.
"""
import json
import os
import hashlib
import math
import numpy as np

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PRIMITIVES_PATH = os.path.join(BASE_DIR, 'template_lib', 'semantic_primitives.json')
OUTPUT_PATH = os.path.join(BASE_DIR, 'template_lib', 'phase_resonance_dict.json')

# Unicode CJK base
CJK_BASE = 0x4E00

# Category → center frequency mapping (Hz)
CATEGORY_FREQ_MAP = {
    "command":        {"center": 12.0, "spread": 3.0, "band": "alpha"},
    "chat":           {"center": 18.0, "spread": 5.0, "band": "alpha-beta"},
    "tone":           {"center": 10.0, "spread": 2.0, "band": "alpha"},
    "casual_command": {"center": 15.0, "spread": 4.0, "band": "alpha-beta"},
    "reply_ack":      {"center": 11.0, "spread": 2.5, "band": "alpha"},
    "reply_status":   {"center": 13.0, "spread": 3.0, "band": "alpha"},
    "reply_query":    {"center": 20.0, "spread": 6.0, "band": "beta"},
    "reply_casual":   {"center": 14.0, "spread": 4.0, "band": "alpha-beta"},
}


def compute_phase_signature(text: str, n_angles: int = 8) -> list:
    """Convert text characters to stable phase angles in [0, 2π)."""
    chars = [c for c in text if '\u4e00' <= c <= '\u9fff']
    if not chars:
        # Fallback via hash
        h = hashlib.sha256(text.encode()).digest()
        return [((h[i] % 255) / 255.0) * 2.0 * math.pi for i in range(min(n_angles, len(h)))]
    
    angles = []
    for i, c in enumerate(chars):
        code = ord(c) - CJK_BASE
        angle = (code / 20992.0) * 2.0 * math.pi
        # Add small stable perturbation per position
        angle += (i * 0.1) % (2.0 * math.pi)
        angles.append(angle % (2.0 * math.pi))
    
    # Pad or truncate to n_angles
    while len(angles) < n_angles:
        angles.append((angles[-1] + 0.5) % (2.0 * math.pi) if angles else 0.0)
    return angles[:n_angles]


def compute_freq_spectrum(text: str, center_freq: float, spread: float, n_freqs: int = 6) -> list:
    """Generate stable frequency spectrum from text + center frequency."""
    chars = [c for c in text if '\u4e00' <= c <= '\u9fff']
    if not chars:
        return [center_freq + spread * (i / n_freqs - 0.5) for i in range(n_freqs)]
    
    freqs = []
    n = len(chars)
    for i in range(n_freqs):
        idx = int(i * n / n_freqs) % n
        char_offset = (ord(chars[idx]) % 100) / 100.0  # 0..1
        freq = center_freq + spread * (char_offset - 0.5)
        freqs.append(round(freq, 2))
    return freqs


def compute_band_power(category: str, confidence: float) -> dict:
    """Compute band power distribution from category and confidence."""
    band_info = CATEGORY_FREQ_MAP.get(category, {"center": 15.0, "spread": 5.0, "band": "alpha"})
    base_band = band_info["band"]
    
    # Distribute power across bands
    if base_band == "alpha":
        alpha = 0.6 + 0.3 * confidence
        beta = 0.3 - 0.2 * confidence
        gamma = 0.1 - 0.1 * confidence
    elif base_band == "beta":
        alpha = 0.2 + 0.1 * confidence
        beta = 0.6 + 0.2 * confidence
        gamma = 0.2 - 0.1 * confidence
    elif base_band == "alpha-beta":
        alpha = 0.4 + 0.2 * confidence
        beta = 0.4 + 0.2 * confidence
        gamma = 0.2 - 0.1 * confidence
    else:
        alpha = 0.4
        beta = 0.4
        gamma = 0.2
    
    # Normalize
    total = alpha + beta + gamma
    return {
        "alpha": round(alpha / total, 4),
        "beta": round(beta / total, 4),
        "gamma": round(gamma / total, 4),
    }


def main():
    print(f"[build] Loading primitives from {PRIMITIVES_PATH}")
    with open(PRIMITIVES_PATH, 'r', encoding='utf-8') as f:
        primitives = json.load(f)
    
    print(f"[build] Loaded {len(primitives)} primitives")
    
    # Group by category
    groups = {}
    for p in primitives:
        cat = p.get("category", "unknown")
        if cat not in groups:
            groups[cat] = []
        groups[cat].append(p)
    
    print(f"[build] Found categories: {list(groups.keys())}")
    
    # Build resonance dict
    resonance_dict = {
        "version": "1.0",
        "description": "30條語義原語嘅穩定相位頻譜簽名",
        "generated_by": "build_phase_resonance_dict.py (P2 helper)",
        "category_groups": {},
    }
    
    for cat, items in groups.items():
        band_info = CATEGORY_FREQ_MAP.get(cat, {"center": 15.0, "spread": 5.0, "band": "mixed"})
        
        # Compute category-level stats
        confidences = [p.get("semantic_profile", {}).get("confidence", 0.5) for p in items]
        r_mean = round(sum(confidences) / len(confidences), 4) if confidences else 0.5
        
        # Check if any primitive has this category label mapping
        cat_primitives = []
        for p in items:
            decoded = p.get("semantic_profile", {}).get("decoded", p.get("primitive", ""))
            conf = p.get("semantic_profile", {}).get("confidence", 0.5)
            phase_hash = p.get("phase_hash", 0)
            
            phase_sig = compute_phase_signature(decoded)
            freq_spec = compute_freq_spectrum(decoded, band_info["center"], band_info["spread"])
            band_power = compute_band_power(cat, conf)
            
            cat_primitives.append({
                "primitive": p["primitive"],
                "decoded": decoded,
                "R_stable": round(conf, 4),
                "phase_hash": phase_hash,
                "phase_signature": [round(a, 6) for a in phase_sig],
                "freq_spectrum": freq_spec,
                "band_power": band_power,
            })
        
        avg_band_power = compute_band_power(cat, r_mean)
        
        cat_group = {
            "R_mean": r_mean,
            "band_power": avg_band_power,
            "center_freq": band_info["center"],
            "freq_spread": band_info["spread"],
            "dominant_band": band_info["band"],
            "n_primitives": len(items),
            "primitives": cat_primitives,
        }
        resonance_dict["category_groups"][cat] = cat_group
        
        print(f"  [{cat:20s}] R_mean={r_mean:.4f}  band={band_info['band']:12s}  "
              f"n={len(items):2d}  freq={band_info['center']:.1f}±{band_info['spread']:.1f}")
    
    # Ensure directory exists
    os.makedirs(os.path.dirname(OUTPUT_PATH), exist_ok=True)
    
    with open(OUTPUT_PATH, 'w', encoding='utf-8') as f:
        json.dump(resonance_dict, f, ensure_ascii=False, indent=2)
    
    print(f"\n[build] ✓ Written to {OUTPUT_PATH}")
    print(f"[build]   Categories: {len(groups)}")
    print(f"[build]   Total primitives: {len(primitives)}")
    
    total_phases = sum(
        len(p["phase_signature"])
        for g_name, g_data in resonance_dict["category_groups"].items()
        for p in g_data["primitives"]
    )
    print(f"[build]   Total phase angles: {total_phases}")


if __name__ == '__main__':
    main()
