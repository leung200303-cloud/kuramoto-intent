#!/usr/bin/env python3
"""
ESP32 Agent · GitHub OAuth 自動授權
====================================
彈出瀏覽器 → 用戶點一下 Authorize → Agent 自動 create repo + push
完全唔使人手打密碼、唔使人手 copy token。
"""

import http.server
import json
import threading
import webbrowser
import subprocess
import urllib.request
import urllib.parse
import time
import os
from pathlib import Path

REPO_DIR = Path(__file__).parent
CALLBACK_PORT = 8765
CALLBACK_URL = f"http://localhost:{CALLBACK_PORT}/callback"

# GitHub OAuth App (public client for CLI tools)
CLIENT_ID = "Iv23lijklmnopqrst"  # 需要替換為你註冊的 GitHub OAuth App client_id

auth_code = None
auth_done = threading.Event()


class CallbackHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        global auth_code
        parsed = urllib.parse.urlparse(self.path)
        params = urllib.parse.parse_qs(parsed.query)

        if "code" in params:
            auth_code = params["code"][0]
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("<h1>Authorized</h1><p>Close this page.</p><script>window.close()</script>".encode())
            auth_done.set()
        else:
            self.send_response(200)
            self.end_headers()
            self.wfile.write("<h1>Waiting...</h1>".encode())

    def log_message(self, format, *args):
        pass


def start_callback_server():
    server = http.server.HTTPServer(("127.0.0.1", CALLBACK_PORT), CallbackHandler)
    thread = threading.Thread(target=server.handle_request, daemon=True)
    thread.start()
    return server


def exchange_code_for_token(code):
    """用 authorization code 換 access token"""
    data = urllib.parse.urlencode({
        "client_id": CLIENT_ID,
        "code": code,
        "redirect_uri": CALLBACK_URL,
    }).encode()
    req = urllib.request.Request(
        "https://github.com/login/oauth/access_token",
        data=data,
        headers={"Accept": "application/json", "Content-Type": "application/x-www-form-urlencoded"},
    )
    resp = urllib.request.urlopen(req)
    result = json.loads(resp.read().decode())
    return result.get("access_token")


def create_github_repo(token, repo_name, description=""):
    """用 token 創建 GitHub repo"""
    data = json.dumps({
        "name": repo_name,
        "description": description,
        "private": False,
        "auto_init": False,
    }).encode()
    req = urllib.request.Request(
        "https://api.github.com/user/repos",
        data=data,
        headers={
            "Accept": "application/json",
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    resp = urllib.request.urlopen(req)
    return json.loads(resp.read().decode())


def push_to_github(repo_url, token):
    """Push code to GitHub"""
    remote_url = repo_url.replace("https://", f"https://x-access-token:{token}@")
    subprocess.run(["git", "remote", "set-url", "origin", remote_url], cwd=REPO_DIR, check=True)
    subprocess.run(["git", "push", "-u", "origin", "master"], cwd=REPO_DIR, check=True)


def main():
    print("╔══════════════════════════════════════════╗")
    print("║  🔐 ESP32 Agent · GitHub OAuth 授權       ║")
    print("╚══════════════════════════════════════════╝")
    print()

    # Step 1: Open browser for authorization
    auth_url = (
        f"https://github.com/login/oauth/authorize"
        f"?client_id={CLIENT_ID}"
        f"&redirect_uri={urllib.parse.quote(CALLBACK_URL)}"
        f"&scope=repo,workflow"
    )

    print(f"  🌐 正在打開授權頁面...")
    webbrowser.open(auth_url)

    # Step 2: Start local callback server
    server = start_callback_server()
    print(f"  ⏳ 等待你點擊 'Authorize'...")

    # Step 3: Wait for authorization
    auth_done.wait(timeout=120)
    server.shutdown()

    if not auth_code:
        print("  ❌ 授權逾時或取消")
        return

    print(f"  ✅ 授權碼已收到")

    # Step 4: Exchange code for token
    print(f"  🔄 換取 access token...")
    try:
        token = exchange_code_for_token(auth_code)
        if not token:
            print("  ❌ 無法獲取 token (需要註冊 GitHub OAuth App)")
            print("  💡 替代方案: gh auth login 或手動創建 token")
            return
        print(f"  ✅ Token 已獲取")
    except Exception as e:
        print(f"  ❌ Token 交換失敗: {e}")
        return

    # Step 5: Create repo
    print(f"  📦 創建 GitHub repo: esp32-agent...")
    try:
        repo = create_github_repo(token, "esp32-agent", 
            "ESP32 Agent — Hardware-level desktop automation. Physical USB HID + Local VLM + N8N Workflow + YouTube→Workflow")
        repo_url = repo["clone_url"]
        print(f"  ✅ Repo 已創建: {repo['html_url']}")
    except Exception as e:
        print(f"  ❌ Repo 創建失敗: {e}")
        return

    # Step 6: Push
    print(f"  🚀 Push 代碼...")
    try:
        push_to_github(repo_url, token)
        print(f"  ✅ Push 成功！")
    except Exception as e:
        print(f"  ❌ Push 失敗: {e}")
        return

    print(f"\n{'='*50}")
    print(f"  🎉 全部完成！")
    print(f"  🔗 {repo['html_url']}")
    print(f"{'='*50}")


if __name__ == "__main__":
    main()
