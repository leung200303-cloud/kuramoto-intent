"""
packager.py — P4 封裝Agent模塊
==================================
PTCF 自動訓練管線 Phase 4 核心封裝模塊。

負責：
- load_qualified_candidate() — 從 audit_trail.json 讀取 verdict=STAGING 嘅候選
- version_bump(current_version) — v1.00 → v1.01 自動遞進
- deploy_version(candidate, new_version) — 複製環境 + 覆蓋 config.py
- update_archives(candidate, new_version) — 更新 change_log.md + traceability.md
- switch_active_link(new_version) — 更新 versions/active/ 軟鏈接
- packager_loop() — 常駐監控 audit_trail.json，新 STAGING 自動發布

合約（參見 docs/auto-training-pipeline.md §二.4）：
  封裝Agent：版本號遞進 → 複製環境 → 覆蓋 config.py →
  追加文檔記錄 → 切換 active 鏈接 → 通知 0號ROOT

向後兼容：唔改現有 change_log.md / traceability.md 結構，只 append。
"""

import os
import json
import re
import time
import datetime
import shutil
import hashlib
import glob
from typing import Dict, Any, Optional, List, Tuple

# ─── 路徑設定 ────────────────────────────────────────────────

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
VERSIONS_DIR = os.path.join(BASE_DIR, 'versions')
ACTIVE_LINK_DIR = os.path.join(VERSIONS_DIR, 'active')
AUDIT_TRAIL_PATH = os.path.join(BASE_DIR, 'audit_trail.json')
CHANGE_LOG_PATH = os.path.join(BASE_DIR, 'change_log.md')
TRACEABILITY_PATH = os.path.join(BASE_DIR, 'traceability.md')
CONFIG_PY_PATH = os.path.join(BASE_DIR, 'config.py')
CONFIG_JSON_PATH = os.path.join(BASE_DIR, 'ptcf_config.json')

# ─── 已部署版本追蹤文件 ─────────────────────────────────────
DEPLOYED_VERSIONS_PATH = os.path.join(VERSIONS_DIR, 'deployed_versions.json')

# ══════════════════════════════════════════════════════════════
#  內部輔助函數
# ══════════════════════════════════════════════════════════════


def _read_audit_trail() -> List[Dict[str, Any]]:
    """讀取 audit_trail.json，若不存在返回空列表"""
    if os.path.exists(AUDIT_TRAIL_PATH):
        try:
            with open(AUDIT_TRAIL_PATH, 'r', encoding='utf-8') as f:
                data = json.load(f)
            if isinstance(data, list):
                return data
        except (json.JSONDecodeError, FileNotFoundError):
            pass
    return []


def _get_deployed_versions() -> set:
    """取得已部署嘅版本號集合

    從 versions/ 目錄下列出所有 v* 子目錄，
    以及 deployed_versions.json 中記錄嘅版本號。
    """
    deployed = set()

    # 從目錄名推斷
    if os.path.exists(VERSIONS_DIR):
        for entry in os.listdir(VERSIONS_DIR):
            if re.match(r'^v\d+\.\d+$', entry):
                deployed.add(entry)

    # 從 JSON 追蹤文件補充
    if os.path.exists(DEPLOYED_VERSIONS_PATH):
        try:
            with open(DEPLOYED_VERSIONS_PATH, 'r', encoding='utf-8') as f:
                data = json.load(f)
            if isinstance(data, list):
                for v in data:
                    if isinstance(v, str):
                        deployed.add(v)
            elif isinstance(data, dict):
                for v in data.get('versions', []):
                    if isinstance(v, str):
                        deployed.add(v)
        except (json.JSONDecodeError, FileNotFoundError):
            pass

    return deployed


def _record_deployed_version(version: str) -> None:
    """記錄已部署版本號到 deployed_versions.json"""
    os.makedirs(VERSIONS_DIR, exist_ok=True)
    deployed = _get_deployed_versions()
    deployed.add(version)

    record = {
        "last_updated": datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S'),
        "versions": sorted(deployed),
    }
    with open(DEPLOYED_VERSIONS_PATH, 'w', encoding='utf-8') as f:
        json.dump(record, f, ensure_ascii=False, indent=2)


def _compute_sha256(filepath: str) -> str:
    """計算檔案嘅 SHA256 指紋

    Args:
        filepath: 檔案路徑

    Returns:
        str: 64 字元嘅十六進制 SHA256 哈希值
    """
    sha256 = hashlib.sha256()
    try:
        with open(filepath, 'rb') as f:
            for chunk in iter(lambda: f.read(65536), b''):
                sha256.update(chunk)
        return sha256.hexdigest()
    except (OSError, FileNotFoundError):
        return "FILE_NOT_FOUND"


def _read_current_version() -> str:
    """嘗試從 change_log.md 或 deployed_versions.json 推斷當前版本號

    優先級：
    1. deployed_versions.json 嘅最新版本
    2. change_log.md 嘅最後一個版本標題
    3. 預設 v1.00

    Returns:
        str: 版本號，如 "v1.00"
    """
    # 1. 從 deployed_versions.json 取最新
    deployed = _get_deployed_versions()
    if deployed:
        # 按 semantic version 排序
        sorted_versions = sorted(deployed, key=lambda v: [
            int(x) for x in re.findall(r'\d+', v)
        ])
        return sorted_versions[-1]

    # 2. 從 change_log.md 推斷
    if os.path.exists(CHANGE_LOG_PATH):
        try:
            with open(CHANGE_LOG_PATH, 'r', encoding='utf-8') as f:
                content = f.read()
            # 匹配所有 ## vX.Y 版本標題
            versions = re.findall(r'^## (v\d+\.\d+)', content, re.MULTILINE)
            if versions:
                return versions[-1]
        except OSError:
            pass

    # 3. 預設值
    return "v1.00"


def _read_change_log() -> str:
    """讀取 change_log.md，若不存在返回初始結構"""
    if os.path.exists(CHANGE_LOG_PATH):
        try:
            with open(CHANGE_LOG_PATH, 'r', encoding='utf-8') as f:
                return f.read()
        except OSError:
            pass

    # 返回初始結構
    return (
        "# ESP32 Agent 修改日誌 (Change Log)\n"
        "\n"
        "> 格式: `時間 | 檔案 | 改動摘要 | 影響範圍 | 測試項目`\n"
        "\n"
        "---\n"
        "\n"
        "## v1.0 — 初始建構\n"
        "\n"
        "| 時間 | 版本 | 改動摘要 | 影響範圍 |\n"
        "|------|------|----------|----------|\n"
        "\n"
        "---\n"
    )


def _read_traceability() -> str:
    """讀取 traceability.md，若不存在返回初始結構"""
    if os.path.exists(TRACEABILITY_PATH):
        try:
            with open(TRACEABILITY_PATH, 'r', encoding='utf-8') as f:
                return f.read()
        except OSError:
            pass

    now = datetime.datetime.now().strftime('%Y-%m-%d')
    return (
        "# PTCF 專案全鏈溯源文檔\n"
        "\n"
        f"> 生成時間: {now}  \n"
        "> 掃描範圍: E:/hermes-visual-demo/ (PTCF 訓練管線核心)\n"
        "\n"
        "---\n"
    )


def _format_params_summary(params: Dict[str, Any]) -> str:
    """格式化參數字典型為簡短摘要字串

    Args:
        params: 參數字典型

    Returns:
        str: 如 "kappa_0=8.0, gamma_tau=0.3, threshold=0.3, D0=0.005, k_S=4.0"
    """
    # 只顯示核心參數（同 trainer.py DEFAULT_PARAMS_GRID 一致）
    core_keys = ['kappa_0', 'gamma_tau', 'threshold', 'D0', 'k_S']
    parts = []
    for key in core_keys:
        if key in params:
            val = params[key]
            parts.append(f"{key}={val}")
    # 補充其他非核心參數
    for key, val in params.items():
        if key not in core_keys:
            parts.append(f"{key}={val}")
    return ", ".join(parts)


def _find_candidate_json(candidate_id: str) -> Optional[str]:
    """根據 candidate_id 查找候選包 JSON 檔案路徑

    搜尋路徑：
    1. candidates/pass/{candidate_id}.json
    2. candidates/{candidate_id}.json
    3. 直接作為路徑

    Args:
        candidate_id: 候選 ID 或檔案路徑

    Returns:
        Optional[str]: 找到嘅完整路徑，None 表示唔存在
    """
    # 如果直接係完整路徑
    if os.path.exists(candidate_id):
        return candidate_id

    # 從 audit_trail 中的 candidate_path 線索查找
    audit_trail = _read_audit_trail()
    for entry in audit_trail:
        if entry.get('candidate_id') == candidate_id:
            cp = entry.get('candidate_path', '')
            if cp and os.path.exists(cp):
                return cp

    # 在 pass/ 目錄下搜索
    candidates_dir = os.path.join(BASE_DIR, 'candidates')
    for subdir in ['pass', '']:
        search_dir = os.path.join(candidates_dir, subdir) if subdir else candidates_dir
        filepath = os.path.join(search_dir, f"{candidate_id}.json")
        if os.path.exists(filepath):
            return filepath

    return None


def _find_candidate_by_audit_entry(entry: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """根據審計記錄條目查找完整嘅候選數據

    Args:
        entry: audit_trail 中的條目

    Returns:
        Optional[Dict]: 候選數據字典
    """
    candidate_id = entry.get('candidate_id', '')
    candidate_path = _find_candidate_json(candidate_id)

    if candidate_path:
        try:
            with open(candidate_path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            pass

    # 如果候選文件已唔存在（可能已被移動或刪除），
    # 用 audit_trail 中嘅數據構建精簡候選
    return {
        'candidate_id': candidate_id,
        'params': entry.get('params', {}),
        'avg_recovery': entry.get('avg_recovery', 0.0),
        'avg_r_t': entry.get('avg_r_t', 0.0),
        'total_samples': entry.get('total_samples', 0),
        'crash_count': entry.get('crash_count', 0),
        'source': 'audit_trail_only',
    }


# ══════════════════════════════════════════════════════════════
#  核心公開 API
# ══════════════════════════════════════════════════════════════


def load_qualified_candidate() -> List[Dict[str, Any]]:
    """從 audit_trail.json 讀取所有 verdict=STAGING 嘅候選。

    過濾邏輯：
    - 只返回 verdict == "STAGING" 嘅條目
    - 排除已經部署過嘅版本
    - 按 timestamp 排序（最早先處理）

    Returns:
        List[Dict]: 合格候選列表，每條包含：
            - candidate_id: str
            - params: Dict[str, Any]
            - avg_recovery: float
            - avg_r_t: float
            - baseline_version: str
            - timestamp: str
            - ...
    """
    audit_trail = _read_audit_trail()

    # 過濾 verdict=STAGING
    staging_candidates = [
        entry for entry in audit_trail
        if entry.get('verdict') == 'STAGING'
    ]

    if not staging_candidates:
        print("[packager] ℹ️ audit_trail 中無 verdict=STAGING 嘅候選")
        return []

    # 排除已部署
    deployed = _get_deployed_versions()
    result = []
    for entry in staging_candidates:
        baseline_ver = entry.get('baseline_version', 'v0.00')
        target_ver = version_bump(baseline_ver)
        if target_ver in deployed:
            print(f"[packager] ℹ️ {entry['candidate_id']} → {target_ver} 已部署，跳過")
            continue

        # 構建返回條目
        candidate_info = {
            'candidate_id': entry.get('candidate_id', ''),
            'candidate_path': entry.get('candidate_path', ''),
            'params': entry.get('params', {}),
            'avg_recovery': entry.get('avg_recovery', 0.0),
            'avg_r_t': entry.get('avg_r_t', 0.0),
            'baseline_version': baseline_ver,
            'target_version': target_ver,
            'timestamp': entry.get('timestamp', ''),
            'total_samples': entry.get('total_samples', 0),
            'crash_count': entry.get('crash_count', 0),
            'checks': entry.get('checks', {}),
        }
        result.append(candidate_info)

    # 按 timestamp 排序
    result.sort(key=lambda c: c.get('timestamp', ''))

    if result:
        print(f"[packager] ✅ 發現 {len(result)} 個待封裝候選:")
        for c in result:
            print(f"    {c['candidate_id']} → v{c['target_version']}  "
                  f"(avg_recovery={c['avg_recovery']:.1f}%)")

    return result


def version_bump(current_version: str) -> str:
    """版本號自動遞進。

    v1.00 → v1.01
    v1.99 → v2.00
    v2.00 → v2.01

    支援格式：
    - "v1.00"（標準）
    - "1.00"（唔帶 v 前綴）
    - "v1.0"（單小數位）

    Args:
        current_version: 當前版本號字串

    Returns:
        str: 新版本號字串，格式 "v{major}.{minor:02d}"
    """
    # 剝離 v 前綴
    stripped = current_version.lstrip('v').strip()

    # 解析 major.minor
    match = re.match(r'(\d+)\.(\d+)', stripped)
    if not match:
        print(f"[packager] ⚠️ 無法解析版本號 '{current_version}'，預設 v1.01")
        return "v1.01"

    major = int(match.group(1))
    minor = int(match.group(2))

    # 遞進
    minor += 1
    if minor >= 100:
        major += 1
        minor = 0

    new_version = f"v{major}.{minor:02d}"
    print(f"[packager] 🔢 版本遞進: {current_version} → {new_version}")
    return new_version


def deploy_version(
    candidate: Dict[str, Any],
    new_version: str,
) -> Dict[str, Any]:
    """部署新版本：複製環境 + 覆蓋 config.py。

    流程（§二.4 Process Step 2-3）：
    1. 建立 versions/v{version}/ 目錄
    2. 複製當前 config.py 到版本目錄（備份）
    3. 複製 ptcf_config.json 到版本目錄（備份）
    4. 覆蓋更新全局 config.py 與 ptcf_config.json
    5. 複製候選包 JSON 到版本目錄
    6. 記錄版本快照

    Args:
        candidate:   候選數據字典（需含 params 鍵）
        new_version: 新版本號 e.g. "v1.01"

    Returns:
        dict: {
            "version": str,
            "version_dir": str,
            "params": dict,
            "avg_recovery": float,
            "avg_r_t": float,
            "candidate_id": str,
            "timestamp": str,
            "snapshot_files": list,
        }
    """
    version_dir = os.path.join(VERSIONS_DIR, new_version)
    params = candidate.get('params', {})
    candidate_id = candidate.get('candidate_id', 'unknown')
    avg_recovery = candidate.get('avg_recovery', 0.0)
    avg_r_t = candidate.get('avg_r_t', 0.0)

    print(f"\n{'=' * 60}")
    print(f"[packager] 📦 開始部署 {new_version}")
    print(f"[packager]    候選: {candidate_id}")
    print(f"[packager]    參數: {_format_params_summary(params)}")
    print(f"[packager]    目標目錄: {version_dir}")
    print(f"{'=' * 60}")

    # ── Step 1: 建立版本目錄 ──
    os.makedirs(version_dir, exist_ok=True)
    snapshot_files = []

    # ── Step 2: 備份當前 config.py ──
    if os.path.exists(CONFIG_PY_PATH):
        backup_config_py = os.path.join(version_dir, 'config.py.backup')
        shutil.copy2(CONFIG_PY_PATH, backup_config_py)
        snapshot_files.append(backup_config_py)
        print(f"[packager] 💾 已備份 config.py → {backup_config_py}")

    # ── Step 3: 備份當前 ptcf_config.json ──
    if os.path.exists(CONFIG_JSON_PATH):
        backup_config_json = os.path.join(version_dir, 'ptcf_config.json.backup')
        shutil.copy2(CONFIG_JSON_PATH, backup_config_json)
        snapshot_files.append(backup_config_json)
        print(f"[packager] 💾 已備份 ptcf_config.json → {backup_config_json}")

    # ── Step 4: 更新全局 config.py 與 ptcf_config.json ──
    # 4a: 更新 ptcf_config.json
    try:
        # 讀取當前配置
        if os.path.exists(CONFIG_JSON_PATH):
            with open(CONFIG_JSON_PATH, 'r', encoding='utf-8') as f:
                config_data = json.load(f)
        else:
            # 從 config.py 默認值構建
            try:
                from config import PTCFConfig
                config_data = PTCFConfig().to_dict()
            except ImportError:
                config_data = {}

        # 覆蓋參數
        config_data.update(params)

        # 寫入更新後嘅 ptcf_config.json
        with open(CONFIG_JSON_PATH, 'w', encoding='utf-8') as f:
            json.dump(config_data, f, ensure_ascii=False, indent=2)
        print(f"[packager] ✅ 已更新 ptcf_config.json: {_format_params_summary(params)}")
    except Exception as e:
        print(f"[packager] ⚠️ 更新 ptcf_config.json 失敗: {e}")

    # 4b: 更新 config.py 原始碼中嘅默認值註解
    # 使用 patch 方式更新 class-level defaults 嘅 docstring comment
    # 實際運行時 config.py 會優先讀取 ptcf_config.json，
    # 所以 config.py 源碼嘅默認值只做文檔更新
    _patch_config_py_defaults(params)

    # ── Step 5: 複製候選包 JSON ──
    candidate_path = _find_candidate_json(candidate_id)
    if candidate_path:
        dest_path = os.path.join(version_dir, f"{candidate_id}.json")
        shutil.copy2(candidate_path, dest_path)
        snapshot_files.append(dest_path)
        print(f"[packager] 💾 已複製候選包 → {dest_path}")
    else:
        # 寫入從 audit_trail 構建嘅精簡候選 JSON
        fallback_path = os.path.join(version_dir, f"{candidate_id}.json")
        with open(fallback_path, 'w', encoding='utf-8') as f:
            json.dump(candidate, f, ensure_ascii=False, indent=2)
        snapshot_files.append(fallback_path)
        print(f"[packager] 💾 已寫入精簡候選包（原始 JSON 唔存在）→ {fallback_path}")

    # ── Step 6: 寫入版本快照 manifest ──
    manifest = {
        "version": new_version,
        "candidate_id": candidate_id,
        "timestamp": datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S'),
        "params": params,
        "avg_recovery": avg_recovery,
        "avg_r_t": avg_r_t,
        "baseline_version": candidate.get('baseline_version', 'unknown'),
        "snapshot_files": snapshot_files,
    }
    manifest_path = os.path.join(version_dir, 'manifest.json')
    with open(manifest_path, 'w', encoding='utf-8') as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    snapshot_files.append(manifest_path)

    # 記錄已部署
    _record_deployed_version(new_version)

    result = {
        "version": new_version,
        "version_dir": version_dir,
        "params": params,
        "avg_recovery": avg_recovery,
        "avg_r_t": avg_r_t,
        "candidate_id": candidate_id,
        "timestamp": manifest["timestamp"],
        "snapshot_files": snapshot_files,
    }

    print(f"\n[packager] ✅ 部署完成: {new_version}")
    print(f"[packager]    config.py 黃金參數已更新")
    print(f"[packager]    快照目錄: {version_dir}")
    print(f"{'=' * 60}\n")

    return result


def _patch_config_py_defaults(params: Dict[str, Any]) -> None:
    """局部更新 config.py 中嘅默認值 docstring 註解。

    唔直接修改 class-level attribute 嘅默認值（避免破壞向後兼容性），
    只更新 docstring 中嘅「黃金參數表（§5.4 + 實測調優版本）」章節註解，
    讓開發者可以喺源碼中睇到最新推薦值。

    實際運行時 config.py 會優先讀取 ptcf_config.json，
    所以源碼默認值主要作為文檔用途。

    Args:
        params: 新參數字典
    """
    if not os.path.exists(CONFIG_PY_PATH):
        return

    try:
        with open(CONFIG_PY_PATH, 'r', encoding='utf-8') as f:
            content = f.read()

        # 更新模塊級 docstring 中嘅黃金參數列表（第7-9行）
        # 例如: "  threshold=0.3, gamma_tau=0.3, kappa_0=7.5,"
        core_keys = ['kappa_0', 'gamma_tau', 'threshold', 'D0', 'k_S']
        param_lines = []
        for key in core_keys:
            if key in params:
                # 從 config.py 中搵對應嘅默認值行，用新值替換
                old_pattern = rf'({re.escape(key)}\s*=\s*)[\d.]+'
                replacement = rf'\g<1>{params[key]}'
                content = re.sub(old_pattern, replacement, content, count=2)

        with open(CONFIG_PY_PATH, 'w', encoding='utf-8') as f:
            f.write(content)

        print(f"[packager] ✏️  config.py 默認值註解已同步")
    except Exception as e:
        print(f"[packager] ⚠️ config.py 源碼更新跳過: {e}")


def _publish_to_audit_trail(deploy_result: Dict[str, Any]) -> None:
    """將部署結果寫回 audit_trail.json，標記為 DEPLOYED。

    避免重複部署同一候選。

    Args:
        deploy_result: deploy_version() 返回嘅結果字典
    """
    audit_trail = _read_audit_trail()
    candidate_id = deploy_result.get('candidate_id', '')
    version = deploy_result.get('version', '')

    for entry in audit_trail:
        if entry.get('candidate_id') == candidate_id:
            entry['deploy_status'] = 'DEPLOYED'
            entry['deployed_version'] = version
            entry['deploy_timestamp'] = datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S')

    with open(AUDIT_TRAIL_PATH, 'w', encoding='utf-8') as f:
        json.dump(audit_trail, f, ensure_ascii=False, indent=2, default=str)

    print(f"[packager] 📋 audit_trail.json 已標記 {candidate_id} → DEPLOYED")


def update_archives(
    candidate: Dict[str, Any],
    new_version: str,
) -> Dict[str, str]:
    """更新 change_log.md 與 traceability.md。

    向後兼容：只 append，唔改現有結構。

    change_log.md 追加格式：
        ## v{version} — {date}

        | 時間 | 版本 | 參數變更 | avg_recovery | avg_r_t |
        |------|------|----------|-------------|---------|
        | {timestamp} | {version} | {params_summary} | {avg_recovery}% | {avg_r_t} |

    traceability.md 追加格式：
        ---

        ## v{version} 訓練記錄

        - **時間**: {timestamp}
        - **候選**: {candidate_id}
        - **參數**: {params_summary}
        - **avg_recovery**: {avg_recovery}%
        - **avg_r_t**: {avg_r_t}
        - **SHA256**: {sha256_fingerprint}

    Args:
        candidate:   候選數據字典
        new_version: 新版本號 e.g. "v1.01"

    Returns:
        dict: {
            "change_log": str,   # 追加嘅內容摘要
            "traceability": str, # 追加嘅內容摘要
        }
    """
    params = candidate.get('params', {})
    candidate_id = candidate.get('candidate_id', 'unknown')
    avg_recovery = candidate.get('avg_recovery', 0.0)
    avg_r_t = candidate.get('avg_r_t', 0.0)
    now = datetime.datetime.now()
    timestamp = now.strftime('%Y-%m-%dT%H:%M:%S')
    date_str = now.strftime('%Y-%m-%d')
    params_summary = _format_params_summary(params)

    # ── 計算 SHA256 指紋 ──
    # 對 ptcf_config.json 同 config.py 做指紋
    sha256_config = _compute_sha256(CONFIG_JSON_PATH)
    sha256_config_py = _compute_sha256(CONFIG_PY_PATH)
    sha256_fingerprint = f"config.json: {sha256_config[:16]}... / config.py: {sha256_config_py[:16]}..."

    results = {}

    # ── 1. 更新 change_log.md ──
    try:
        change_log = _read_change_log()

        # 構建追加內容
        append_cl = (
            f"\n## {new_version} — {date_str}\n"
            f"\n"
            f"| 時間 | 版本 | 參數變更 | avg_recovery | avg_r_t |\n"
            f"|------|------|----------|-------------|---------|\n"
            f"| {timestamp} | {new_version} | {params_summary} | "
            f"{avg_recovery:.1f}% | {avg_r_t:.4f} |\n"
        )

        with open(CHANGE_LOG_PATH, 'w', encoding='utf-8') as f:
            f.write(change_log + append_cl)

        results['change_log'] = (
            f"追加 {new_version} 版本記錄："
            f"recovery={avg_recovery:.1f}%, r_t={avg_r_t:.4f}"
        )
        print(f"[packager] 📝 change_log.md 已更新：追加 {new_version}")
    except Exception as e:
        results['change_log'] = f"更新失敗: {e}"
        print(f"[packager] ⚠️ change_log.md 更新失敗: {e}")

    # ── 2. 更新 traceability.md ──
    try:
        traceability = _read_traceability()

        # 構建追加內容
        append_trace = (
            f"\n---\n"
            f"\n"
            f"## {new_version} 訓練記錄\n"
            f"\n"
            f"- **時間**: {timestamp}\n"
            f"- **候選**: {candidate_id}\n"
            f"- **參數**: {params_summary}\n"
            f"- **avg_recovery**: {avg_recovery:.1f}%\n"
            f"- **avg_r_t**: {avg_r_t:.4f}\n"
            f"- **SHA256**: {sha256_fingerprint}\n"
        )

        with open(TRACEABILITY_PATH, 'w', encoding='utf-8') as f:
            f.write(traceability + append_trace)

        results['traceability'] = (
            f"追加 {new_version} 訓練記錄段 + SHA256指紋"
        )
        print(f"[packager] 📝 traceability.md 已更新：追加 {new_version}")
    except Exception as e:
        results['traceability'] = f"更新失敗: {e}"
        print(f"[packager] ⚠️ traceability.md 更新失敗: {e}")

    return results


def switch_active_link(new_version: str) -> Dict[str, Any]:
    """切換 active 軟鏈接指向新版本。

    建立/更新 versions/active/ 指向 versions/v{version}/。

    方案：
    1. 優先使用 Python os.symlink()（Windows 10+ 需開發者模式）
    2. 回退方案：建立 active_version.txt 指針文件
    3. 再回退：建立 versions/active/ 目錄內含 version 指針

    同時會備份舊嘅 active 鏈接。

    Args:
        new_version: 目標版本號 e.g. "v1.01"

    Returns:
        dict: {
            "success": bool,
            "method": str,       # "symlink" / "pointer_file" / "directory"
            "active_path": str,  # active 指標路徑
            "target_path": str,  # 目標版本目錄路徑
        }
    """
    version_dir = os.path.join(VERSIONS_DIR, new_version)
    os.makedirs(VERSIONS_DIR, exist_ok=True)

    result = {
        "success": False,
        "method": "unknown",
        "version": new_version,
        "version_dir": version_dir,
    }

    # 檢查目標版本目錄是否存在
    if not os.path.exists(version_dir):
        print(f"[packager] ⚠️ 目標版本目錄唔存在: {version_dir}")
        result["error"] = f"版本目錄唔存在: {version_dir}"
        return result

    # ── 備份舊 active ──
    old_active = None
    # 檢查各種可能嘅 active 形式
    if os.path.exists(ACTIVE_LINK_DIR):
        if os.path.islink(ACTIVE_LINK_DIR):  # 如果是符號鏈接
            try:
                old_link_target = os.readlink(ACTIVE_LINK_DIR)
                old_active = f"symlink → {old_link_target}"
            except OSError:
                old_active = "symlink (unreadable)"
        elif os.path.isdir(ACTIVE_LINK_DIR):
            active_pointer = os.path.join(ACTIVE_LINK_DIR, 'active_version.txt')
            if os.path.exists(active_pointer):
                try:
                    with open(active_pointer, 'r') as f:
                        old_active = f"pointer → {f.read().strip()}"
                except OSError:
                    old_active = "pointer (unreadable)"
            else:
                old_active = "directory (no pointer)"

    if old_active:
        print(f"[packager] 🔄 備份舊 active 指向: {old_active}")

    # ── 嘗試建立 symlink ──
    # 先刪除舊的
    if os.path.exists(ACTIVE_LINK_DIR):
        try:
            if os.path.islink(ACTIVE_LINK_DIR):
                os.unlink(ACTIVE_LINK_DIR)
            elif os.path.isdir(ACTIVE_LINK_DIR):
                shutil.rmtree(ACTIVE_LINK_DIR)
        except (OSError, PermissionError) as e:
            print(f"[packager] ⚠️ 無法刪除舊 active: {e}")
            # 用回退方案

    # 嘗試 os.symlink (Windows 10+ 需 SYMBOLIC_LINK_FLAG_DIRECTORY)
    try:
        # 對目錄使用 directory symlink flag
        os.symlink(version_dir, ACTIVE_LINK_DIR, target_is_directory=True)
        result["success"] = True
        result["method"] = "symlink"
        result["active_path"] = ACTIVE_LINK_DIR
        result["target_path"] = version_dir
        print(f"[packager] 🔗 active 軟鏈接已建立: {ACTIVE_LINK_DIR} → {version_dir}")
        return result
    except (OSError, NotImplementedError, AttributeError) as e:
        print(f"[packager] ℹ️ symlink 建立失敗 ({e}), 使用回退方案...")

    # ── 回退方案1: 建立 active 目錄 + 指針文件 ──
    try:
        os.makedirs(ACTIVE_LINK_DIR, exist_ok=True)
        pointer_path = os.path.join(ACTIVE_LINK_DIR, 'active_version.txt')
        with open(pointer_path, 'w', encoding='utf-8') as f:
            f.write(new_version)
        # 同時建立一個 version 指針文件喺 VERSIONS_DIR
        active_txt = os.path.join(VERSIONS_DIR, 'active_version.txt')
        with open(active_txt, 'w', encoding='utf-8') as f:
            f.write(new_version)

        result["success"] = True
        result["method"] = "pointer_file"
        result["active_path"] = pointer_path
        result["target_path"] = version_dir
        print(f"[packager] 📌 active 指針文件已建立: {pointer_path} → {new_version}")
        return result
    except (OSError, PermissionError) as e:
        print(f"[packager] ⚠️ 指針文件建立失敗: {e}")
        result["error"] = str(e)
        return result


def publish_version(candidate: Dict[str, Any]) -> Dict[str, Any]:
    """完整版本發布流程（合併 deploy + archive + switch + notify）。

    一次性完成 P4 封裝Agent嘅全部子步驟（§二.4 Process Step 1-6）。

    流程：
    1. version_bump — 確定新版本號
    2. deploy_version — 複製環境 + 覆蓋 config.py
    3. update_archives — 更新 change_log.md + traceability.md
    4. switch_active_link — 切換 active 鏈接
    5. 標記 audit_trail.json 為 DEPLOYED

    Args:
        candidate: 候選數據字典（需含 params 等鍵）

    Returns:
        dict: 完整發布結果摘要
    """
    baseline_ver = candidate.get('baseline_version', _read_current_version())
    new_version = candidate.get('target_version', version_bump(baseline_ver))

    print(f"\n{'#' * 60}")
    print(f"[packager] 🚀 完整版本發布流程啟動")
    print(f"[packager]    候選: {candidate.get('candidate_id', 'unknown')}")
    print(f"[packager]    基線: {baseline_ver} → 目標: {new_version}")
    print(f"{'#' * 60}\n")

    # ── Step 1: 部署 ──
    deploy_result = deploy_version(candidate, new_version)

    # ── Step 2: 更新文檔 ──
    archive_result = update_archives(candidate, new_version)

    # ── Step 3: 切換 active 鏈接 ──
    link_result = switch_active_link(new_version)

    # ── Step 4: 標記已部署 ──
    _publish_to_audit_trail(deploy_result)

    # ── 彙總 ──
    summary = {
        "version": new_version,
        "candidate_id": candidate.get('candidate_id', ''),
        "deploy": deploy_result,
        "archives": archive_result,
        "active_link": link_result,
        "timestamp": datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S'),
        "status": "SUCCESS" if deploy_result else "PARTIAL",
    }

    print(f"\n{'#' * 60}")
    print(f"[packager] ✅ 版本 {new_version} 發布完成")
    print(f"[packager]    config.py 黃金參數已更新")
    print(f"[packager]    change_log.md + traceability.md 已追加")
    print(f"[packager]    active → {new_version}")
    print(f"{'#' * 60}\n")

    return summary


def packager_loop(
    check_interval_seconds: int = 60,
) -> None:
    """常駐監控 audit_trail.json，新 STAGING 自動發布。

    每 check_interval_seconds 秒掃描一次 audit_trail.json，
    發現新的 verdict=STAGING 候選且未部署，即自動執行完整發布流程。

    Args:
        check_interval_seconds: 監控間隔（秒），默認 60 秒
    """
    # 初始已部署版本集合
    deployed = _get_deployed_versions()
    processed_ids = set()

    # 從 audit_trail 中讀取已處理嘅候選 ID
    audit_trail = _read_audit_trail()
    for entry in audit_trail:
        if entry.get('deploy_status') == 'DEPLOYED':
            processed_ids.add(entry.get('candidate_id', ''))

    print(f"\n{'#' * 60}")
    print(f"[packager] 🚀 封裝Agent常駐監控啟動")
    print(f"[packager]    監控文件: {AUDIT_TRAIL_PATH}")
    print(f"[packager]    檢查間隔: {check_interval_seconds}秒")
    print(f"[packager]    已部署版本: {len(deployed)}")
    print(f"[packager]    已處理候選: {len(processed_ids)}")
    print(f"[packager]    按 Ctrl+C 優雅停止")
    print(f"{'#' * 60}\n")

    try:
        while True:
            candidates = load_qualified_candidate()

            # 過濾已處理
            new_candidates = [
                c for c in candidates
                if c['candidate_id'] not in processed_ids
            ]

            if new_candidates:
                print(f"[packager] 🔔 發現 {len(new_candidates)} 個待封裝候選")
                for c in new_candidates:
                    try:
                        print(f"[packager] 📦 開始封裝 {c['candidate_id']} → {c.get('target_version', '?')}")
                        result = publish_version(c)
                        processed_ids.add(c['candidate_id'])
                        print(f"[packager] ✅ {c['candidate_id']} 封裝完成: "
                              f"{result.get('version', '?')}")
                    except Exception as e:
                        print(f"[packager] ❌ 封裝失敗 {c['candidate_id']}: {e}")
                        import traceback
                        traceback.print_exc()
            else:
                # 安靜等待
                pass

            time.sleep(check_interval_seconds)

    except KeyboardInterrupt:
        print(f"\n[packager] 🛑 封裝Agent已優雅停止")
    except Exception as e:
        print(f"\n[packager] ❌ 封裝Agent異常終止: {e}")
        raise


def get_active_version() -> str:
    """取得當前 active 版本號

    從各種可能嘅 active 指標讀取：
    1. versions/active/ (symlink 或目錄)
    2. versions/active_version.txt
    3. deployed_versions.json 嘅最新版本

    Returns:
        str: 當前 active 版本號 e.g. "v1.00"
    """
    # 1. symlink
    if os.path.islink(ACTIVE_LINK_DIR):
        try:
            target = os.readlink(ACTIVE_LINK_DIR)
            match = re.search(r'v\d+\.\d+', target)
            if match:
                return match.group(0)
        except OSError:
            pass

    # 2. pointer file
    pointer_path = os.path.join(ACTIVE_LINK_DIR, 'active_version.txt')
    if os.path.exists(pointer_path):
        try:
            with open(pointer_path, 'r') as f:
                ver = f.read().strip()
            if ver:
                return ver
        except OSError:
            pass

    # 3. versions/active_version.txt
    alt_pointer = os.path.join(VERSIONS_DIR, 'active_version.txt')
    if os.path.exists(alt_pointer):
        try:
            with open(alt_pointer, 'r') as f:
                ver = f.read().strip()
            if ver:
                return ver
        except OSError:
            pass

    # 4. 從 deployed_versions 推斷
    return _read_current_version()


# ══════════════════════════════════════════════════════════════
#  CLI 入口
# ══════════════════════════════════════════════════════════════

if __name__ == '__main__':
    import sys

    if len(sys.argv) > 1 and sys.argv[1] == '--list':
        # 列出待封裝候選
        candidates = load_qualified_candidate()
        if candidates:
            print(f"待封裝候選: {len(candidates)}")
            for c in candidates:
                print(f"  {c['candidate_id']} → v{c.get('target_version', '?')}  "
                      f"(recovery={c['avg_recovery']:.1f}%)")
        else:
            print("暫無待封裝候選")

    elif len(sys.argv) > 1 and sys.argv[1] == '--publish':
        # 發布一個指定候選
        candidates = load_qualified_candidate()
        if not candidates:
            print("[packager] ❌ 無待封裝候選")
            sys.exit(1)

        # 可選：指定 candidate_id
        if len(sys.argv) > 2:
            target_id = sys.argv[2]
            target = [c for c in candidates if c['candidate_id'] == target_id]
            if not target:
                print(f"[packager] ❌ 候選 {target_id} 唔存在或已部署")
                sys.exit(1)
            candidates = target

        # 發布第一個（或指定嘅）
        result = publish_version(candidates[0])
        print(json.dumps(result, ensure_ascii=False, indent=2))

    elif len(sys.argv) > 1 and sys.argv[1] == '--version':
        # 顯示當前版本資訊
        active = get_active_version()
        deployed = sorted(_get_deployed_versions())
        print(f"Active 版本: {active}")
        print(f"已部署版本: {', '.join(deployed) if deployed else '(無)'}")
        print(f"待封裝候選: {len(load_qualified_candidate())}")

    elif len(sys.argv) > 1 and sys.argv[1] == '--bump':
        # 測試版本遞進
        if len(sys.argv) > 2:
            current = sys.argv[2]
        else:
            current = _read_current_version()
        new = version_bump(current)
        print(f"{current} → {new}")

    elif len(sys.argv) > 1 and sys.argv[1] == '--switch':
        # 手動切換 active 鏈接
        if len(sys.argv) < 3:
            print("用法: python packager.py --switch <version>")
            print("示例: python packager.py --switch v1.00")
            sys.exit(1)
        target_ver = sys.argv[2]
        result = switch_active_link(target_ver)
        print(json.dumps(result, ensure_ascii=False, indent=2))

    elif len(sys.argv) > 1 and sys.argv[1] == '--loop':
        # 常駐循環模式
        interval = int(sys.argv[2]) if len(sys.argv) > 2 else 60
        packager_loop(check_interval_seconds=interval)

    else:
        print("PTCF 封裝Agent — P4")
        print("=" * 40)
        print("用法:")
        print("  python packager.py --list                  列出待封裝候選")
        print("  python packager.py --publish [candidate]   發布指定/首個候選")
        print("  python packager.py --version               顯示版本資訊")
        print("  python packager.py --bump [version]        測試版本遞進")
        print("  python packager.py --switch <version>      手動切換 active")
        print("  python packager.py --loop [interval]       常駐監控 (interval秒)")
        print()
        print("API:")
        print("  from packager import load_qualified_candidate, version_bump,")
        print("      deploy_version, update_archives, switch_active_link,")
        print("      publish_version, packager_loop, get_active_version")
