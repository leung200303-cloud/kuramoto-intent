"""
config.py — PTCF 統一參數載入與管理
======================================
提供 PTCFConfig 類，集中管理所有黃金參數，
支援 load() / apply(engine) / to_dict() / from_dict()。

黃金參數列表（源於 R8 規格書 §5.4 + 實測調優）：
  threshold=0.3, gamma_tau=0.3, kappa_0=7.5,
  D0=0.005, k_S=4.0, tail_boost（後半0.05, 尾1/4 0.10）

用法：
  from config import PTCFConfig
  cfg = PTCFConfig.load()           # 返回配置字典
  e = PTCFEngine()
  cfg.apply(e)                       # 將所有參數應用到引擎
"""

import json
import os
from typing import Dict, Any, Optional


# ═══════════════════════════════════════════════════════════════════
#  黃金參數表（§5.4 + 實測調優版本）
# ═══════════════════════════════════════════════════════════════════

# 默認配置文件路徑
DEFAULT_CONFIG_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    'ptcf_config.json'
)


class PTCFConfig:
    """PTCF 統一參數配置類

    集中管理所有黃金參數，支援序列化/反序列化，
    以及一鍵應用到 PTCFEngine 實例。

    參數一覽（含 docstring 解釋）：
    ─────────────────────────────────────────────
    threshold : float (default=0.3)
        置信度解碼閾值。當 decoded_symbol 嘅 confidence
        > threshold 先還原原始 token，否則用佔位符。
        值域 [0, 1]。調低令更多 token 被還原。

    gamma_tau : float (default=0.3)
        Δ→τ_horizon 衰減率（§1.5.2）。
        控制時間視野嘅收縮速度，值越高視野收縮越快。
        原始 §5.4 默認 0.5，經實測調優鎖定 0.3。

    kappa_0 : float (default=7.5)
        基底耦合強度（§1.2.1 Kᵢⱼ 嘅 κ₀）。
        值域 [0.01, 10.0]。越高越強耦合→更快同步。
        7.5 為 R8 增強默認值。

    D0 : float (default=0.005)
        噪聲擴散係數（§1.1.1 嘅 D）。
        值域 [0, 1]。越低越少相位隨機漂移。
        原始 0.01，調低至 0.005 以減少長句尾部相位方差堆積。

    k_S : float (default=4.0)
        S sigmoid 斜率（§1.3.2 張力壓縮）。
        值域 [0, 10]。越高 S 響應越陡。
        鎖定 4.0 以降低張力壓縮，保留更多場結構。

    lam : float (default=0.5)
        耦合特徵長度（§1.2.1 exp(-d/λ)）。

    beta : float (default=2.0)
        密度敏感度（§1.2.1 g(ρ) 嘅 β）。

    R_target : float (default=0.5)
        R 目標值（§1.3.1 序參量目標）。

    alpha_T : float (default=0.1)
        溫度調節率。

    S_c : float (default=0.2)
        S 坍縮閾值。

    tau_critical : int (default=5)
        悖論持續閾值（步數）。

    kappa_c : float (default=1.0)
        悖論勢能係數。

    tau_0 : float (default=10.0)
        初始時間視野。

    delta_0 : float (default=0.1)
        偏差閾值。

    sigma_init : float (default=1.0)
        初始線性增長率。

    tail_boost_mid : float (default=0.05)
        後半段 token 嘅 conf boost（用於 decode_phase_to_semantic）。
        當 token_idx > total_tokens * 0.5 時提升 0.05。

    tail_boost_end : float (default=0.10)
        尾 1/4 segment 嘅 conf boost。
        當 token_idx > total_tokens * 0.75 時提升 0.10。

    position_weight : float (default=0.15)
        compute_confidence 嘅 position_weight 參數。
        越靠後嘅 token 畀更高權重（補償相位方差累積）。
        公式：confidence *= (1 + pw * token_idx / total_tokens)。

    dt : float (default=0.01)
        Kuramoto 積分時間步長。
    """

    # ── 黃金參數（鎖定調優值） ──
    threshold: float = 0.3
    gamma_tau: float = 0.3
    kappa_0: float = 7.5
    D0: float = 0.005
    k_S: float = 4.0
    lam: float = 0.5
    beta: float = 2.0
    R_target: float = 0.5
    alpha_T: float = 0.1
    S_c: float = 0.2
    tau_critical: int = 5
    kappa_c: float = 1.0
    tau_0: float = 10.0
    delta_0: float = 0.1
    sigma_init: float = 1.0
    tail_boost_mid: float = 0.05
    tail_boost_end: float = 0.10
    position_weight: float = 0.15
    dt: float = 0.01

    def __init__(self, **kwargs):
        """初始化配置，可傳入任意參數覆蓋默認值。

        Args:
            **kwargs: 要覆蓋嘅參數名=值對。
                      例如 PTCFConfig(kappa_0=8.0, D0=0.003)
        """
        for key, value in self.__class__.__annotations__.items():
            if hasattr(self.__class__, key):
                setattr(self, key, getattr(self.__class__, key))
        # Apply overrides
        for k, v in kwargs.items():
            if hasattr(self, k):
                setattr(self, k, v)
            else:
                raise AttributeError(f"PTCFConfig 無名為 '{k}' 嘅參數")

    # ────────────────────────────────────────────────────────────
    # 序列化
    # ────────────────────────────────────────────────────────────

    def to_dict(self) -> Dict[str, Any]:
        """將當前配置轉為字典（方便 JSON 序列化）"""
        result = {}
        for key in self.__class__.__annotations__:
            if hasattr(self, key):
                result[key] = getattr(self, key)
        return result

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'PTCFConfig':
        """從字典重建配置物件

        Args:
            data: 包含參數名→值嘅字典

        Returns:
            新嘅 PTCFConfig 實例
        """
        return cls(**{
            k: v for k, v in data.items()
            if k in cls.__annotations__
        })

    # ────────────────────────────────────────────────────────────
    # 文件載入/儲存
    # ────────────────────────────────────────────────────────────

    @classmethod
    def load(cls, path: Optional[str] = None) -> 'PTCFConfig':
        """載入配置

        優先從 JSON 文件載入（如有），否則返回默認配置。

        Args:
            path: JSON 配置檔案路徑（可選）。
                  若為 None，檢查 DEFAULT_CONFIG_PATH。

        Returns:
            PTCFConfig 實例
        """
        load_path = path or DEFAULT_CONFIG_PATH
        if os.path.exists(load_path):
            with open(load_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            return cls.from_dict(data)
        # 無文件：返回默認值
        return cls()

    def save(self, path: Optional[str] = None) -> None:
        """將當前配置儲存為 JSON

        Args:
            path: 輸出檔案路徑（可選）。
                  若為 None，使用 DEFAULT_CONFIG_PATH。
        """
        save_path = path or DEFAULT_CONFIG_PATH
        with open(save_path, 'w', encoding='utf-8') as f:
            json.dump(self.to_dict(), f, ensure_ascii=False, indent=2)
        print(f"[config] 配置已儲存到 {save_path}")

    # ────────────────────────────────────────────────────────────
    # 引擎應用
    # ────────────────────────────────────────────────────────────

    def apply(self, engine: Any) -> None:
        """將配置應用到 PTCFEngine 實例

        修改 engine 嘅：
        - engine.params（PTCFDefaults 實例）
        - engine.dt
        - engine.oscillator_pool.D
        - engine._k_cm.kappa_0（如已存在）
        - engine.phase_switcher

        Args:
            engine: PTCFEngine 實例（from main import PTCFEngine）
        """
        # ── 1. PTCFDefaults 參數 ──
        params = engine.params
        param_map = {
            'kappa_0': 'kappa_0',
            'lam': 'lam',
            'D0': 'D0',
            'beta': 'beta',
            'R_target': 'R_target',
            'alpha_T': 'alpha_T',
            'S_c': 'S_c',
            'tau_critical': 'tau_critical',
            'kappa_c': 'kappa_c',
            'tau_0': 'tau_0',
            'gamma_tau': 'gamma_tau',
            'delta_0': 'delta_0',
            'k_S': 'k_S',
            'sigma_init': 'sigma_init',
        }
        for cfg_key, param_attr in param_map.items():
            val = getattr(self, cfg_key, None)
            if val is not None and hasattr(params, param_attr):
                setattr(params, param_attr, val)

        # ── 2. 引擎層參數 ──
        engine.dt = self.dt

        # ── 3. 振子池噪聲 ──
        if hasattr(engine, 'oscillator_pool') and engine.oscillator_pool is not None:
            engine.oscillator_pool.D = self.D0

        # ── 4. 耦合矩陣 K 嘅 kappa_0 ──
        if hasattr(engine, '_k_cm') and engine._k_cm is not None:
            engine._k_cm.kappa_0 = self.kappa_0

        # ── 5. PhaseSwitcher（傳入 gamma_tau） ──
        if hasattr(engine, 'phase_switcher') and engine.phase_switcher is not None:
            if hasattr(engine.phase_switcher, 'gamma_tau'):
                engine.phase_switcher.gamma_tau = self.gamma_tau

        # ── 6. 注入全局變量（供 ptcf_codec 引用） ──
        # threshold 同 tail_boost 已直接寫喺 decode_phase_to_semantic 嘅
        # 代碼入面（ptcf_codec.py line 966-973）。
        # 此處注入為 engine 屬性，供需要時引用。
        engine._config_threshold = self.threshold
        engine._config_tail_boost_mid = self.tail_boost_mid
        engine._config_tail_boost_end = self.tail_boost_end
        engine._config_position_weight = self.position_weight

        print(f"[config] PTCFConfig.apply() 完成："
              f"kappa_0={self.kappa_0}, D0={self.D0}, "
              f"gamma_tau={self.gamma_tau}, k_S={self.k_S}, "
              f"thresh={self.threshold}, pos_w={self.position_weight}")

    # ────────────────────────────────────────────────────────────
    # 顯示
    # ────────────────────────────────────────────────────────────

    def __repr__(self) -> str:
        lines = ["PTCFConfig {"]
        for key in self.__class__.__annotations__:
            if hasattr(self, key):
                lines.append(f"  {key} = {getattr(self, key)!r}")
        lines.append("}")
        return "\n".join(lines)


# ═══════════════════════════════════════════════════════════════════
#  模組級便捷函數
# ═══════════════════════════════════════════════════════════════════

def get_default_config() -> Dict[str, Any]:
    """返回默認黃金參數字典"""
    return PTCFConfig().to_dict()


def save_default_config(path: Optional[str] = None) -> str:
    """將默認配置寫入 JSON 文件

    Args:
        path: 輸出路徑（可選）

    Returns:
        寫入嘅檔案路徑
    """
    cfg = PTCFConfig()
    save_path = path or DEFAULT_CONFIG_PATH
    cfg.save(save_path)
    return save_path
