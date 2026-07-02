#!/usr/bin/env python3
"""
ESP32 Agent · System Tray + Background Service
================================================
Windows system tray icon with right-click menu:
  - Open Dashboard (http://localhost:8080)
  - Show Status (ESP online/offline)
  - Restart Service
  - Exit (kill server + tray)

Usage:
  python tray.py              # Start tray + launch server
  python tray.py --no-server  # Tray only (attach to running server)
"""
import os, sys, threading, time, subprocess, webbrowser
from pathlib import Path

ROOT = Path(__file__).parent
SERVER_SCRIPT = str(ROOT / "esp32_agent.py")

try:
    import pystray
    from PIL import Image, ImageDraw
    HAS_TRAY = True
except ImportError:
    HAS_TRAY = False


def create_icon():
    """Create a 64x64 tray icon from assets or generate one."""
    icon_path = ROOT / "assets" / "icon.png"
    if icon_path.exists():
        return Image.open(icon_path).resize((64, 64))
    # Fallback: generate solid color icon
    img = Image.new('RGBA', (64, 64), (17, 17, 24, 255))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([6, 6, 58, 58], radius=6, outline=(203, 166, 247), width=2)
    draw.polygon([(32, 8), (18, 34), (28, 34), (24, 56), (44, 28), (36, 28), (40, 8)], fill=(203, 166, 247))
    return img


class ESP32Tray:
    def __init__(self, no_server=False):
        self.server_proc = None
        self.no_server = no_server
        self.running = True

    def _get_status(self):
        """Check ESP32 and server status."""
        try:
            import urllib.request, json
            r = urllib.request.urlopen("http://127.0.0.1:8080/api/hardware", timeout=3)
            d = json.loads(r.read())
            on = d.get("esp_online", False)
            port = d.get("port", "?")
            actions = d.get("total_actions", 0)
            return f"ESP32: {'✅' if on else '❌'} {port or ''} | {actions} ops"
        except:
            return "Server: ❌ 未運行"

    def _open_dashboard(self):
        webbrowser.open("http://localhost:8080")

    def _restart_server(self):
        if self.server_proc:
            self.server_proc.kill()
        self.server_proc = subprocess.Popen(
            [sys.executable, SERVER_SCRIPT, "--no-browser"],
            cwd=str(ROOT), creationflags=subprocess.CREATE_NO_WINDOW
        )

    def _exit_app(self):
        self.running = False
        if self.server_proc:
            self.server_proc.kill()
        os._exit(0)

    def run(self):
        if not HAS_TRAY:
            print("⚠️  pystray 未安裝。Tray 模式不可用。")
            print("   pip install pystray pillow")
            return

        # Start server if needed
        if not self.no_server:
            self._restart_server()

        icon = create_icon()
        menu = pystray.Menu(
            pystray.MenuItem("📊 ESP32 Agent Dashboard", self._open_dashboard, default=True),
            pystray.MenuItem("🔍 狀態: 檢測中...", None, enabled=False),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("🔄 重啟服務", self._restart_server),
            pystray.MenuItem("🚪 退出", self._exit_app),
        )

        def update_status(icon):
            """Background thread to refresh status every 5s."""
            while self.running:
                try:
                    status = self._get_status()
                    menu.items[1] = pystray.MenuItem(f"🔍 {status}", None, enabled=False)
                    icon.menu = menu
                except:
                    pass
                time.sleep(5)

        threading.Thread(target=update_status, args=(icon,), daemon=True).start()
        icon.run(create_icon(), "ESP32 Agent", menu)


if __name__ == "__main__":
    no_server = "--no-server" in sys.argv
    ESP32Tray(no_server=no_server).run()
