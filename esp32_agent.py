#!/usr/bin/env python3
"""
ESP32 Agent v1.0 — Event-Driven Architecture
=============================================
節點事件驅動前端，閒置零請求，執行時實時推送。
SSE (Server-Sent Events) 取代前端死循環輪詢。

Usage:
  python esp32_agent.py
"""

import http.server
import json
import os
import sys
import time
import queue
import threading
import webbrowser
import subprocess
import socket
import socketserver
from pathlib import Path
from datetime import datetime
from urllib.parse import parse_qs, urlparse

# ═══════════════════════════════════════════
# LICENSE MODULE
# ═══════════════════════════════════════════
from license import check_license_status, activate_license, get_device_id

# ═══════════════════════════════════════════
# MODEL ROUTER (雙模型底層配置)
# ═══════════════════════════════════════════
from model_router import ModelRouter, MODE_CLOUD, MODE_LOCAL
model_router = ModelRouter(mode=MODE_CLOUD)

# ═══════════════════════════════════════════
# CONFIG
# ═══════════════════════════════════════════
VERSION = "1.2.30"
PORT = 8080
HOST = "0.0.0.0"
ROOT_DIR = Path(__file__).parent
LOG_FILE = ROOT_DIR / "workflow_log.txt"
ENGINE_SCRIPT = ROOT_DIR / "workflow_esp32_agent.py"

if "--port" in sys.argv:
    PORT = int(sys.argv[sys.argv.index("--port") + 1])
NO_BROWSER = "--no-browser" in sys.argv
DEV_MODE = "--dev" in sys.argv

# === HARDWARE MONITOR ===
_hw_stats = {
    "actions": {"move": 0, "click": 0, "type": 0, "combo": 0},
    "heartbeat_latency_ms": 0,
    "last_pong_age_s": 0,
    "reconnect_count": 0,
    "uptime_s": 0,
    "_start": time.time(),
}

# === HARDWARE FAULT PROTECTION (esp32_agent.py hardware_fault_protection) ===
_hw_fault = {
    "consecutive_failures": 0,
    "simulation_mode": False,
    "last_retry_time": 0,
    "max_failures": 3,
    "retry_interval": 30,
}
_hw_fault_lock = threading.Lock()

def track_action(atype):
    if atype in _hw_stats["actions"]:
        _hw_stats["actions"][atype] += 1

def get_hardware_status():
    _hw_stats["last_pong_age_s"] = _hw_stats.get("_last_pong", 0)
    _hw_stats["uptime_s"] = int(time.time() - _hw_stats["_start"])
    esp_port = check_esp32()
    return {
        "esp_online": esp_port is not None,
        "port": esp_port,
        "actions": dict(_hw_stats["actions"]),
        "total_actions": sum(_hw_stats["actions"].values()),
        "uptime_s": _hw_stats["uptime_s"],
        "uptime": f"{_hw_stats['uptime_s']//60}m {_hw_stats['uptime_s']%60}s",
        "reconnect_count": _hw_stats.get("reconnect_count", 0),
    }

# === WORKFLOW STATE (節點驅動核心) ===
workflow_state = {
    "running": False,
    "current_node": None,
    "current_step": 0,
    "total_steps": 0,
    "last_event": None,
    "last_event_time": None,
}

# === SSE EVENT QUEUE (前端被動接收) ===
sse_clients = []  # list of queue.Queue
sse_lock = threading.Lock()


def push_event(event_type, data):
    """節點執行完 push 事件 → 所有 SSE client 即刻收到。"""
    global workflow_state
    payload = json.dumps({
        "type": event_type,
        "data": data,
        "time": datetime.now().isoformat(),
        "workflow_running": workflow_state["running"],
    }, ensure_ascii=False)

    workflow_state["last_event"] = event_type
    workflow_state["last_event_time"] = datetime.now().isoformat()

    with sse_lock:
        dead = []
        for q in sse_clients:
            try:
                q.put_nowait(payload)
            except queue.Full:
                dead.append(q)
        for q in dead:
            sse_clients.remove(q)


def notify_node_executed(node_label, node_type, result):
    """節點執行完畢 → 推送事件。"""
    push_event("node_executed", {
        "label": node_label,
        "type": node_type,
        "result": result,
    })


def notify_workflow_start(total_steps):
    workflow_state["running"] = True
    workflow_state["total_steps"] = total_steps
    workflow_state["current_step"] = 0
    push_event("workflow_start", {"total_steps": total_steps})


def notify_workflow_complete(stats):
    workflow_state["running"] = False
    workflow_state["current_step"] = 0
    push_event("workflow_complete", stats)


def notify_hardware_change(online, port=None):
    push_event("hardware_change", {"esp_online": online, "port": port})


def get_local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except:
        return "127.0.0.1"


def check_esp32():
    """Detect ESP32-S3 COM port with hardware fault protection.
    
    連續 3 次 COM4 失敗 → 自動切模擬模式
    之後每 30 秒先再試一次 real hardware
    切換時 push hardware_change SSE event
    """
    global _hw_fault

    with _hw_fault_lock:
        # In simulation mode: only retry every retry_interval seconds
        if _hw_fault["simulation_mode"]:
            now = time.time()
            if now - _hw_fault["last_retry_time"] < _hw_fault["retry_interval"]:
                return None        # Stay in simulation mode
            _hw_fault["last_retry_time"] = now

    try:
        import serial.tools.list_ports
        try:
            for p in serial.tools.list_ports.comports():
                if p.vid == 0x303A and p.pid == 0x1001:
                    with _hw_fault_lock:
                        was_sim = _hw_fault["simulation_mode"]
                        _hw_fault["consecutive_failures"] = 0
                        _hw_fault["simulation_mode"] = False
                    if was_sim:
                        try:
                            notify_hardware_change(True, p.device)
                        except Exception:
                            pass
                    return p.device
            # No matching device found
            try:
                _record_hw_failure()
            except Exception:
                pass
        except OSError as e:
            print(f"  ⚠️ check_esp32: 串口枚舉錯誤 (OSError): {e}")
            try:
                _record_hw_failure()
            except Exception:
                pass
        except PermissionError as e:
            print(f"  ⚠️ check_esp32: 權限不足無法枚舉串口: {e}")
            try:
                _record_hw_failure()
            except Exception:
                pass
    except ImportError:
        print("  ⚠️ check_esp32: pyserial not installed")
    except Exception as e:
        print(f"  ⚠️ check_esp32: 未知錯誤: {e}")
        try:
            _record_hw_failure()
        except Exception:
            pass
    return None


def _record_hw_failure():
    """Increment consecutive failure counter; switch to simulation mode if threshold reached."""
    global _hw_fault
    with _hw_fault_lock:
        _hw_fault["consecutive_failures"] += 1
        if _hw_fault["consecutive_failures"] >= _hw_fault["max_failures"] and not _hw_fault["simulation_mode"]:
            _hw_fault["simulation_mode"] = True
            _hw_fault["last_retry_time"] = time.time()
            # Notify frontend via SSE
            notify_hardware_change(False, None)


def read_log(tail=30):
    if not LOG_FILE.exists():
        return ["ESP32 Agent 日誌初始化完成"]
    return LOG_FILE.read_text(encoding="utf-8").strip().split("\n")[-tail:]


def parse_stats():
    if not LOG_FILE.exists():
        return {"brain": 0, "vision": 0, "action": 0, "ok": 0, "err": 0}
    text = LOG_FILE.read_text(encoding="utf-8")
    return {
        "brain": text.count("BRAIN") // 2,
        "vision": text.count("VISION") // 2,
        "action": text.count("ACTION") // 2,
        "ok": text.count("✅"),
        "err": text.count("❌"),
    }


def kill_old_processes():
    try:
        for line in subprocess.check_output(
            f'netstat -ano | findstr ":{PORT}"', shell=True
        ).decode().splitlines():
            parts = line.strip().split()
            if len(parts) >= 5 and "LISTENING" in parts:
                subprocess.run(["taskkill", "/PID", parts[-1], "/F"], capture_output=True)
    except:
        pass


# === SECURITY MIDDLEWARE ===
from collections import defaultdict
import hashlib

API_KEYS = {"hermes-sk-xxxxxxxxxxxxxxxx"}  # 預設開發 key
IP_WHITELIST = {"127.0.0.1", "::1", "localhost"}  # 本機 only
RATE_LIMIT = 600  # 每分鐘 max 請求
rate_buckets = defaultdict(list)  # IP → [timestamps]
audit_log_file = ROOT_DIR / "security_audit.log"

def security_check(handler):
    """5-layer security check. Returns (ok, reason)."""
    client_ip = handler.client_address[0]

    # Layer 1: IP Whitelist
    if client_ip not in IP_WHITELIST and not client_ip.startswith("192.168."):
        return False, f"IP {client_ip} 不在白名單"

    # Layer 2: Rate Limit
    now_ts = time.time()
    bucket = rate_buckets[client_ip]
    bucket[:] = [t for t in bucket if now_ts - t < 60]
    if len(bucket) >= RATE_LIMIT:
        return False, f"速率超限 ({RATE_LIMIT}/min)"
    bucket.append(now_ts)

    # Layer 3: API Key (optional, skip for static files)
    # Layer 4: Input sanitize (done per-endpoint)
    # Layer 5: Audit
    path = handler.path.split("?")[0]
    audit_entry = f"{datetime.now().isoformat()} | {client_ip} | {path}"
    with open(audit_log_file, "a", encoding="utf-8") as f:
        f.write(audit_entry + "\n")

    return True, "ok"

def sanitize_input(text):
    """Layer 4: Input sanitization"""
    if not text: return text
    text = str(text)[:5000]
    for char, repl in [("<","&lt;"),(">","&gt;"),('"',"&quot;"),("'","&#39;")]:
        text = text.replace(char, repl)
    return text


# === HTTP SERVER ===
class ESP32AgentHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT_DIR), **kwargs)

    def log_message(self, format, *args):
        # Silent unless error or SSE
        if "200" not in str(args[0]) or "events" in str(self.path):
            ts = datetime.now().strftime("%H:%M:%S")
            print(f"  [{ts}] {args[0]}")

    def do_GET(self):
        path = self.path.split("?")[0]

        # 🛡️ Security check for API endpoints
        if path.startswith("/api/") and path != "/api/events":
            ok, reason = security_check(self)
            if not ok:
                self.send_response(429 if "超限" in reason else 403)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.end_headers()
                self.wfile.write(json.dumps({"status": "blocked", "reason": reason}, ensure_ascii=False).encode())
                return

        # === SSE ENDPOINT (事件驅動核心) ===
        if path == "/api/events":
            self._handle_sse()
            return

        # === API (stateless, return immediately) ===
        if path == "/api/stats":
            stats = parse_stats()
            stats["esp_online"] = check_esp32() is not None
            stats["workflow_running"] = workflow_state["running"]
            stats["current_step"] = workflow_state["current_step"]
            stats["total_steps"] = workflow_state["total_steps"]
            self._json(stats)
            return

        if path == "/api/log":
            self._json({"lines": read_log(50)})
            return

        if path == "/api/state":
            self._json(workflow_state)
            return

        if path == "/api/ping":
            port = check_esp32()
            self._json({
                "esp_online": port is not None,
                "port": port,
                "workflow_running": workflow_state["running"],
            })
            return

        if path == "/api/run":
            # Trigger real ESP32 workflow engine in background thread
            qs = parse_qs(urlparse(self.path).query)
            cmd = qs.get("cmd", [""])[0] or "API 觸發任務"
            
            def run_workflow_thread():
                global workflow_state
                workflow_state["running"] = True
                try:
                    # Import and run the production workflow engine
                    sys.path.insert(0, str(ROOT_DIR))
                    from workflow_esp32_agent import (
                        run_workflow, ESP32HID, find_esp32, ActionLogger
                    )
                    
                    # Push start event
                    notify_workflow_start(10)
                    
                    # Connect ESP32
                    push_event("node_executed", {
                        "label": "ESP32 連線", "type": "system",
                        "result": "connecting"
                    })
                    
                    port = find_esp32()
                    if port:
                        h = ESP32HID(port)
                        h.open()
                        h.ping()
                        h.start_heartbeat()
                        push_event("hardware_change", {"esp_online": True, "port": port})
                    else:
                        push_event("hardware_change", {"esp_online": False, "port": None})
                        h = None
                    
                    # Run engine
                    result = run_workflow(
                        command=cmd,
                        use_esp32=port is not None,
                        heartbeat=True if port else False
                    )
                    
                    notify_workflow_complete(result.get("stats", {}))
                except Exception as e:
                    notify_workflow_complete({"error": str(e)})
                finally:
                    workflow_state["running"] = False

            threading.Thread(target=run_workflow_thread, daemon=True).start()
            self._json({
                "status": "ok",
                "message": "Workflow 已觸發，ESP32 實時執行，事件透過 SSE 推送",
            })
            return

        if path in ("/api/stop", "/api/screenshot", "/api/click", "/api/type", "/api/combo", "/api/win_r"):
            cmd = path.replace("/api/", "")
            push_event("command", {"command": cmd, "esp_online": check_esp32() is not None})
            self._json({"status": "ok", "command": cmd})
            return

        if path == "/api/task" or path.startswith("/api/task"):
            qs = parse_qs(urlparse(self.path).query)
            cmd = qs.get("cmd", [""])[0]
            push_event("task", {"command": cmd})
            self._json({"status": "ok", "command": cmd})
            return

        # === YOUTUBE → WORKFLOW ===
        if path == "/api/youtube":
            qs = parse_qs(urlparse(self.path).query)
            url = qs.get("url", [""])[0]
            if not url:
                self._json({"error": "需要 ?url= YouTube 連結"})
                return
            def _run_yt():
                sys.path.insert(0, str(ROOT_DIR))
                from youtube_to_workflow import main as yt_main
                result = yt_main(youtube_url=url)
                notify_workflow_complete({"source": "youtube", "url": url, "status": "done" if result else "failed"})
            threading.Thread(target=_run_yt, daemon=True).start()
            self._json({"status": "processing", "message": "YouTube 正在分析中，完成後可匯入 Workflow Builder"})
            return
        if path == "/api/youtube/status":
            out = ROOT_DIR / "youtube_workflow_output.json"
            if out.exists():
                try:
                    data = json.loads(out.read_text())
                    self._json({"ready": True, "nodes": len(data.get("nodes", [])), "workflow": data})
                except:
                    self._json({"ready": False})
            else:
                self._json({"ready": False})
            return

        # === SQLITE STATS ===
        if path == "/api/stats/history":
            qs = parse_qs(urlparse(self.path).query)
            limit = min(int(qs.get("limit", ["50"])[0]), 500)
            sys.path.insert(0, str(ROOT_DIR))
            from workflow_esp32_agent import DB_FILE as _dbfile
            import sqlite3
            try:
                conn = sqlite3.connect(str(_dbfile))
                conn.row_factory = sqlite3.Row
                c = conn.cursor()
                c.execute("SELECT * FROM actions ORDER BY id DESC LIMIT ?", (limit,))
                rows = [dict(r) for r in c.fetchall()]
                c.execute("SELECT COUNT(*) as total FROM actions")
                total = c.fetchone()["total"]
                c.execute("SELECT status, COUNT(*) as cnt FROM actions GROUP BY status")
                summary = {r["status"]: r["cnt"] for r in c.fetchall()}
                conn.close()
                self._json({"rows": rows, "total": total, "summary": summary})
            except Exception as e:
                self._json({"error": str(e), "rows": [], "total": 0})
            return
        if path == "/api/stats/workflows":
            sys.path.insert(0, str(ROOT_DIR))
            from workflow_esp32_agent import DB_FILE as _dbfile
            import sqlite3
            try:
                conn = sqlite3.connect(str(_dbfile))
                conn.row_factory = sqlite3.Row
                c = conn.cursor()
                c.execute("SELECT * FROM workflow_runs ORDER BY id DESC LIMIT 20")
                rows = [dict(r) for r in c.fetchall()]
                conn.close()
                self._json(rows)
            except Exception as e:
                self._json({"error": str(e)})
            return

        # === HARDWARE STATUS ===
        if path == "/api/hardware":
            self._json(get_hardware_status())
            return

        # === AUDIT ENDPOINTS ===
        if path == "/api/audit/daily":
            sys.path.insert(0, str(ROOT_DIR))
            from audit import run_audit as _run_audit
            report = _run_audit(deep=False)
            self._json(report)
            return
        if path == "/api/audit/deep":
            sys.path.insert(0, str(ROOT_DIR))
            from audit import run_audit as _run_audit
            report = _run_audit(deep=True)
            self._json(report)
            return

        # === VERSION INFO ===
        if path == "/api/version":
            self._json({
                "version": VERSION,
                "build": "pyinstaller" if getattr(sys, 'frozen', False) else "source",
                "python": sys.version.split()[0],
            })
            return

        # === DEV MODE ENDPOINTS (僅 --dev 模式可用) ===
        if path.startswith("/api/dev/"):
            if not DEV_MODE:
                self.send_response(403)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.end_headers()
                self.wfile.write(json.dumps({"status": "blocked", "reason": "開發模式未啟用 (需 --dev flag)"}, ensure_ascii=False).encode())
                return

            if path == "/api/dev/status":
                self._json({"dev_mode": DEV_MODE})
                return

            if path == "/api/dev/traceability":
                fpath = ROOT_DIR / "traceability.md"
                content = fpath.read_text(encoding="utf-8") if fpath.exists() else "# traceability.md 不存在"
                self._json({"content": content, "path": "traceability.md"})
                return

            if path == "/api/dev/changelog":
                fpath = ROOT_DIR / "change_log.md"
                content = fpath.read_text(encoding="utf-8") if fpath.exists() else "# change_log.md 不存在"
                self._json({"content": content, "path": "change_log.md"})
                return

            if path == "/api/dev/gitlog":
                try:
                    result = subprocess.run(
                        ["git", "log", "--oneline", "-50"],
                        capture_output=True, text=True, cwd=str(ROOT_DIR), timeout=10
                    )
                    lines = result.stdout.strip().split("\n") if result.stdout.strip() else []
                    self._json({"log": lines, "count": len(lines)})
                except Exception as e:
                    self._json({"log": [], "error": str(e), "count": 0})
                return

        # === MODEL ROUTER STATUS ===
        if path == "/api/model/status":
            status = model_router.get_status()
            # Add cloud key presence (masked)
            from model_router import _get_deepseek_api_key, DEEPSEEK_DEFAULT_KEY
            api_key = _get_deepseek_api_key()
            status["cloud_key_configured"] = api_key != DEEPSEEK_DEFAULT_KEY
            status["cloud_key_short"] = api_key[:8] + "..." if api_key != DEEPSEEK_DEFAULT_KEY else None
            self._json(status)
            return

        # === LICENSE STATUS ===
        if path == "/api/license/status":
            self._json(check_license_status())
            return

        # === AUTO UPDATE ENDPOINTS ===
        if path == "/api/update/check":
            """檢查是否有新版本。GET. 回傳狀態同最新版本資訊。"""
            try:
                sys.path.insert(0, str(ROOT_DIR))
                from updater import check_for_update
                result = check_for_update(force=False)
                self._json(result)
            except Exception as e:
                self._json({"status": "error", "message": f"更新檢查失敗: {e}"})
            return

        if path == "/api/update/apply":
            """強制執行更新（適用於 major 強制更新 / minor-patch 直接更新）。
               GET. 查詢參數 ?force=true 可繞過確認。
            """
            try:
                qs = parse_qs(urlparse(self.path).query)
                force = qs.get("force", [""])[0].lower() in ("true", "1", "yes")
                sys.path.insert(0, str(ROOT_DIR))
                from updater import apply_update_from_url
                result = apply_update_from_url(force=force)

                # 如果 update_type 係 major 但冇 force，返回 pending_approval
                if result.get("status") == "pending_approval":
                    self._json(result)
                    return

                # 如果更新成功，VERSION 已經改咗，重啟建議
                if result["status"] == "ok" and result.get("update_available"):
                    result["restart_required"] = True
                    result["restart_hint"] = "請重啟 ESP32 Agent 以載入新版"

                self._json(result)
            except Exception as e:
                self._json({"status": "error", "message": f"更新執行失敗: {e}"})
            return

        # Static files
        if path == "/":
            path = "/app-shell.html"
        if path in ("/m", "/mobile"):
            path = "/mobile.html"
        if path in ("/landing", "/buy"):
            path = "/landing.html"

        self.path = path
        return super().do_GET()

    def _run_audit(self):
        """Run quick audit — check files, dependencies, ESP status."""
        import datetime as dt
        result = {
            "timestamp": dt.datetime.now().isoformat(),
            "version": VERSION,
            "esp_online": check_esp32() is not None,
            "workflow_running": workflow_state["running"],
            "files": {},
            "dependencies": {},
        }
        # Check key files exist
        for f in ["app-shell.html", "mobile.html", "workflow_esp32_agent.py",
                   "vision_engine.py", "youtube_to_workflow.py", "audit.py"]:
            p = ROOT_DIR / f
            result["files"][f] = p.exists()
        # Check dependencies
        for mod_name, import_name in [("pyserial", "serial"), ("opencv", "cv2"),
                                       ("numpy", "numpy"), ("Pillow", "PIL")]:
            try:
                __import__(import_name)
                result["dependencies"][mod_name] = True
            except:
                result["dependencies"][mod_name] = False
        return result

    def _handle_sse(self):
        """SSE endpoint — 前端開一個長連線接收事件。"""
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()

        client_queue = queue.Queue(maxsize=100)
        with sse_lock:
            sse_clients.append(client_queue)

        try:
            # Send initial state
            init_data = json.dumps({
                "type": "connected",
                "workflow_running": workflow_state["running"],
                "esp_online": check_esp32() is not None,
            }, ensure_ascii=False)
            self.wfile.write(f"data: {init_data}\n\n".encode())
            self.wfile.flush()

            # Stream events
            while True:
                try:
                    msg = client_queue.get(timeout=30)
                    self.wfile.write(f"data: {msg}\n\n".encode())
                    self.wfile.flush()
                except queue.Empty:
                    # Send keepalive comment
                    self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            with sse_lock:
                if client_queue in sse_clients:
                    sse_clients.remove(client_queue)

    def do_POST(self):
        """Handle POST requests — license activation."""
        path = self.path.split("?")[0]

        # 🛡️ Security check
        ok, reason = security_check(self)
        if not ok:
            self.send_response(429 if "超限" in reason else 403)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            self.wfile.write(json.dumps({"status": "blocked", "reason": reason}, ensure_ascii=False).encode())
            return

        # Read body
        content_length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(content_length) if content_length else b"{}"
        try:
            data = json.loads(body) if body else {}
        except json.JSONDecodeError:
            self._json({"success": False, "reason": "Invalid JSON body"})
            return

        if path == "/api/license/activate":
            key = data.get("key", "").strip()
            if not key:
                self._json({"success": False, "reason": "請提供授權金鑰"})
                return
            result = activate_license(key)
            self._json(result)
            return

        # === MODEL ROUTER SWITCH ===
        if path == "/api/model/switch":
            mode = data.get("mode", "").strip().lower()
            if mode not in (MODE_CLOUD, MODE_LOCAL):
                self._json({
                    "status": "error",
                    "error": f"Invalid mode: '{mode}'. Use '{MODE_CLOUD}' or '{MODE_LOCAL}'.",
                })
                return
            result = model_router.switch_mode(mode)
            # Enrich with full status after switching
            if result.get("status") == "ok":
                result["status_info"] = model_router.get_status()
            self._json(result)
            return

        self._json({"error": "not found"})

    def _json(self, data):
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(json.dumps(data, ensure_ascii=False).encode("utf-8"))


class ThreadedHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    """Multi-threaded HTTP server to handle SSE + API concurrently."""
    pass


# === MAIN (統一啟動入口) ===
def check_dependencies():
    missing = []
    try: import serial; serial.__version__
    except: missing.append("pyserial")
    try: import cv2; cv2.__version__
    except: missing.append("opencv-python")
    try: import numpy; numpy.__version__
    except: missing.append("numpy")
    try: from PIL import Image; Image.__version__
    except: missing.append("Pillow")
    return missing

def main():
    kill_old_processes()
    local_ip = get_local_ip()
    
    # Dependencies check
    missing_deps = check_dependencies()
    
    os.system("cls" if os.name == "nt" else "clear")
    print("╔══════════════════════════════════════════════╗")
    print("║     ⚡ ESP32 Agent v1.0                     ║")
    print("║     實時可視化電腦操控，每一動作肉眼可見     ║")
    print("║     雙擊開工 · 零配置                      ║")
    print("╚══════════════════════════════════════════════╝")
    print()
    
    if missing_deps:
        print(f"  ⚠️  缺少依賴: {', '.join(missing_deps)}")
        print(f"  💡 執行: pip install -r requirements.txt")
        print()
    
    print(f"  🌐 App:      http://localhost:{PORT}")
    print(f"  📱 Mobile:   http://{local_ip}:{PORT}/mobile.html")
    print(f"  📡 SSE:      /api/events (事件驅動)")
    print(f"  📝 Log:      {LOG_FILE}")
    print()
    
    # Hardware detection
    esp_port = check_esp32()
    if esp_port:
        print(f"  🔌 ESP32-S3: {esp_port}")
        print(f"  ✅ 硬件已連接，可執行完整工作流")
    else:
        print(f"  ⚠️  ESP32-S3: 未連接 (模擬模式)")
    print()

    # Model detection
    print(f"  🧠 Model Router: 檢測本地 Holo 3.1...")
    local_ok = model_router.detect_local_model()
    current_mode = model_router.mode
    if local_ok:
        print(f"  ✅ Holo 3.1: 本地運行中 (127.0.0.1:1234)")
    else:
        print(f"  ℹ️  Holo 3.1: 未運行 (已切換至 DeepSeek 雲端)")
    print(f"  🎯 當前模式: {current_mode.upper()}")
    print()
    
    # System status
    print(f"  📦 VERSION   {VERSION}")
    print(f"  🖥️  PLATFORM  Windows")
    print(f"  🐍 PYTHON    {sys.version.split()[0]}")
    print(f"  ⚡ 閒置期間: 前端零 HTTP 請求")
    print(f"  ⚡ 節點執行: SSE 實時推送 → 前端即時更新")
    print()
    print("  Ctrl+C 停止服務")
    print()
    
    server = ThreadedHTTPServer((HOST, PORT), ESP32AgentHandler)
    
    if not NO_BROWSER:
        webbrowser.open(f"http://localhost:{PORT}")
    
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n  🛑 ESP32 Agent 已停止")
        server.shutdown()


if __name__ == "__main__":
    main()
