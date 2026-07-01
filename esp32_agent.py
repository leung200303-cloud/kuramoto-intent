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
from pathlib import Path
from datetime import datetime
from urllib.parse import parse_qs, urlparse

# === CONFIG ===
PORT = 8080
HOST = "0.0.0.0"
ROOT_DIR = Path(__file__).parent
LOG_FILE = ROOT_DIR / "workflow_log.txt"
ENGINE_SCRIPT = ROOT_DIR / "workflow_esp32_agent.py"

if "--port" in sys.argv:
    PORT = int(sys.argv[sys.argv.index("--port") + 1])
NO_BROWSER = "--no-browser" in sys.argv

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
    try:
        import serial.tools.list_ports
        for p in serial.tools.list_ports.comports():
            if p.vid == 0x303A and p.pid == 0x1001:
                return p.device
    except:
        pass
    return None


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
            # Trigger workflow in background thread
            def run_workflow_thread():
                global workflow_state
                workflow_state["running"] = True
                notify_workflow_start(6)
                try:
                    for step in range(1, 7):
                        workflow_state["current_step"] = step
                        notify_node_executed(
                            f"Step {step}",
                            "action" if step <= 5 else "output",
                            "ok"
                        )
                        time.sleep(0.8)
                    result = subprocess.run(
                        [sys.executable, str(ENGINE_SCRIPT), "API 觸發"],
                        capture_output=True, text=True, timeout=30,
                        cwd=str(ROOT_DIR)
                    )
                    stats = parse_stats()
                    notify_workflow_complete(stats)
                except Exception as e:
                    notify_workflow_complete({"error": str(e)})
                finally:
                    workflow_state["running"] = False

            threading.Thread(target=run_workflow_thread, daemon=True).start()
            self._json({
                "status": "ok",
                "message": "Workflow 已觸發，事件將透過 SSE 推送",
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

        # Static files
        if path == "/":
            path = "/app-shell.html"
        if path in ("/m", "/mobile"):
            path = "/mobile.html"
        if path in ("/landing", "/buy"):
            path = "/landing.html"

        self.path = path
        return super().do_GET()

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

    def _json(self, data):
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(json.dumps(data, ensure_ascii=False).encode("utf-8"))


# === MAIN ===
def main():
    kill_old_processes()
    local_ip = get_local_ip()

    print("=" * 60)
    print("  ⚡ ESP32 Agent v1.0 — Event-Driven Architecture")
    print("  節點事件驅動 · 閒置零請求 · 執行時實時推送")
    print("=" * 60)
    print(f"  🌐 App:      http://localhost:{PORT}")
    print(f"  📱 Mobile:   http://{local_ip}:{PORT}/mobile.html")
    print(f"  📡 SSE:      /api/events (前端被動接收)")
    print(f"  📝 Log:      {LOG_FILE}")
    print("=" * 60)

    esp_port = check_esp32()
    if esp_port:
        print(f"  🔌 ESP32-S3: {esp_port} ✓")
    else:
        print("  ⚠️  ESP32-S3: 未連接 (模擬模式)")
    print("=" * 60)
    print("  ⚡ 閒置期間: 前端零 HTTP 請求")
    print("  ⚡ 節點執行: SSE 實時推送 → 前端即時更新")
    print("  Ctrl+C 停止")
    print()

    server = http.server.HTTPServer((HOST, PORT), ESP32AgentHandler)

    if not NO_BROWSER:
        webbrowser.open(f"http://localhost:{PORT}")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n  🛑 ESP32 Agent 已停止")
        server.shutdown()


if __name__ == "__main__":
    main()
