import http.server
import json
import threading
import webbrowser
import subprocess
import urllib.request
import os
import sys
from pathlib import Path

ROOT = Path(__file__).parent
TOKEN = ""
done = threading.Event()

class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        html = (ROOT / "github_auth_popup.html").read_text(encoding="utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(html.encode())

    def do_POST(self):
        global TOKEN
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length).decode())
        TOKEN = body.get("token", "")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(b'{"ok":true}')
        done.set()

    def log_message(self, format, *args):
        pass


# Start server
server = http.server.HTTPServer(("127.0.0.1", 9876), H)
t = threading.Thread(target=server.serve_forever, daemon=True)
t.start()

# Open popup
webbrowser.open("http://localhost:9876/auth")
print("AUTH_POPUP_OPENED")

# Wait for token
done.wait(timeout=300)
server.shutdown()

if not TOKEN:
    print("AUTH_TIMEOUT")
    sys.exit(1)

print("TOKEN_RECEIVED")

# Create GitHub repo
data = json.dumps({
    "name": "esp32-agent",
    "description": "ESP32 Agent - Hardware-level desktop automation. Physical USB HID + Local VLM + N8N Workflow + YouTube-to-Workflow.",
    "private": False,
    "auto_init": False,
}).encode()

auth_header = "Bearer " + TOKEN
req = urllib.request.Request(
    "https://api.github.com/user/repos",
    data=data,
    headers={
        "Accept": "application/json",
        "Authorization": auth_header,
        "Content-Type": "application/json",
    },
    method="POST",
)
resp = urllib.request.urlopen(req)
repo = json.loads(resp.read().decode())
print("REPO_CREATED:" + repo["html_url"])

# Push code
os.chdir(str(ROOT))
remote_url = "https://x-access-token:" + TOKEN + "@github.com/" + repo["full_name"] + ".git"
subprocess.run(["git", "remote", "set-url", "origin", remote_url], check=True)
subprocess.run(["git", "push", "-u", "origin", "master"], check=True)
print("PUSH_DONE")
print("GITHUB_URL:" + repo["html_url"])
