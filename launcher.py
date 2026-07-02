#!/usr/bin/env python3
"""
ESP32 Agent · Desktop App Launcher
===================================
一鍵啟動完整桌面應用：
  - HTTP Server (localhost:8080)
  - App Shell (Dashboard + Builder + Editor + Log)
  - Mobile Monitor (同一 WiFi 手機訪問)
  - ESP32 Engine API

Usage:
  python launcher.py              # 預設 port 8080
  python launcher.py --port 9000  # 自訂 port
  python launcher.py --no-browser # 唔自動開 browser
"""

import http.server
import json
import os
import sys
import time
import webbrowser
import subprocess
from pathlib import Path
from datetime import datetime

# === CONFIG ===
PORT = 8080
HOST = "0.0.0.0"  # 0.0.0.0 = LAN 可訪問
ROOT_DIR = Path(__file__).parent
LOG_FILE = ROOT_DIR / "workflow_log.txt"
ENGINE_SCRIPT = ROOT_DIR / "workflow_esp32_agent.py"

# CLI args
if "--port" in sys.argv:
    idx = sys.argv.index("--port")
    PORT = int(sys.argv[idx + 1])
NO_BROWSER = "--no-browser" in sys.argv


def get_local_ip():
    """Get LAN IP for mobile access hint."""
    import socket
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except:
        return "127.0.0.1"


def read_log(tail=30):
    """Read last N lines of log file."""
    if not LOG_FILE.exists():
        return ["尚無日誌記錄"]
    lines = LOG_FILE.read_text(encoding="utf-8").strip().split("\n")
    return lines[-tail:]


def parse_stats():
    """Parse stats from log file."""
    if not LOG_FILE.exists():
        return {"brain": 0, "vision": 0, "action": 0, "ok": 0, "err": 0, "esp_online": False}
    text = LOG_FILE.read_text(encoding="utf-8")
    return {
        "brain": text.count("BRAIN") // 2,
        "vision": text.count("VISION") // 2,
        "action": text.count("ACTION") // 2,
        "ok": text.count("✅"),
        "err": text.count("❌"),
        "esp_online": False,  # updated by ping check
    }


def check_esp32():
    """Quick ESP32 presence check (True/False)"""
    try:
        import serial.tools.list_ports
        for p in serial.tools.list_ports.comports():
            if p.vid == 0x303A and p.pid == 0x1001:
                return True
    except ImportError:
        print("  ⚠️ check_esp32: pyserial not installed")
    except Exception as e:
        print(f"  ⚠️ check_esp32: {e}")
    return False


# === HTTP SERVER ===
class AgentAPIHandler(http.server.SimpleHTTPRequestHandler):
    """Custom handler with API endpoints + static file serving."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT_DIR), **kwargs)

    def log_message(self, format, *args):
        """Quieter logging."""
        ts = datetime.now().strftime("%H:%M:%S")
        print(f"  [{ts}] {args[0]}")

    def do_GET(self):
        path = self.path.split("?")[0]

        # === API ENDPOINTS ===
        if path == "/api/stats":
            stats = parse_stats()
            stats["esp_online"] = check_esp32()
            self.send_json(stats)
            return

        if path == "/api/log":
            lines = read_log(tail=50)
            self.send_json({"lines": lines})
            return

        if path == "/api/ping":
            online = check_esp32()
            self.send_json({"esp_online": online, "time": datetime.now().isoformat()})
            return

        if path == "/api/run":
            # Run workflow engine
            try:
                result = subprocess.run(
                    [sys.executable, str(ENGINE_SCRIPT), "Mobile API 觸發"],
                    capture_output=True, text=True, timeout=30,
                    cwd=str(ROOT_DIR)
                )
                self.send_json({
                    "status": "ok" if result.returncode == 0 else "error",
                    "output": result.stdout[-500:],
                    "stats": parse_stats()
                })
            except subprocess.TimeoutExpired:
                self.send_json({"status": "timeout", "error": "執行超時"})
            except Exception as e:
                self.send_json({"status": "error", "error": str(e)})
            return

        if path == "/api/task" or path.startswith("/api/task"):
            from urllib.parse import parse_qs, urlparse
            qs = parse_qs(urlparse(self.path).query)
            cmd = qs.get("cmd", [""])[0]
            self.send_json({"status": "ok", "command": cmd, "message": f"任務已收到: {cmd}"})
            return

        if path in ("/api/stop", "/api/screenshot", "/api/click", "/api/type", "/api/combo", "/api/win_r"):
            cmd = path.replace("/api/", "")
            self.send_json({
                "status": "ok",
                "command": cmd,
                "message": f"指令 {cmd} 已收到",
                "esp_online": check_esp32()
            })
            return

        # === STATIC FILES ===
        # Default to app-shell.html
        if path == "/":
            path = "/app-shell.html"

        # Mobile redirect
        if path == "/m" or path == "/mobile":
            path = "/mobile.html"

        self.path = path
        return super().do_GET()

    def send_json(self, data):
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(json.dumps(data, ensure_ascii=False).encode("utf-8"))


# === MAIN ===
def main():
    # Kill any old processes on the same port
    import subprocess as _sp
    try:
        for line in _sp.check_output("netstat -ano | findstr :%d" % PORT, shell=True).decode().splitlines():
            parts = line.strip().split()
            if len(parts) >= 5 and "LISTENING" in parts:
                _sp.run(["taskkill", "/PID", parts[-1], "/F"], capture_output=True)
    except: pass

    local_ip = get_local_ip()

    print("=" * 55)
    print("  ⚡ ESP32 Agent · Desktop App Launcher v1.0")
    print("=" * 55)
    print(f"  📂 Root:     {ROOT_DIR}")
    print(f"  🌐 HTTP:     http://{HOST}:{PORT}")
    print(f"  🖥️  App:      http://localhost:{PORT}")
    print(f"  📱 Mobile:   http://{local_ip}:{PORT}/mobile.html")
    print(f"  📝 Log:      {LOG_FILE}")
    print(f"  🐍 Engine:   {ENGINE_SCRIPT}")
    print("=" * 55)

    # Check ESP32
    if check_esp32():
        print("  🔌 ESP32-S3: 已連接 ✓")
    else:
        print("  ⚠️  ESP32-S3: 未連接 (模擬模式)")

    print("=" * 55)
    print("  Ctrl+C 停止伺服器")
    print()

    # Start server
    server = http.server.HTTPServer((HOST, PORT), AgentAPIHandler)

    # Auto-open browser
    if not NO_BROWSER:
        url = f"http://localhost:{PORT}"
        print(f"  🚀 正在打開瀏覽器: {url}")
        webbrowser.open(url)

    print(f"  ✅ 伺服器已啟動，等待連線...\n")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n  🛑 伺服器已停止")
        server.shutdown()


if __name__ == "__main__":
    main()
