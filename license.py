#!/usr/bin/env python3
"""
ESP32 Agent License Module v1.0
================================
License key generator, validator, and encrypted storage.
Uses HMAC-SHA256 signing with on-device validation.

License key format:  ESP32-XXXX-XXXX-XXXX-XXXX
Tiers:               Basic (free, single COM port) / Pro (full features)
Storage:             E:/hermes-visual-demo/.license (XOR-encrypted JSON)

Secret key is embedded. Device ID = MAC address (hex).
"""

import hmac
import hashlib
import json
import os
import base64
import platform
import uuid
import time
from datetime import datetime, timedelta
from pathlib import Path

# ─────────────────────────────────────────────
# CONSTANTS
# ─────────────────────────────────────────────
SECRET = b"hermes-esp32-license-v1-secret-2025#secure!"
SALT = b"esp32-agent-license-salt-2025"
LICENSE_FILE = Path(__file__).parent / ".license"
TIER_BASIC = "Basic"
TIER_PRO = "Pro"

# Basic tier restrictions
BASIC_MAX_COM_PORTS = 1
BASIC_DAYS = 36500  # ~100 years = permanent

# License key layout (after "ESP32-" prefix, 16 hex chars):
#   bits 0-3:   tier (0x0=Basic, 0x1=Pro)
#   bits 4-31:  days since 2025-01-01 (28 bits)
#   bits 32-63: HMAC-SHA256 truncation first 32 bits (8 hex)
EPOCH = datetime(2025, 1, 1)


# ═══════════════════════════════════════════════
# DEVICE ID
# ═══════════════════════════════════════════════
def get_device_id() -> str:
    """Get device MAC address as 12-char hex string. Fallback to UUID node."""
    try:
        import psutil
        # Prefer the first non-loopback MAC
        for iface in psutil.net_if_addrs().values():
            for addr in iface:
                if addr.family == 17:  # AF_PACKET
                    mac = addr.address.replace(":", "").replace("-", "").lower()
                    if mac and mac != "000000000000":
                        return mac
    except ImportError:
        pass

    # Fallback: uuid.getnode()
    mac_int = uuid.getnode()
    if mac_int == 0:
        return "000000000000"
    mac_hex = f"{mac_int:012x}"
    return mac_hex


def get_host_id() -> str:
    """Composite host ID for extra binding."""
    node = platform.node() or "unknown"
    machine = platform.machine() or "unknown"
    return hashlib.sha256(f"{node}:{machine}".encode()).hexdigest()[:16]


# ═══════════════════════════════════════════════
# LICENSE KEY GENERATOR
# ═══════════════════════════════════════════════
def generate_license(
    tier: str = TIER_BASIC,
    device_id: str = None,
    days_valid: int = None,
) -> str:
    """
    Generate a license key.

    Args:
        tier:       "Basic" or "Pro"
        device_id:  MAC address hex string (auto-detect if None)
        days_valid: Number of days until expiry (None = BASIC_DAYS for Basic, 365 for Pro)

    Returns:
        License key string in format ESP32-XXXX-XXXX-XXXX-XXXX
    """
    if tier not in (TIER_BASIC, TIER_PRO):
        raise ValueError(f"Invalid tier: {tier}. Must be 'Basic' or 'Pro'.")

    if device_id is None:
        device_id = get_device_id()

    if days_valid is None:
        days_valid = BASIC_DAYS if tier == TIER_BASIC else 365

    tier_val = 0 if tier == TIER_BASIC else 1

    # Calculate expiry: days since epoch
    expiry_date = datetime.now() + timedelta(days=days_valid)
    days_offset = (expiry_date - EPOCH).days
    days_offset = max(0, min(days_offset, 0x0FFFFFFF))  # clamp to 28 bits

    # Build payload: 4 bits tier + 28 bits days_offset
    payload_int = (tier_val << 28) | (days_offset & 0x0FFFFFFF)

    # HMAC over device_id + tier + days_offset
    msg = f"{device_id}:{tier}:{days_offset}".encode()
    sig = hmac.new(SECRET, msg, hashlib.sha256).hexdigest()[:8]  # 32 bits

    # Combine: 8 hex payload + 8 hex sig = 16 hex chars
    payload_hex = f"{payload_int:08x}"
    key_hex = payload_hex + sig

    # Format: ESP32-XXXX-XXXX-XXXX-XXXX
    parts = [key_hex[i:i+4] for i in range(0, 16, 4)]
    return f"ESP32-{'-'.join(parts)}"


# ═══════════════════════════════════════════════
# LICENSE KEY VALIDATOR
# ═══════════════════════════════════════════════
def parse_license_key(key: str) -> dict:
    """
    Parse a license key string without validating signature.

    Returns dict with:
        - raw:          original key string
        - tier:         "Basic" or "Pro"
        - days_offset:  days since epoch
        - expires_at:   ISO datetime string
        - signature:    hex HMAC fragment
        - valid_format: bool

    Or dict with error message if format invalid.
    """
    result = {"raw": key, "valid_format": False}

    # Check prefix and format
    if not key or not key.startswith("ESP32-"):
        result["error"] = "Invalid prefix: must start with ESP32-"
        return result

    parts = key[6:].split("-")
    if len(parts) != 4 or any(len(p) != 4 for p in parts):
        result["error"] = "Invalid format: expected ESP32-XXXX-XXXX-XXXX-XXXX"
        return result

    key_hex = "".join(parts)
    if len(key_hex) != 16:
        result["error"] = "Invalid key length"
        return result

    # First 8 hex chars = payload (tier + days_offset), last 8 = signature
    payload_hex = key_hex[:8]
    signature_hex = key_hex[8:16]

    try:
        payload_int = int(payload_hex, 16)
    except ValueError:
        result["error"] = "Non-hex characters in payload"
        return result

    # Extract fields from payload (32 bits)
    tier_val = (payload_int >> 28) & 0xF
    days_offset = payload_int & 0x0FFFFFFF

    result["tier"] = TIER_BASIC if tier_val == 0 else TIER_PRO
    result["days_offset"] = days_offset
    result["signature"] = signature_hex
    result["valid_format"] = True

    # Calculate expiry
    try:
        expiry_date = EPOCH + timedelta(days=days_offset)
        result["expires_at"] = expiry_date.isoformat()
        result["expired"] = datetime.now() > expiry_date
    except (OverflowError, ValueError):
        result["expires_at"] = None
        result["expired"] = True

    return result


def validate_license_key(
    key: str,
    device_id: str = None,
) -> dict:
    """
    Full license key validation.

    Returns dict:
        - valid:         True/False
        - tier:          "Basic" or "Pro"
        - expired:       True/False
        - expires_at:    ISO datetime string
        - reason:        Validation message
        - tampered:      True if HMAC doesn't match
    """
    if device_id is None:
        device_id = get_device_id()

    parsed = parse_license_key(key)
    if not parsed.get("valid_format"):
        return {
            "valid": False,
            "tier": None,
            "expired": True,
            "expires_at": None,
            "reason": parsed.get("error", "Invalid key format"),
            "tampered": True,
        }

    # Verify HMAC signature
    msg = f"{device_id}:{parsed['tier']}:{parsed['days_offset']}".encode()
    expected_sig = hmac.new(SECRET, msg, hashlib.sha256).hexdigest()[:8]
    sig_match = hmac.compare_digest(parsed["signature"], expected_sig)

    if not sig_match:
        return {
            "valid": False,
            "tier": parsed["tier"],
            "expired": True,
            "expires_at": parsed["expires_at"],
            "reason": "License signature mismatch — key has been tampered with or bound to different device",
            "tampered": True,
        }

    # Check expiry
    if parsed["expired"]:
        return {
            "valid": False,
            "tier": parsed["tier"],
            "expired": True,
            "expires_at": parsed["expires_at"],
            "reason": f"License expired on {parsed['expires_at']}",
            "tampered": False,
        }

    return {
        "valid": True,
        "tier": parsed["tier"],
        "expired": False,
        "expires_at": parsed["expires_at"],
        "reason": f"License valid — {parsed['tier']} tier",
        "tampered": False,
    }


# ═══════════════════════════════════════════════
# ENCRYPTED FILE STORAGE
# ═══════════════════════════════════════════════
def _derive_key() -> bytes:
    """Derive a 32-byte encryption key from SECRET + SALT."""
    return hashlib.pbkdf2_hmac("sha256", SECRET, SALT, 100000, dklen=32)


def _xor_encrypt(data: bytes, key: bytes) -> bytes:
    """XOR encrypt/decrypt data using keystream from HMAC-SHA256."""
    result = bytearray()
    block_count = (len(data) + 31) // 32
    for i in range(block_count):
        # Generate keystream block from key + block index
        block_key = key + i.to_bytes(4, "big")
        keystream = hashlib.sha256(block_key).digest()
        chunk = data[i * 32 : (i + 1) * 32]
        for j, b in enumerate(chunk):
            result.append(b ^ keystream[j])
    return bytes(result)


def encrypt_license_data(license_data: dict) -> str:
    """
    Encrypt license data dict to a base64 string for file storage.
    Uses XOR stream cipher with PBKDF2-derived key.
    """
    plaintext = json.dumps(license_data, ensure_ascii=False, sort_keys=True).encode("utf-8")
    key = _derive_key()

    # Add integrity HMAC (encrypt-then-MAC)
    iv = os.urandom(8)
    ciphertext = iv + _xor_encrypt(plaintext, key)

    # Final integrity HMAC over ciphertext
    integrity = hmac.new(key, ciphertext, hashlib.sha256).digest()

    # Package: integrity(32) + ciphertext
    package = integrity + ciphertext
    return base64.b64encode(package).decode("ascii")


def decrypt_license_data(encoded: str) -> dict:
    """
    Decrypt base64-encoded license data back to dict.
    Returns None on decryption failure (tampered or corrupted).
    """
    try:
        package = base64.b64decode(encoded)
    except (ValueError, base64.binascii.Error):
        return None

    if len(package) < 32 + 8 + 1:
        return None

    stored_integrity = package[:32]
    ciphertext = package[32:]
    key = _derive_key()

    # Verify integrity HMAC
    expected_integrity = hmac.new(key, ciphertext, hashlib.sha256).digest()
    if not hmac.compare_digest(stored_integrity, expected_integrity):
        return None  # File tampered

    # Decrypt
    iv = ciphertext[:8]
    encrypted = ciphertext[8:]
    plaintext = _xor_encrypt(encrypted, key)

    try:
        return json.loads(plaintext.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None


def save_license(license_data: dict) -> bool:
    """
    Save license data to encrypted .license file.
    Adds a signature to detect tampering at file level.

    Args:
        license_data: dict with keys like key, tier, device_id, etc.

    Returns:
        True if saved successfully
    """
    # Add file-level signature
    serialized = json.dumps(license_data, ensure_ascii=False, sort_keys=True)
    file_sig = hmac.new(
        SECRET, serialized.encode(), hashlib.sha256
    ).hexdigest()
    license_data["_file_sig"] = file_sig

    encrypted = encrypt_license_data(license_data)
    LICENSE_FILE.write_text(encrypted, encoding="utf-8")
    return True


def load_license() -> dict:
    """
    Load and decrypt license data from .license file.

    Returns:
        dict with license data, or None if file missing/corrupt/tampered.
    """
    if not LICENSE_FILE.exists():
        return None

    try:
        encoded = LICENSE_FILE.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return None

    data = decrypt_license_data(encoded)
    if data is None:
        return None

    # Verify file-level signature
    file_sig = data.pop("_file_sig", None)
    if file_sig is None:
        return None

    serialized = json.dumps(data, ensure_ascii=False, sort_keys=True)
    expected_sig = hmac.new(
        SECRET, serialized.encode(), hashlib.sha256
    ).hexdigest()

    if not hmac.compare_digest(file_sig, expected_sig):
        return None  # File-level tampering detected

    return data


def clear_license() -> bool:
    """Delete the .license file."""
    if LICENSE_FILE.exists():
        LICENSE_FILE.unlink()
        return True
    return False


# ═══════════════════════════════════════════════
# HIGH-LEVEL STATUS API
# ═══════════════════════════════════════════════
def check_license_status() -> dict:
    """
    Check current license status. Returns a unified status dict.
    This is the main API consumed by HTTP endpoints and the frontend.

    Returns dict:
        - activated:        True if a valid license is installed
        - tier:             "Basic" or "Pro"
        - expired:          True if license expired
        - expires_at:       ISO datetime or null
        - key:              masked key (ESP32-XXXX-XXXX-XXXX-XXXX first/partial)
        - device_id:        current MAC address
        - reason:           Human-readable status
        - has_license_file: whether .license file exists
    """
    device_id = get_device_id()
    stored = load_license()
    has_file = LICENSE_FILE.exists()

    # Default: Basic (unactivated)
    if stored is None:
        # Show Basic as free default
        return {
            "activated": False,
            "tier": TIER_BASIC,
            "expired": False,
            "expires_at": None,
            "key": None,
            "device_id": device_id,
            "reason": "未啟用授權 — 使用 Basic 免費版（限制單 COM port）",
            "has_license_file": has_file,
            "license_file_valid": False,
        }

    # Validate stored key
    stored_key = stored.get("key", "")
    validation = validate_license_key(stored_key, device_id)

    if validation.get("valid") and not validation.get("expired"):
        # Mask the key for display
        masked = _mask_key(stored_key)
        return {
            "activated": True,
            "tier": validation["tier"],
            "expired": False,
            "expires_at": validation["expires_at"],
            "key": masked,
            "device_id": device_id,
            "reason": f"✅ {validation['tier']} 授權已啟用 — 到期 {validation['expires_at'][:10]}",
            "has_license_file": True,
            "license_file_valid": True,
        }
    else:
        return {
            "activated": False,
            "tier": validation.get("tier") or TIER_BASIC,
            "expired": True,
            "expires_at": validation.get("expires_at"),
            "key": _mask_key(stored_key),
            "device_id": device_id,
            "reason": f"❌ 授權已失效 — {validation.get('reason', '未知錯誤')}",
            "has_license_file": True,
            "license_file_valid": False,
        }


def _mask_key(key: str) -> str:
    """Mask license key for display: ESP32-XXXX-XXXX-XXXX-XXXX → ESP32-XXXX-XXXX-XXXX-••••"""
    if not key or not key.startswith("ESP32-"):
        return None
    parts = key.split("-")
    if len(parts) == 5:
        parts[-1] = "••••"
        return "-".join(parts)
    return key


def activate_license(key: str) -> dict:
    """
    Activate a license key. Validates, stores, and returns result.

    Args:
        key: License key string (ESP32-XXXX-XXXX-XXXX-XXXX)

    Returns:
        dict with activation result
    """
    device_id = get_device_id()

    # Validate
    validation = validate_license_key(key, device_id)
    if not validation["valid"]:
        return {
            "success": False,
            "tier": validation.get("tier"),
            "reason": validation.get("reason", "Invalid license key"),
            "expires_at": validation.get("expires_at"),
        }

    # Save
    license_data = {
        "key": key.strip(),
        "tier": validation["tier"],
        "device_id": device_id,
        "activated_at": datetime.now().isoformat(),
        "expires_at": validation["expires_at"],
        "host_id": get_host_id(),
    }

    if save_license(license_data):
        return {
            "success": True,
            "tier": validation["tier"],
            "reason": f"✅ {validation['tier']} 授權啟用成功 — 到期 {validation['expires_at'][:10]}",
            "expires_at": validation["expires_at"],
        }
    else:
        return {
            "success": False,
            "tier": validation["tier"],
            "reason": "License file save failed",
            "expires_at": validation["expires_at"],
        }


# ═══════════════════════════════════════════════
# TIER CAPABILITIES
# ═══════════════════════════════════════════════
def get_tier_features(tier: str = None) -> list:
    """Get feature list for a tier, or both if None."""
    features = {
        TIER_BASIC: [
            {"name": "ESP32 HID 控制", "basic": True, "pro": True},
            {"name": "單一 COM port", "basic": True, "pro": True},
            {"name": "SSE 實時事件推送", "basic": True, "pro": True},
            {"name": "Web Dashboard", "basic": True, "pro": True},
            {"name": "Workflow Builder", "basic": True, "pro": True},
            {"name": "YouTube → Workflow", "basic": True, "pro": True},
            {"name": "多 COM port 支援", "basic": False, "pro": True},
            {"name": "Vision Engine (UIA/VLM)", "basic": False, "pro": True},
            {"name": "深度審計儀表板", "basic": False, "pro": True},
            {"name": "SQLite 持久化統計", "basic": False, "pro": True},
            {"name": "優先技術支援", "basic": False, "pro": True},
            {"name": "永久免費使用", "basic": True, "pro": False},
            {"name": "到期時間", "basic": "永久", "pro": "按授權期限"},
        ],
    }
    all_features = features[TIER_BASIC]
    if tier == TIER_BASIC:
        return [f for f in all_features if f["basic"]]
    elif tier == TIER_PRO:
        return [f for f in all_features if f["pro"]]
    return all_features


# ═══════════════════════════════════════════════
# CLI
# ═══════════════════════════════════════════════
def main():
    """Command-line license tool."""
    import sys as _sys

    print("╔══════════════════════════════════════════╗")
    print("║  ESP32 Agent License Manager v1.0       ║")
    print("╚══════════════════════════════════════════╝")
    print()

    device_id = get_device_id()
    print(f"  Device ID:   {device_id}")
    print(f"  Host ID:     {get_host_id()}")
    print()

    if len(_sys.argv) < 2:
        # Show current status
        status = check_license_status()
        print(f"  Status:      {status['reason']}")
        print(f"  Tier:        {status['tier']}")
        print(f"  Activated:   {status['activated']}")
        print(f"  Expires:     {status['expires_at'] or 'N/A'}")
        print(f"  Key:         {status['key'] or 'N/A'}")
        print()
        print("  Usage:")
        print(f"    python {Path(__file__).name} gen [pro/basic] [days]")
        print(f"    python {Path(__file__).name} activate ESP32-XXXX-XXXX-XXXX-XXXX")
        print(f"    python {Path(__file__).name} status")
        print(f"    python {Path(__file__).name} clear")
        return

    cmd = _sys.argv[1]

    if cmd == "gen":
        tier = _sys.argv[2].capitalize() if len(_sys.argv) > 2 else TIER_PRO
        days = int(_sys.argv[3]) if len(_sys.argv) > 3 else (BASIC_DAYS if tier == TIER_BASIC else 365)
        key = generate_license(tier=tier, days_valid=days)
        print(f"  ✅ Generated {tier} license key ({days} days):")
        print(f"     {key}")
        print()
        print(f"  Activate with:")
        print(f"     python {Path(__file__).name} activate {key}")
        return

    if cmd == "activate":
        if len(_sys.argv) < 3:
            print("  ❌ Usage: python license.py activate ESP32-XXXX-XXXX-XXXX-XXXX")
            return
        key = _sys.argv[2]
        result = activate_license(key)
        if result["success"]:
            print(f"  ✅ {result['reason']}")
        else:
            print(f"  ❌ {result['reason']}")
        return

    if cmd == "status":
        status = check_license_status()
        print(f"  Status:      {status['reason']}")
        print(f"  Tier:        {status['tier']}")
        print(f"  Activated:   {status['activated']}")
        print(f"  Expired:     {status['expired']}")
        print(f"  Expires At:  {status['expires_at'] or 'N/A'}")
        print(f"  License Key: {status['key'] or 'N/A'}")
        print(f"  Device ID:   {status['device_id']}")
        print(f"  File Exists: {status['has_license_file']}")
        return

    if cmd == "clear":
        if clear_license():
            print("  ✅ License file cleared.")
        else:
            print("  ℹ️  No license file to clear.")
        return

    print(f"  ❌ Unknown command: {cmd}")


if __name__ == "__main__":
    main()
