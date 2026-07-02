#!/usr/bin/env python3
"""
Model Router v1.0 — Dual Model Configuration Module
====================================================
Supports Cloud (DeepSeek API) and Local (Holo 3.1) inference modes.
Only stdlib dependencies (urllib.request, json, os, subprocess).

Usage:
    from model_router import ModelRouter
    router = ModelRouter()
    router.detect_local_model()
    result = router.route_prompt("Hello", mode="cloud")
    router.switch_mode("local")
"""

import json
import os
import subprocess
import urllib.request
import urllib.error


# ═══════════════════════════════════════════
# CONSTANTS
# ═══════════════════════════════════════════

MODE_CLOUD = 'cloud'
MODE_LOCAL = 'local'

DEEPSEEK_API_URL = "https://api.deepseek.com/v1/chat/completions"
DEEPSEEK_MODEL = "deepseek-chat"  # DeepSeek-V4 / DeepSeek latest

LOCAL_BASE_URL = "http://127.0.0.1:1234/v1"
LOCAL_MODEL = "Holo-3.1-4B.Q8_0.gguf"

DEEPSEEK_DEFAULT_KEY = "hermes-sk-xxxxxxxxxxxxxxxx"  # placeholder, override via env


def _get_deepseek_api_key() -> str:
    """Get DeepSeek API key from environment, fall back to placeholder."""
    return os.environ.get("DEEPSEEK_API_KEY", DEEPSEEK_DEFAULT_KEY)


# ═══════════════════════════════════════════
# ModelRouter
# ═══════════════════════════════════════════

class ModelRouter:
    """Dual-model router: Cloud (DeepSeek API) or Local (Holo 3.1)."""

    def __init__(self, mode: str = MODE_CLOUD):
        if mode not in (MODE_CLOUD, MODE_LOCAL):
            raise ValueError(f"Invalid mode: {mode}. Use '{MODE_CLOUD}' or '{MODE_LOCAL}'.")
        self._mode = mode
        # Cache for local server availability
        self._local_available = None
        self._local_check_time = 0
        self._local_check_ttl = 30  # seconds before re-checking

    # ── Properties ──────────────────────────

    @property
    def mode(self) -> str:
        return self._mode

    @property
    def is_cloud(self) -> bool:
        return self._mode == MODE_CLOUD

    @property
    def is_local(self) -> bool:
        return self._mode == MODE_LOCAL

    # ── Local model detection ───────────────

    def detect_local_model(self) -> bool:
        """Check if Holo 3.1 local server is running on port 1234.
        
        Returns True if the server responds, False otherwise.
        Stores result in cache with TTL.
        """
        import time
        now = time.time()
        # Use cached result if within TTL
        if self._local_available is not None and (now - self._local_check_time) < self._local_check_ttl:
            return self._local_available

        try:
            req = urllib.request.Request(
                f"{LOCAL_BASE_URL}/models",
                headers={"Accept": "application/json"},
                method="GET",
            )
            resp = urllib.request.urlopen(req, timeout=5)
            data = json.loads(resp.read().decode())
            # Check if our model (or any model) is available
            models = data.get("data", [])
            model_ids = [m.get("id", "") for m in models]
            is_available = any(
                LOCAL_MODEL in mid or "holo" in mid.lower()
                for mid in model_ids
            )
            # If models endpoint returns empty but server is alive, still count as available
            if not model_ids and resp.status == 200:
                is_available = True

            self._local_available = is_available
            self._local_check_time = now
            return is_available

        except (urllib.error.URLError, urllib.error.HTTPError,
                json.JSONDecodeError, OSError, ConnectionRefusedError,
                ConnectionResetError, TimeoutError):
            # Try a simpler health check if /v1/models fails
            try:
                req = urllib.request.Request(f"{LOCAL_BASE_URL}/chat/completions")
                # Minimal payload to test connectivity
                health_payload = json.dumps({
                    "model": LOCAL_MODEL,
                    "messages": [{"role": "user", "content": "ping"}],
                    "max_tokens": 1,
                }).encode()
                resp = urllib.request.urlopen(
                    urllib.request.Request(
                        f"{LOCAL_BASE_URL}/chat/completions",
                        data=health_payload,
                        headers={"Content-Type": "application/json"},
                    ),
                    timeout=5,
                )
                self._local_available = resp.status == 200
            except Exception:
                self._local_available = False

            self._local_check_time = now
            return self._local_available

    def _force_detect_local(self) -> bool:
        """Force re-check by clearing cache."""
        self._local_available = None
        return self.detect_local_model()

    # ── Model inference ─────────────────────

    def _call_deepseek(self, prompt: str, **kwargs) -> dict:
        """Call DeepSeek API (cloud). Returns response dict."""
        api_key = _get_deepseek_api_key()

        payload = {
            "model": DEEPSEEK_MODEL,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": kwargs.get("temperature", 0.7),
            "max_tokens": kwargs.get("max_tokens", 4096),
            "stream": False,
        }

        try:
            data = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(
                DEEPSEEK_API_URL,
                data=data,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {api_key}",
                },
            )
            resp = urllib.request.urlopen(req, timeout=kwargs.get("timeout", 60))
            result = json.loads(resp.read().decode("utf-8"))

            return {
                "status": "ok",
                "provider": "deepseek",
                "model": DEEPSEEK_MODEL,
                "content": result["choices"][0]["message"]["content"],
                "usage": result.get("usage", {}),
            }

        except urllib.error.HTTPError as e:
            error_body = e.read().decode("utf-8", errors="replace")
            return {
                "status": "error",
                "provider": "deepseek",
                "error": f"HTTP {e.code}: {error_body}",
            }
        except urllib.error.URLError as e:
            return {
                "status": "error",
                "provider": "deepseek",
                "error": f"Connection failed: {e.reason}",
            }
        except Exception as e:
            return {
                "status": "error",
                "provider": "deepseek",
                "error": str(e),
            }

    def _call_local(self, prompt: str, **kwargs) -> dict:
        """Call Holo 3.1 local server. Returns response dict."""
        payload = {
            "model": LOCAL_MODEL,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": kwargs.get("temperature", 0.7),
            "max_tokens": kwargs.get("max_tokens", 4096),
            "stream": False,
        }

        try:
            data = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(
                f"{LOCAL_BASE_URL}/chat/completions",
                data=data,
                headers={"Content-Type": "application/json"},
            )
            resp = urllib.request.urlopen(req, timeout=kwargs.get("timeout", 60))
            result = json.loads(resp.read().decode("utf-8"))

            return {
                "status": "ok",
                "provider": "local",
                "model": LOCAL_MODEL,
                "content": result["choices"][0]["message"]["content"],
                "usage": result.get("usage", {}),
            }

        except urllib.error.HTTPError as e:
            error_body = e.read().decode("utf-8", errors="replace")
            return {
                "status": "error",
                "provider": "local",
                "error": f"HTTP {e.code}: {error_body}",
            }
        except urllib.error.URLError as e:
            return {
                "status": "error",
                "provider": "local",
                "error": f"Connection failed: {e.reason}",
            }
        except ConnectionRefusedError:
            return {
                "status": "error",
                "provider": "local",
                "error": "Connection refused — Holo 3.1 server not running on 127.0.0.1:1234",
            }
        except Exception as e:
            return {
                "status": "error",
                "provider": "local",
                "error": str(e),
            }

    def route_prompt(self, prompt: str, mode: str = None, **kwargs) -> dict:
        """Route a prompt to the appropriate model based on mode.
        
        Args:
            prompt: The input text to process.
            mode: 'cloud' or 'local'. If None, uses current router mode.
            **kwargs: Additional params passed to the model (temperature, max_tokens, timeout).
        
        Returns:
            dict with keys: status, provider, model, content/error, usage
        """
        if mode is None:
            mode = self._mode

        if mode == MODE_CLOUD:
            return self._call_deepseek(prompt, **kwargs)
        elif mode == MODE_LOCAL:
            # Auto-detect if local is available before routing
            if not self.detect_local_model():
                return {
                    "status": "error",
                    "provider": "local",
                    "error": "Holo 3.1 local server is not running. "
                             "Start llama-server on 127.0.0.1:1234 or switch to cloud mode.",
                }
            return self._call_local(prompt, **kwargs)
        else:
            return {
                "status": "error",
                "provider": "unknown",
                "error": f"Unknown mode: {mode}",
            }

    # ── Mode management ─────────────────────

    def switch_mode(self, mode: str) -> dict:
        """Switch the current inference mode.
        
        Args:
            mode: 'cloud' or 'local'.
        
        Returns:
            dict with keys: status, mode, local_available
        """
        if mode not in (MODE_CLOUD, MODE_LOCAL):
            return {
                "status": "error",
                "error": f"Invalid mode: '{mode}'. Use '{MODE_CLOUD}' or '{MODE_LOCAL}'.",
            }

        self._mode = mode

        # If switching to local, check availability
        local_avail = None
        if mode == MODE_LOCAL:
            local_avail = self._force_detect_local()

        return {
            "status": "ok",
            "mode": mode,
            "local_available": local_avail,
        }

    def get_status(self) -> dict:
        """Return current router status.
        
        Returns:
            dict with keys: mode, local_available, cloud_configured, default_model
        """
        local_avail = self.detect_local_model()
        api_key = _get_deepseek_api_key()
        cloud_configured = api_key != DEEPSEEK_DEFAULT_KEY

        return {
            "mode": self._mode,
            "local_available": local_avail,
            "local_model": LOCAL_MODEL,
            "cloud_model": DEEPSEEK_MODEL,
            "cloud_configured": cloud_configured,
            "cloud_endpoint": DEEPSEEK_API_URL,
            "local_endpoint": f"{LOCAL_BASE_URL}/chat/completions",
        }


# ═══════════════════════════════════════════
# Standalone quick test
# ═══════════════════════════════════════════

if __name__ == "__main__":
    router = ModelRouter(mode=MODE_CLOUD)

    print("╔════════════════════════════════════╗")
    print("║   Model Router — Self Test         ║")
    print("╚════════════════════════════════════╝")
    print()

    # 1. Detect local
    print("🔍 Detecting local Holo 3.1...")
    local_ok = router.detect_local_model()
    print(f"   Local available: {local_ok}")
    print()

    # 2. Status
    print("📊 Router status:")
    status = router.get_status()
    for k, v in status.items():
        print(f"   {k}: {v}")
    print()

    # 3. Switch test
    print("🔄 Switching to local mode...")
    result = router.switch_mode(MODE_LOCAL)
    print(f"   Result: {json.dumps(result, indent=2, ensure_ascii=False)}")
    print()

    print("🔄 Switching back to cloud mode...")
    result = router.switch_mode(MODE_CLOUD)
    print(f"   Result: {json.dumps(result, indent=2, ensure_ascii=False)}")
    print()

    # 4. Quick route test (dry-run with empty prompt to test plumbing)
    print("🧪 Testing cloud route (empty ping)...")
    r = router.route_prompt("Say 'ok' and nothing else", max_tokens=10)
    print(f"   Status: {r.get('status')}")
    if r["status"] == "ok":
        print(f"   Reply: {r['content'][:100]}")
    else:
        print(f"   Error: {r.get('error', 'unknown')}")
    print()

    print("✅ Self-test complete.")
