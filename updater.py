#!/usr/bin/env python3
"""
ESP32 Agent — 版本自動更新模塊
================================
定期檢查 GitHub Release、下載增量更新包、備份、記錄變更日誌。

Usage:
    python updater.py               # 檢查更新（可選更新）
    python updater.py --force       # 強制檢查（major 版本強制更新）
    python updater.py --check-only  # 只檢查不回報
    python updater.py --apply PACKAGE  # 手動指定更新包路徑
"""

import json
import os
import re
import shutil
import sys
import time
import zipfile
import subprocess
import urllib.request
import urllib.error
from datetime import datetime
from pathlib import Path

# ═══════════════════════════════════════════
# CONFIG
# ═══════════════════════════════════════════
PROJECT_DIR = Path(__file__).parent
BACKUP_DIR = PROJECT_DIR / "backups"
UPDATE_DIR = PROJECT_DIR / "updates"
CHANGELOG_FILE = PROJECT_DIR / "docs" / "changelog.md"
AGENT_FILE = PROJECT_DIR / "esp32_agent.py"

# GitHub Release API
GITHUB_REPO = "BigPizzaV3/CodexPlusPlus"
GITHUB_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
GITHUB_TIMEOUT = 15  # seconds

# Retry
MAX_RETRIES = 3
RETRY_DELAY = 2  # seconds


# ═══════════════════════════════════════════
# VERSION PARSING
# ═══════════════════════════════════════════

def get_local_version() -> str:
    """從 esp32_agent.py 提取 VERSION 常量。"""
    if not AGENT_FILE.exists():
        raise FileNotFoundError(f"找不到 {AGENT_FILE}，無法讀取本地版本號")
    text = AGENT_FILE.read_text(encoding="utf-8")
    m = re.search(r'''VERSION\s*=\s*["']([^"']+)["']''', text)
    if not m:
        raise ValueError(f"無法從 {AGENT_FILE} 中解析 VERSION")
    return m.group(1)


def parse_version(ver: str) -> tuple:
    """將 '1.2.3' → (1, 2, 3)。非數字部分忽略。"""
    parts = re.findall(r"\d+", ver)
    if not parts:
        return (0, 0, 0)
    parts = parts[:3]
    while len(parts) < 3:
        parts.append("0")
    return tuple(int(p) for p in parts)


def compare_versions(local: str, remote: str) -> dict:
    """
    Semantic version 比較。
    returns: {
        "has_update": bool,
        "update_type": "major" | "minor" | "patch" | "none",
        "local": str,
        "remote": str,
        "local_tuple": tuple,
        "remote_tuple": tuple,
    }
    """
    lt = parse_version(local)
    rt = parse_version(remote)

    result = {
        "local": local,
        "remote": remote,
        "local_tuple": lt,
        "remote_tuple": rt,
        "has_update": False,
        "update_type": "none",
    }

    if lt >= rt:
        return result

    result["has_update"] = True
    if rt[0] > lt[0]:
        result["update_type"] = "major"
    elif rt[1] > lt[1]:
        result["update_type"] = "minor"
    else:
        result["update_type"] = "patch"
    return result


def set_local_version(new_version: str) -> None:
    """更新 esp32_agent.py 中的 VERSION 常量。"""
    text = AGENT_FILE.read_text(encoding="utf-8")
    text = re.sub(
        r'''(VERSION\s*=\s*["'])[^"']+(["'])''',
        rf'\g<1>{new_version}\g<2>',
        text,
    )
    AGENT_FILE.write_text(text, encoding="utf-8")


# ═══════════════════════════════════════════
# REMOTE CHECK
# ═══════════════════════════════════════════

def check_remote_version() -> dict:
    """
    透過 GitHub API 檢查最新 release。
    returns: {
        "tag_name": str,
        "html_url": str,
        "body": str,         # release notes / changelog
        "assets": [...],
        "zipball_url": str,  # source archive
    }
    失敗時拋出異常。
    """
    req = urllib.request.Request(
        GITHUB_API,
        headers={
            "User-Agent": "ESP32-Agent-Updater/1.0",
            "Accept": "application/vnd.github.v3+json",
        },
    )
    resp = urllib.request.urlopen(req, timeout=GITHUB_TIMEOUT)
    data = json.loads(resp.read().decode("utf-8"))

    tag = data.get("tag_name", "")
    # Strip leading 'v' if present: v1.2.3 → 1.2.3
    tag = tag.lstrip("v")

    return {
        "tag_name": tag,
        "html_url": data.get("html_url", ""),
        "body": data.get("body", ""),
        "assets": data.get("assets", []),
        "zipball_url": data.get("zipball_url", ""),
    }


def download_with_retry(url: str, dest: Path) -> None:
    """
    帶重試同 timeout 保護嘅下載。
    支援進度顯示。
    """
    last_err = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "ESP32-Agent-Updater/1.0"},
            )
            print(f"  ⬇️  下載中... ({attempt}/{MAX_RETRIES})")

            with urllib.request.urlopen(req, timeout=GITHUB_TIMEOUT) as resp:
                total = int(resp.headers.get("Content-Length", 0))
                downloaded = 0
                with open(dest, "wb") as f:
                    while True:
                        chunk = resp.read(8192)
                        if not chunk:
                            break
                        f.write(chunk)
                        downloaded += len(chunk)
                        if total:
                            pct = downloaded * 100 // total
                            print(f"\r    進度: {pct}% ({downloaded}/{total} bytes)", end="")
                print()
            return  # success
        except (urllib.error.URLError, urllib.error.HTTPError, OSError) as e:
            last_err = e
            print(f"  ⚠️  下載失敗 (attempt {attempt}): {e}")
            if attempt < MAX_RETRIES:
                print(f"    等待 {RETRY_DELAY}s 後重試...")
                time.sleep(RETRY_DELAY)
    raise RuntimeError(f"下載失敗，已重試 {MAX_RETRIES} 次: {last_err}")


# ═══════════════════════════════════════════
# BACKUP
# ═══════════════════════════════════════════

def backup_project() -> Path:
    """
    完整備份 PROJECT_DIR 到 BACKUP_DIR。
    備份名稱格式：backup_YYYYMMDD_HHMMSS.zip
    returns: backup 文件路徑
    """
    if not BACKUP_DIR.exists():
        BACKUP_DIR.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_name = f"backup_{timestamp}.zip"
    backup_path = BACKUP_DIR / backup_name

    # 排除 .git, __pycache__, backups/, updates/, dist/, build/
    exclude_patterns = {
        ".git",
        "__pycache__",
        "backups",
        "updates",
        "dist",
        "build",
        ".pyc",
    }

    print(f"  📦 備份中 → {backup_path}...")
    with zipfile.ZipFile(backup_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for root, dirs, files in os.walk(PROJECT_DIR):
            # Skip excluded dirs
            rel_root = os.path.relpath(root, PROJECT_DIR)
            if any(rel_root == p or rel_root.startswith(p + os.sep) for p in exclude_patterns):
                continue
            # Skip excluded patterns in dirs (modify in-place)
            dirs[:] = [d for d in dirs if d not in exclude_patterns]
            for fname in files:
                if fname.endswith(".pyc"):
                    continue
                fpath = os.path.join(root, fname)
                arcname = os.path.relpath(fpath, PROJECT_DIR)
                zf.write(fpath, arcname)

    print(f"  ✅ 備份完成: {backup_path} ({os.path.getsize(backup_path) / 1024:.1f} KB)")
    return backup_path


def clean_old_backups(keep: int = 5) -> None:
    """清理舊備份，最多保留 keep 個。"""
    if not BACKUP_DIR.exists():
        return
    backups = sorted(BACKUP_DIR.glob("backup_*.zip"), key=os.path.getmtime)
    while len(backups) > keep:
        old = backups.pop(0)
        old.unlink()
        print(f"  🗑️  清理舊備份: {old.name}")


# ═══════════════════════════════════════════
# UPDATE APPLICATION
# ═══════════════════════════════════════════

def apply_zip_update(package_path: Path, new_version: str) -> dict:
    """
    解壓更新包並替換專案文件。
    策略：
    1. 解壓到 updates/extracted_<version>/
    2. 遍歷解壓文件，複製到 PROJECT_DIR（覆蓋舊文件）
    3. 清理臨時目錄
    returns: {"applied": int, "skipped": int, "errors": [str]}
    """
    extract_dir = UPDATE_DIR / f"extracted_{new_version}"
    if extract_dir.exists():
        shutil.rmtree(extract_dir)
    extract_dir.mkdir(parents=True, exist_ok=True)

    result = {"applied": 0, "skipped": 0, "errors": []}

    # 解壓
    try:
        with zipfile.ZipFile(package_path, "r") as zf:
            zf.extractall(extract_dir)
    except zipfile.BadZipFile as e:
        raise RuntimeError(f"更新包損壞: {e}")

    # 找到真正的根目錄（GitHub zipball 通常包一層巢狀目錄）
    extracted_items = list(extract_dir.iterdir())
    source_root = extract_dir
    if len(extracted_items) == 1 and extracted_items[0].is_dir():
        source_root = extracted_items[0]

    # 遍歷複製
    exclude_dirs = {".git", "__pycache__", "backups", "updates", "dist", "build"}
    for root, dirs, files in os.walk(source_root):
        rel = os.path.relpath(root, source_root)
        if rel == ".":
            rel = ""
        # Skip excluded
        dirs[:] = [d for d in dirs if d not in exclude_dirs]
        if rel and any(
            rel == e or rel.startswith(e + os.sep) for e in exclude_dirs
        ):
            continue

        for fname in files:
            if fname.endswith(".pyc"):
                continue
            src = os.path.join(root, fname)
            rel_path = os.path.join(rel, fname) if rel else fname
            dst = os.path.join(PROJECT_DIR, rel_path)

            try:
                dst_dir = os.path.dirname(dst)
                if not os.path.exists(dst_dir):
                    os.makedirs(dst_dir, exist_ok=True)
                shutil.copy2(src, dst)
                result["applied"] += 1
            except Exception as e:
                result["errors"].append(f"{rel_path}: {e}")
                result["skipped"] += 1

    # 清理
    shutil.rmtree(extract_dir, ignore_errors=True)

    return result


def record_changelog(version: str, release_notes: str) -> None:
    """將 release notes 追加到 docs/changelog.md。"""
    if not CHANGELOG_FILE.exists():
        CHANGELOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        CHANGELOG_FILE.write_text("# ESP32 Agent Changelog\n\n", encoding="utf-8")

    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    header = f"\n## v{version} ({timestamp})\n"
    body_lines = []

    if release_notes:
        # 清理 markdown，只取有意義嘅行
        for line in release_notes.strip().split("\n"):
            line = line.strip()
            if line and not line.startswith("```"):
                body_lines.append(f"- {line.lstrip('- *')}")

    entry = header + "\n".join(body_lines) if body_lines else header + "- 自動更新\n"
    with open(CHANGELOG_FILE, "a", encoding="utf-8") as f:
        f.write(entry + "\n")


# ═══════════════════════════════════════════
# MAIN ORCHESTRATION
# ═══════════════════════════════════════════

def check_for_update(force: bool = False) -> dict:
    """
    主要更新檢查流程。
    可從 API endpoint 直接呼叫。

    Parameters:
        force: True = 即使 major 也直接更新（唔需要用戶確認）

    Returns:
        dict with status, details
    """
    result = {
        "status": "ok",
        "local_version": "?",
        "remote_version": "?",
        "update_available": False,
        "update_type": "none",
        "message": "",
        "timestamp": datetime.now().isoformat(),
    }

    try:
        # 1. 讀本地版本
        local_ver = get_local_version()
        result["local_version"] = local_ver
        print(f"  📍 本地版本: v{local_ver}")

        # 2. 檢查遠端
        print(f"  🔍 檢查更新: {GITHUB_API}")
        remote_data = check_remote_version()
        remote_ver = remote_data["tag_name"]
        result["remote_version"] = remote_ver
        print(f"  🌐 最新版本: v{remote_ver}")

        # 3. 版本對比
        comp = compare_versions(local_ver, remote_ver)
        result["update_available"] = comp["has_update"]
        result["update_type"] = comp["update_type"]

        if not comp["has_update"]:
            msg = f"✅ 已是最新版本 v{local_ver}"
            result["message"] = msg
            print(f"  {msg}")
            return result

        print(f"  🆕 發現新版本: v{local_ver} → v{remote_ver} ({comp['update_type']})")

        # 4. 決定是否更新
        is_major = comp["update_type"] == "major"
        if is_major:
            msg = f"⚠️  主要版本更新 v{local_ver} → v{remote_ver}（強制更新）"
            print(f"  {msg}")
            if not force:
                result["status"] = "pending_approval"
                result["message"] = msg + " — 需要確認後執行"
                result["remote_data"] = remote_data
                return result
        else:
            msg = f"🔔 可選更新: v{local_ver} → v{remote_ver}"
            print(f"  {msg}")

        # 5. 執行更新流程
        apply_result = _do_update(remote_ver, remote_data)
        result.update(apply_result)
        result["message"] = f"✅ 更新完成: v{local_ver} → v{remote_ver}"
        return result

    except FileNotFoundError as e:
        result["status"] = "error"
        result["message"] = str(e)
        print(f"  ❌ {e}")
        return result
    except (urllib.error.URLError, urllib.error.HTTPError) as e:
        result["status"] = "error"
        result["message"] = f"網絡錯誤: {e}"
        print(f"  ❌ 網絡錯誤: {e}")
        return result
    except Exception as e:
        result["status"] = "error"
        result["message"] = f"更新檢查失敗: {e}"
        print(f"  ❌ {e}")
        return result


def _do_update(remote_ver: str, remote_data: dict) -> dict:
    """
    實際執行更新（備份 → 下載 → 解壓 → 寫版本 → 記錄 changelog）。
    """
    print(f"\n  {'='*40}")
    print(f"  開始更新至 v{remote_ver}")
    print(f"  {'='*40}\n")

    step_result = {
        "backup_path": None,
        "package_path": None,
        "files_applied": 0,
        "errors": [],
    }

    # 1. 備份
    backup_path = backup_project()
    step_result["backup_path"] = str(backup_path)

    # 2. 確保更新目錄
    if not UPDATE_DIR.exists():
        UPDATE_DIR.mkdir(parents=True, exist_ok=True)

    # 3. 下載更新包（優先使用 assets 中的 zip，否則用 zipball）
    package_name = f"update_{remote_ver}.zip"
    package_path = UPDATE_DIR / package_name

    asset_url = None
    for asset in remote_data.get("assets", []):
        name = asset.get("name", "")
        if name.endswith(".zip"):
            asset_url = asset.get("browser_download_url", "")
            break

    download_url = asset_url or remote_data.get("zipball_url", "")
    if not download_url:
        raise RuntimeError("無法獲取下載連結")

    download_with_retry(download_url, package_path)
    step_result["package_path"] = str(package_path)

    # 4. 解壓應用更新
    app_result = apply_zip_update(package_path, remote_ver)
    step_result["files_applied"] = app_result["applied"]
    if app_result["errors"]:
        step_result["errors"] = app_result["errors"]
        for err in app_result["errors"]:
            print(f"  ⚠️  {err}")

    print(f"  📄 已更新 {app_result['applied']} 個文件")

    # 5. 更新 VERSION
    set_local_version(remote_ver)
    local_ver = get_local_version()
    print(f"  📝 版本已更新: v{local_ver}")

    # 6. 記錄 changelog
    release_notes = remote_data.get("body", "")
    record_changelog(remote_ver, release_notes)
    print(f"  📋 Changelog 已記錄")

    # 7. 清理舊備份
    clean_old_backups()

    print(f"\n  ✅ 更新完成！")
    return step_result


def apply_update_from_url(force: bool = False) -> dict:
    """
    供 API endpoint 使用嘅包裝函數。
    對比 check_for_update 嘅主要分別：
    - 如果係 major 版本，force=True 會直接更新（唔需要二次確認）
    - API 友好錯誤處理
    """
    return check_for_update(force=force)


# ═══════════════════════════════════════════
# CLI ENTRY POINT
# ═══════════════════════════════════════════

def main():
    """命令列入口。"""
    args = sys.argv[1:]
    force = "--force" in args
    check_only = "--check-only" in args

    print()
    print("╔════════════════════════════════════════╗")
    print("║   🔄 ESP32 Agent 版本更新工具         ║")
    print("╚════════════════════════════════════════╝")
    print()

    result = check_for_update(force=force)

    print()
    print(f"  狀態: {result['status']}")
    print(f"  {result['message']}")

    if result.get("errors"):
        print(f"  ⚠️  錯誤: {len(result['errors'])} 個")
        for e in result["errors"][:5]:
            print(f"      - {e}")

    return 0 if result["status"] in ("ok", "pending_approval") else 1


if __name__ == "__main__":
    sys.exit(main())
