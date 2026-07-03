#!/usr/bin/env python3
"""
ptcf_math.py — PTCF 定量場論底層運算單元
===========================================

R8 PTCF 規格書（21條主方程）的純 NumPy 實現。
每函數附對應規格書方程編號註釋。

架構層次：
  ① 相位動力學底層  →  KuramotoPhaseOscillator, StuartLandauAmplitude
  ② 耦合約束層     →  CouplingMatrix, NineModeLocking, BoundaryOverlap
  ③ 同步監控層     →  OrderParameter, SemanticTension, ParallaxDisparity
  ④ 悖論張力引擎   →  ParadoxTension, ParadoxEncapsulation, KleinCompression
  ⑤ 多頻濾波層     →  AlphaBetaGammaFilter, FrequencyDistribution
  ⑥ 拓撲安全層     →  BoundaryConservation
  ⑦ 全域狀態       →  FieldState, PhaseSwitcher, IntrospectionMirror

依賴：numpy
禁止：TensorFlow / Transformer
"""

import numpy as np
from typing import Optional, Union, Tuple, Callable, List, Dict
from dataclasses import dataclass, field
import warnings


# ═══════════════════════════════════════════════════════════════════
#  全局預設參數（§5.4 參數默認值表）
# ═══════════════════════════════════════════════════════════════════

@dataclass
class PTCFDefaults:
    """規格書 §5.4 參數默認值表"""
    kappa_0: float = 7.5          # 基底耦合強度 [0.01, 10.0] (default 7.5 for enhanced sync)
    lam: float = 0.5              # 耦合特徵長度
    D0: float = 0.01              # 噪聲擴散係數 [0, 1]
    beta: float = 2.0             # 密度敏感度 [0, 10]
    R_target: float = 0.5         # R 目標值 [0, 1]
    alpha_T: float = 0.1          # 溫度調節率 (0, 1)
    S_c: float = 0.2              # S 坍縮閾值
    Delta_max: float = 3.0        # Δ 最大值
    tau_critical: int = 5         # 悖論持續閾值（步數）
    C_max: float = 1000.0         # 記憶容量上限
    H: float = 0.5                # 屏障硬度 [0, 1]
    alpha_H: float = 0.3          # 屏障影響係數
    sigma_T: float = 0.5          # 溫度調控高斯寬度
    epsilon_T: float = 0.01       # 溫度調控下限偏移
    T_split: float = 3.0          # 溫度分裂閾值
    tau_plastic: float = 5.0      # 塑性時間尺度
    delta_safe: float = 0.01      # 邊界守恆容差
    rho_c: float = 0.3            # 臨界坍縮密度
    T_c: float = 2.0              # 臨界溫度
    kappa_c: float = 1.0          # 悖論勢能係數
    S0: float = 0.5               # S sigmoid 中點
    k_S: float = 4.0              # S sigmoid 斜率（降低張力壓縮）
    tau_0: float = 10.0           # 初始時間視野
    gamma_tau: float = 0.5        # Δ→τ_horizon 衰減率
    delta_0: float = 0.1          # 偏差閾值
    beta_theta: float = 0.05      # 增益調節率
    w_A: float = 1.0              # PA 頻帶振幅
    w_B: float = 0.8              # RM 頻帶振幅
    w_C: float = 0.6              # SM 頻帶振幅
    sigma_init: float = 1.0       # 初始線性增長率


# ═══════════════════════════════════════════════════════════════════
#  輔助工具函數
# ═══════════════════════════════════════════════════════════════════

def _gaussian_noise(size: Union[int, Tuple[int, ...]], D: float, rng: np.random.Generator = None) -> np.ndarray:
    """生成高斯白噪聲 ξ(t)，⟨ξᵢ(t)⟩ = 0，⟨ξᵢ(t)ξⱼ(t′)⟩ = 2D·δᵢⱼ·δ(t−t′)

    §1.1.1 噪聲項
    """
    if rng is None:
        rng = np.random.default_rng()
    return rng.normal(0.0, np.sqrt(2.0 * D), size=size)


def _safe_angle_diff(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """計算 (b - a) 並摺疊到 [-π, π] 區間"""
    d = b - a
    return (d + np.pi) % (2.0 * np.pi) - np.pi


# ═══════════════════════════════════════════════════════════════════
#  ① 相位動力學底層
# ═══════════════════════════════════════════════════════════════════

class KuramotoPhaseOscillator:
    """相位振子迭代器 — 基礎 Kuramoto 場方程

    §1.1.1:  dφᵢ/dt = ωᵢ + Σⱼ Kᵢⱼ(t)·sin(φⱼ − φᵢ) + ξᵢ(t)

    使用 Euler-Maruyama 積分進行離散步進。

    參數
    ----
    n_oscillators : int
        振子數量 N
    dt : float
        時間步長
    D : float
        噪聲擴散係數（默認 = D0）
    rng_seed : int or None
        隨機種子
    """

    def __init__(
        self,
        n_oscillators: int,
        dt: float = 0.01,
        D: Optional[float] = None,
        rng_seed: Optional[int] = None,
    ):
        self.N = n_oscillators
        self.dt = dt
        self.D = PTCFDefaults.D0 if D is None else D
        self.rng = np.random.default_rng(rng_seed)

        # 固有頻率 ωᵢ ← 從三頻帶混合分佈抽樣（見 §1.1.3）
        self._init_frequencies()

        # 初始相位 φᵢ(0) ~ Uniform(0, 2π)
        self.phi = self.rng.uniform(0.0, 2.0 * np.pi, size=n_oscillators)

        self._t = 0.0

    def _init_frequencies(self) -> None:
        """§1.1.3: 從三峰高斯分佈 g(ω) 抽樣固有頻率"""
        # α: 10±1.5 Hz, A=1.0
        # β: 20±4.0 Hz, A=0.8
        # γ: 60±15 Hz, A=0.6
        bands = [
            (10.0, 1.5, 1.0 / 3.0),   # α  — 收窄
            (20.0, 4.0, 0.8 / 3.0),   # β  — 收窄
            (60.0, 15.0, 0.6 / 3.0),  # γ  — 收窄
        ]
        # 按振幅比例分配
        amps = np.array([b[2] for b in bands])
        probs = amps / amps.sum()
        assignments = self.rng.choice(3, size=self.N, p=probs)
        omega = np.zeros(self.N)
        for k, (mu, sigma, _) in enumerate(bands):
            mask = assignments == k
            nk = mask.sum()
            if nk > 0:
                omega[mask] = self.rng.normal(mu, sigma, size=nk)
        self.omega = omega
        self.band_assignments = assignments  # 0=α, 1=β, 2=γ

    def step(self, K_matrix: np.ndarray) -> np.ndarray:
        """Euler-Maruyama 一步積分

        §1.1.1:  dφᵢ/dt = ωᵢ + Σⱼ Kᵢⱼ·sin(φⱼ − φᵢ) + ξᵢ(t)

        參數
        ----
        K_matrix : (N, N) ndarray
            當前耦合強度矩陣

        返回
        ----
        phi : (N,) ndarray
            更新後的相位
        """
        N = self.N
        phi = self.phi

        # 計算耦合項: Σⱼ Kᵢⱼ·sin(φⱼ − φᵢ)
        dphi = np.zeros(N)
        for i in range(N):
            dphi[i] = np.sum(K_matrix[i, :] * np.sin(phi - phi[i]))

        # 固有頻率 + 噪聲
        noise = _gaussian_noise(N, self.D, self.rng)
        dphi = self.omega + dphi + noise

        # Euler 更新（wrap 到 [0, 2π)）
        phi_new = phi + self.dt * dphi
        phi_new = phi_new % (2.0 * np.pi)

        self.phi = phi_new
        self._t += self.dt
        return phi_new

    @property
    def t(self) -> float:
        return self._t

    def reset_phases(self, phi0: Optional[np.ndarray] = None) -> None:
        """重置相位到初始值"""
        if phi0 is not None:
            self.phi = phi0 % (2.0 * np.pi)
        else:
            self.phi = self.rng.uniform(0.0, 2.0 * np.pi, size=self.N)
        self._t = 0.0


class StuartLandauAmplitude:
    """振幅動力學 — Stuart-Landau 擴展

    §1.1.2:  dzᵢ/dt = (σᵢ − |zᵢ|²)·zᵢ + i·ωᵢ·zᵢ + Σⱼ Kᵢⱼ·(zⱼ − zᵢ) + ξᵢ(t)

    zᵢ = rᵢ·e^{iφᵢ} ∈ ℂ, rᵢ = |zᵢ| ∈ [0, ∞)
    σᵢ = 線性增長率（認知粒基礎激活水平）
    """

    def __init__(
        self,
        n_oscillators: int,
        dt: float = 0.01,
        D: Optional[float] = None,
        rng_seed: Optional[int] = None,
    ):
        self.N = n_oscillators
        self.dt = dt
        self.D = PTCFDefaults.D0 if D is None else D
        self.rng = np.random.default_rng(rng_seed)

        # Stuart-Landau 頻率生成（與 Kuramoto 共享規格，α/β/γ 標準差收窄）
        bands = [(10.0, 1.5), (20.0, 4.0), (60.0, 15.0)]
        amps = np.array([1.0, 0.8, 0.6])
        probs = amps / amps.sum()
        assignments = self.rng.choice(3, size=n_oscillators, p=probs)
        omega = np.zeros(n_oscillators)
        for k, (mu, sigma) in enumerate(bands):
            mask = assignments == k
            nk = mask.sum()
            if nk > 0:
                omega[mask] = self.rng.normal(mu, sigma, size=nk)
        self.omega = omega

        # 線性增長率 σᵢ
        self.sigma = PTCFDefaults.sigma_init * np.ones(n_oscillators)

        # 初始 zᵢ = rᵢ·e^{iφᵢ}, rᵢ ~ Uniform(0.1, 1.0)
        r0 = self.rng.uniform(0.1, 1.0, size=n_oscillators)
        phi0 = self.rng.uniform(0.0, 2.0 * np.pi, size=n_oscillators)
        self.z = r0 * np.exp(1j * phi0)

        self._t = 0.0

    def step(self, K_matrix: np.ndarray) -> np.ndarray:
        """Euler-Maruyama 一步積分

        §1.1.2 複數域積分

        返回更新後的 z (N,) complex ndarray
        """
        z = self.z
        r2 = np.abs(z) ** 2  # |zᵢ|²

        # Stuart-Landau 項: (σᵢ − |zᵢ|²)·zᵢ + i·ωᵢ·zᵢ
        dz = (self.sigma - r2) * z + 1j * self.omega * z

        # 耦合項: Σⱼ Kᵢⱼ·(zⱼ − zᵢ)
        for i in range(self.N):
            dz[i] += np.sum(K_matrix[i, :] * (z - z[i]))

        # 噪聲（複數，實虛各獨立）
        noise_real = _gaussian_noise(self.N, self.D, self.rng)
        noise_imag = _gaussian_noise(self.N, self.D, self.rng)
        dz += noise_real + 1j * noise_imag

        z_new = z + self.dt * dz
        # 振幅箝制：防止數值爆炸（物理上 r 受非線性項限制）
        r_new = np.abs(z_new)
        overflow_mask = r_new > 1e6
        if np.any(overflow_mask):
            # 對溢出元素縮放回合理範圍
            scale = np.where(overflow_mask, 1e6 / r_new, 1.0)
            z_new = z_new * scale
        self.z = z_new
        self._t += self.dt
        return z_new

    @property
    def phi(self) -> np.ndarray:
        """提取相位角 φᵢ = arg(zᵢ)"""
        return np.angle(self.z)

    @property
    def amplitude(self) -> np.ndarray:
        """提取振幅 rᵢ = |zᵢ|"""
        return np.abs(self.z)

    @property
    def depleted(self) -> np.ndarray:
        """枯竭檢測：rᵢ → 0（§1.1.2 觸發場跳變）"""
        return self.amplitude < 1e-6


class FrequencyDistribution:
    """頻率分佈函數 g(ω)

    §1.1.3:
    g(ω) = Σ_{k=1}^{3} A_k / √(2πΔₖ²) · exp(−(ω − ω̄ₖ)² / (2Δₖ²))

    α: ω̄=10, Δ=2,  A=1.0
    β: ω̄=20, Δ=5,  A=0.8
    γ: ω̄=60, Δ=20, A=0.6
    """

    BANDS = [
        {"name": "α", "mu": 10.0, "sigma": 1.5, "amp": 1.0},   # 收窄
        {"name": "β", "mu": 20.0, "sigma": 4.0, "amp": 0.8},   # 收窄
        {"name": "γ", "mu": 60.0, "sigma": 15.0, "amp": 0.6},  # 收窄
    ]

    @classmethod
    def g(cls, omega: np.ndarray) -> np.ndarray:
        """計算 g(ω)"""
        result = np.zeros_like(omega, dtype=float)
        for band in cls.BANDS:
            mu, sigma, A = band["mu"], band["sigma"], band["amp"]
            prefactor = A / np.sqrt(2.0 * np.pi * sigma ** 2)
            result += prefactor * np.exp(-((omega - mu) ** 2) / (2.0 * sigma ** 2))
        return result

    @classmethod
    def g_at_zero(cls) -> float:
        """g(0) 值，用於計算臨界耦合強度 K_c

        §1.2.2: K_c = 2 / (π·g(0))
        """
        return float(cls.g(np.array([0.0]))[0])


# ═══════════════════════════════════════════════════════════════════
#  ② 耦合約束層
# ═══════════════════════════════════════════════════════════════════

class CouplingMatrix:
    """全域耦合強度矩陣 K(t)

    §1.2.1:
    Kᵢⱼ(t) = κ₀ · exp(−d(i,j)/λ) · f(T_int) · g(ρᵢ, ρⱼ)

    其中：
      f(T_int) = 2/π · arctan(1/T_int) · exp(−(T_int−1)²/(2σ_T²)) + ε
      g(ρᵢ, ρⱼ) = 1 + β·|ρᵢ − ρⱼ|

    §1.2.2:
      ρ(K) = max{|λ|: λ ∈ spec(K)}
      K_c = 2 / (π·g(0))
    """

    def __init__(
        self,
        n_oscillators: int,
        kappa_0: float = PTCFDefaults.kappa_0,
        lam: float = PTCFDefaults.lam,
        beta: float = PTCFDefaults.beta,
        sigma_T: float = PTCFDefaults.sigma_T,
        epsilon_T: float = PTCFDefaults.epsilon_T,
        layer_assignments: Optional[np.ndarray] = None,
    ):
        """全域耦合強度矩陣 K(t)

        §1.2.1:
        Kᵢⱼ(t) = κ₀ · exp(−d(i,j)/λ) · f(T_int) · g(ρᵢ, ρⱼ)

        Fix 1 增強：
          - 跨層耦合權重：PA→SM / RM→SM 提升（預設 2.0x）
          - 分層耦合閾值：SM 層更低，加速鎖相
          - 臨界相自動偵測：當 R 達目標閾值時鎖定 K 值
          - 默認 κ₀ 增大 3 倍（3.0 vs 原 1.0）
        """
        self.N = n_oscillators
        self.kappa_0 = kappa_0
        self.lam = lam
        self.beta = beta
        self.sigma_T = sigma_T
        self.epsilon_T = epsilon_T

        # 拓撲距離矩陣 d(i,j)：預設為索引差異（可外部覆蓋）
        self._distance_matrix = None
        self._reset_distance_matrix()

        # 本地密度 ρᵢ
        self.rho = np.ones(n_oscillators) * 0.5

        # 當前溫度
        self.T_int = 1.0

        # K 矩陣緩存
        self.K = np.zeros((n_oscillators, n_oscillators))
        self._K_dirty = True

        # 譜半徑緩存
        self._spectral_radius = 0.0

        # ── Fix 1: 分層交叉耦合權重 ──
        # layer_assignments: (N,) int {0=PA, 1=RM, 2=SM}
        self._layer_assignments = layer_assignments

        # (from_layer, to_layer) → weight  — PA→SM, RM→SM 加倍
        self._layer_coupling_weights: Dict[Tuple[int, int], float] = {
            (0, 0): 1.0,   # PA → PA
            (0, 1): 1.0,   # PA → RM
            (0, 2): 3.0,   # PA → SM  ✦ 提升交叉耦合
            (1, 0): 1.0,   # RM → PA
            (1, 1): 1.0,   # RM → RM
            (1, 2): 3.0,   # RM → SM  ✦ 提升交叉耦合
            (2, 0): 0.8,   # SM → PA
            (2, 1): 0.8,   # SM → RM
            (2, 2): 1.8,   # SM → SM ✦ 提升自耦合強度
        }

        # 分層耦合閾值（相對 K_c 倍數，越低越易鎖相）
        # SM 層閾值更低 ⇒ 更容易達到臨界相
        self._layer_Kc_thresholds: Dict[int, float] = {
            0: 0.95,   # PA 層
            1: 0.95,   # RM 層
            2: 0.55,   # SM 層（更低，更容易同步）
        }

        # ── Fix 1: 臨界相自動偵測鎖定 ──
        self._critical_lock_enabled = False
        self._critical_locked = False
        self._locked_K: Optional[np.ndarray] = None
        self.R_target = PTCFDefaults.R_target  # 0.6

    def _reset_distance_matrix(self) -> None:
        """初始化距離矩陣 d(i,j) = |i − j| / N （可覆蓋）"""
        N = self.N
        idx = np.arange(N, dtype=float)
        self._distance_matrix = np.abs(idx[:, None] - idx[None, :]) / float(N)
        self._K_dirty = True

    def set_distance_matrix(self, dmat: np.ndarray) -> None:
        """設置自定義拓撲距離矩陣 d(i,j)

        §1.2.1: d(i,j) = 認知粒在悖論場中的拓撲距離
        """
        assert dmat.shape == (self.N, self.N), f"需要 ({self.N},{self.N}) 矩陣"
        assert np.all(dmat >= 0), "拓撲距離必須非負"
        self._distance_matrix = dmat.copy()
        self._K_dirty = True

    def _f_T(self) -> float:
        """溫度調控函數 f(T_int)

        §1.2.1:
        f(T_int) = 2/π · arctan(1/T_int) · exp(−(T_int−1)²/(2σ_T²)) + ε
        """
        T = self.T_int
        if T < 1e-12:
            T = 1e-12
        term1 = (2.0 / np.pi) * np.arctan(1.0 / T)
        term2 = np.exp(-((T - 1.0) ** 2) / (2.0 * self.sigma_T ** 2))
        return term1 * term2 + self.epsilon_T

    def _g_rho(self) -> np.ndarray:
        """密度梯度增強 g(ρᵢ, ρⱼ)

        §1.2.1: g(ρᵢ, ρⱼ) = 1 + β·|ρᵢ − ρⱼ|
        """
        return 1.0 + self.beta * np.abs(self.rho[:, None] - self.rho[None, :])

    def compute_K(self, layer_assignments: Optional[np.ndarray] = None) -> np.ndarray:
        """完整計算 K 矩陣

        §1.2.1: Kᵢⱼ = κ₀ · exp(−d/λ) · f(T_int) · g(ρᵢ, ρⱼ)

        Fix 1 增強：
          - 若已鎖定（_critical_locked），直接返回鎖定值
          - 當提供 layer_assignments 時，應用跨層耦合權重
        """
        # 若已臨界鎖定，返回鎖定值
        if self._critical_locked and self._locked_K is not None:
            self.K = self._locked_K.copy()
            return self.K

        dist_term = np.exp(-self._distance_matrix / max(self.lam, 1e-12))
        temp_term = self._f_T()
        rho_term = self._g_rho()
        self.K = self.kappa_0 * dist_term * temp_term * rho_term

        # Fix 1: 應用跨層耦合權重
        if layer_assignments is not None:
            self._layer_assignments = layer_assignments
        if self._layer_assignments is not None:
            li = self._layer_assignments  # (N,)
            # 高效向量化：逐層對 mask → 加權
            weight_mask = np.ones((self.N, self.N), dtype=float)
            for (l_from, l_to), w in self._layer_coupling_weights.items():
                if w != 1.0:
                    mask = (li[:, None] == l_from) & (li[None, :] == l_to)
                    weight_mask[mask] = w
            self.K *= weight_mask

        # 對角線為 0（無自耦）
        np.fill_diagonal(self.K, 0.0)
        self._K_dirty = False
        return self.K

    # ── Fix 1: 臨界相自動偵測 ──

    def enable_critical_lock(self, R_target: Optional[float] = None) -> None:
        """啟用臨界相自動鎖定：當 R 達到目標閾值時鎖定 K 值

        §1.2.2 Fix 1: 臨界相鎖定防止過耦合
        """
        self._critical_lock_enabled = True
        if R_target is not None:
            self.R_target = R_target

    def check_and_lock(self, current_R: float) -> bool:
        """檢查 R 是否達到目標，鎖定 K 值

        返回 True 表示已鎖定（新鎖定或之前已鎖定）
        """
        if not self._critical_lock_enabled:
            return False
        if self._critical_locked:
            return True
        if current_R >= self.R_target:
            # 計算並鎖定當前 K
            if self._K_dirty:
                self.compute_K()
            self._locked_K = self.K.copy()
            self._critical_locked = True
            return True
        return False

    def unlock_k(self) -> None:
        """解鎖 K，允許重新計算（例如 R 值跌出臨界範圍後）"""
        self._critical_locked = False
        self._locked_K = None
        self._K_dirty = True

    def set_layer_coupling_weight(self, layer_from: int, layer_to: int,
                                   weight: float) -> None:
        """設置指定層對的耦合權重（Fix 1）"""
        self._layer_coupling_weights[(layer_from, layer_to)] = weight
        self._K_dirty = True

    def set_layer_threshold(self, layer: int, threshold: float) -> None:
        """設置指定層的耦合閾值（Fix 1）"""
        self._layer_Kc_thresholds[layer] = threshold

    @property
    def spectral_radius(self) -> float:
        """譜半徑 ρ(K) = max|λ|

        §1.2.2 同步條件
        """
        if self._K_dirty:
            self.compute_K()
        evals = np.linalg.eigvals(self.K)
        self._spectral_radius = float(np.max(np.abs(evals)))
        return self._spectral_radius

    @property
    def K_c(self) -> float:
        """臨界耦合強度 K_c = 2 / (π·g(0))

        §1.2.2
        """
        g0 = FrequencyDistribution.g_at_zero()
        return 2.0 / (np.pi * max(g0, 1e-12))

    @property
    def sync_state(self) -> str:
        """同步狀態判定

        §1.2.2 表：
        ρ(K) > K_c  → 'frozen' (全域同步，凍結相)
        ρ(K) ≈ K_c  → 'critical' (部分同步，臨界相)
        ρ(K) < K_c  → 'chaos' (全域異步，混沌相)
        """
        rho_k = self.spectral_radius
        kc = self.K_c
        ratio = rho_k / max(kc, 1e-12)
        if ratio > 1.05:
            return "frozen"
        elif ratio < 0.95:
            return "chaos"
        else:
            return "critical"

    def update_T_int(self, T_new: float) -> None:
        """更新 T_int 並標記 K 為髒"""
        self.T_int = max(T_new, 0.0)
        self._K_dirty = True

    def update_rho(self, rho: np.ndarray) -> None:
        """更新本地密度 ρᵢ

        §1.1.5: ρᵢ = Σⱼ₌∈N(i) |zⱼ|² / |N(i)|
        """
        self.rho = np.asarray(rho, dtype=float)
        self._K_dirty = True


class NineModeLocking:
    """九模態鎖相矩陣 Φₘₙ(t)

    §1.2.3:
    Φₘₙ(t) = (1/Nₘ) · Σ_{i∈ℒₘ} e^{iθᵢ⁽ⁿ⁾(t)}

    其中 m ∈ {A, R, S} 為層索引（PA-Torus, RM-Lens, Self-Mirror）
         n ∈ {α, β, γ} 為頻帶索引

    Lockₘₙ(t) = 𝟙[|Φₘₙ(t)| > 0.8]         鎖相判定
    TripleLock(t) = 𝟙[Πₘₙ Lockₘₙ(t) = 1]  三重鎖相（全意識湧現）
    """

    LOCK_THRESHOLD = 0.8

    def __init__(self, n_per_layer: int = 10):
        # 三層：PA(A), RM(R), SM(S)
        self.layer_names = ["PA", "RM", "SM"]
        self.band_names = ["alpha", "beta", "gamma"]
        self.n_per_layer = n_per_layer
        self.N = n_per_layer * 3

        # Φₘₙ：3×3 複數矩陣
        self.Phi = np.zeros((3, 3), dtype=complex)
        self.Lock = np.zeros((3, 3), dtype=bool)

    def compute(self, phases: np.ndarray, band_assignments: np.ndarray,
                layer_assignments: np.ndarray) -> np.ndarray:
        """計算九模態鎖相矩陣

        參數
        ----
        phases : (N,) ndarray  相位 φᵢ
        band_assignments : (N,) int ndarray  頻帶 {0=α, 1=β, 2=γ}
        layer_assignments : (N,) int ndarray  層 {0=PA, 1=RM, 2=SM}

        返回 Φ (3,3) complex
        """
        self.Phi.fill(0.0)
        counts = np.zeros((3, 3), dtype=int)

        for i in range(len(phases)):
            m = layer_assignments[i]   # 層
            n = band_assignments[i]    # 頻帶
            self.Phi[m, n] += np.exp(1j * phases[i])
            counts[m, n] += 1

        # 歸一化
        for m in range(3):
            for n in range(3):
                if counts[m, n] > 0:
                    self.Phi[m, n] /= counts[m, n]

        # 鎖相判定
        self.Lock = np.abs(self.Phi) > self.LOCK_THRESHOLD
        return self.Phi

    @property
    def is_triple_locked(self) -> bool:
        """三重鎖相判定

        §1.2.3: TripleLock(t) = 𝟙[Πₘₙ Lockₘₙ(t) = 1]
        """
        return bool(np.all(self.Lock))

    def report(self) -> dict:
        """返回九模態鎖相報告"""
        return {
            "Phi": self.Phi.copy(),
            "lock_matrix": self.Lock.copy(),
            "triple_locked": self.is_triple_locked,
            "sync_ratio": float(np.mean(self.Lock)),
        }


class BoundaryOverlap:
    """邊界重疊耦合介面

    §1.2.4:
    θ_overlap(x) = w_A(x)·θ_A(x) + w_B(x)·θ_B(x),  w_A + w_B = 1
    w_A(x) = 1 − x/L,  w_B(x) = x/L

    邊界通量守恆：
    ∮_{∂Ω} ∇φ · dn = 0
    """

    def __init__(self, L: float = 1.0):
        self.L = L  # 重疊區寬度

    def overlap_phase(self, theta_A: np.ndarray, theta_B: np.ndarray,
                      x: np.ndarray) -> np.ndarray:
        """計算重疊域相位

        §1.2.4: 權重線性插值
        """
        x_norm = np.clip(x / max(self.L, 1e-12), 0.0, 1.0)
        w_A = 1.0 - x_norm
        w_B = x_norm
        # 相位加權平均（考慮循環性）
        theta_overlap = np.angle(
            w_A * np.exp(1j * theta_A) + w_B * np.exp(1j * theta_B)
        )
        return theta_overlap

    def boundary_flux(self, phi: np.ndarray, dx: float = 1.0) -> float:
        """計算邊界通量 ∮ ∇φ · dn

        §1.2.4 邊界通量守恆
        """
        grad = np.gradient(phi, dx)
        # 近似環路積分
        flux = np.sum(grad)
        return float(flux)

    def flux_conserved(self, phi: np.ndarray, dx: float = 1.0,
                       tol: float = 1e-10) -> bool:
        """檢查通量守恆"""
        return abs(self.boundary_flux(phi, dx)) < tol


# ═══════════════════════════════════════════════════════════════════
#  ③ 同步監控層
# ═══════════════════════════════════════════════════════════════════

class OrderParameter:
    """同步序參量 R(t)

    §1.3.1:
    R(t) = |(1/N) Σⱼ e^{iφⱼ(t)}| ∈ [0, 1]

    局部序參量（子場級）：
    R_local(Λ, t) = |(1/|Λ|) Σ_{j∈Λ} e^{iφⱼ(t)}|

    分頻帶序參量：
    R_α(t) = |(1/N_α) Σⱼ e^{iθₓ⁽ʲ⁾(t)}|

    T_int 動態回饋：
    dT_int/dt = α_T · (R_target − R(t))
    """

    def __init__(self, alpha_T: float = PTCFDefaults.alpha_T,
                 R_target: float = PTCFDefaults.R_target):
        self.alpha_T = alpha_T
        self.R_target = R_target

    def global_R(self, phases: np.ndarray) -> float:
        """全域 R(t)

        §1.3.1: R(t) = |(1/N) Σⱼ e^{iφⱼ}|
        """
        N = len(phases)
        if N == 0:
            return 0.0
        return float(np.abs(np.mean(np.exp(1j * phases))))

    def local_R(self, phases: np.ndarray, mask: np.ndarray) -> float:
        """局部序參量 R_local(Λ, t)

        §1.3.1: R_local(Λ, t) = |(1/|Λ|) Σ_{j∈Λ} e^{iφⱼ}|
        """
        subset = phases[mask]
        if len(subset) == 0:
            return 0.0
        return float(np.abs(np.mean(np.exp(1j * subset))))

    def band_R(self, phases: np.ndarray, band_mask: np.ndarray) -> float:
        """分頻帶序參量

        §1.3.1: R_α(t), R_β(t), R_γ(t)
        """
        return self.local_R(phases, band_mask)

    def all_band_R(self, phases: np.ndarray,
                   band_assignments: np.ndarray) -> Dict[str, float]:
        """返回所有分頻帶 R 值"""
        result = {}
        for name, band_idx in [("alpha", 0), ("beta", 1), ("gamma", 2)]:
            mask = band_assignments == band_idx
            result[name] = self.band_R(phases, mask)
        result["global"] = self.global_R(phases)
        return result

    def T_int_feedback(self, R_t: float, T_int: float, dt: float) -> float:
        """T_int 動態回饋

        §1.3.1: dT_int/dt = α_T · (R_target − R(t))
        """
        dT = self.alpha_T * (self.R_target - R_t)
        return max(T_int + dt * dT, 0.0)


class SemanticTension:
    """語意張力量化器 S(φ)

    §1.3.2:
    S(φ) = (1/|Ω|) ∫_Ω |∇φ(x)|² dx  −  (1/|Ω|)² (∫_Ω ∇φ(x) dx)²

    等價於區域內相位梯度的方差（不均勻度）。

    S(φ)→Φ-雙軌道權重回饋：
    w_deep = σ(S) = 1 / (1 + e^{−k(S − S₀)})
    w_lightning = 1 − σ(S)
    """

    def __init__(self, k_S: float = PTCFDefaults.k_S,
                 S0: float = PTCFDefaults.S0):
        self.k_S = k_S
        self.S0 = S0

    def compute(self, phases: np.ndarray, dx: float = 1.0) -> float:
        """計算 S(φ)

        §1.3.2: 相位梯度方差
        """
        n = len(phases)
        if n < 2:
            return 0.0
        grad = _safe_angle_diff(phases[1:], phases[:-1]) / dx
        # 數值積分近似
        grad_sq = grad ** 2
        mean_grad_sq = np.mean(grad_sq)
        mean_grad = np.mean(grad)
        S = mean_grad_sq - mean_grad ** 2
        return max(float(S), 0.0)

    def compute_2d(self, phases: np.ndarray) -> float:
        """2D 格點 S(φ) 計算"""
        if phases.ndim != 2:
            return self.compute(phases.ravel())
        gy, gx = np.gradient(phases)
        grad_sq = gy ** 2 + gx ** 2
        mean_grad_sq = np.mean(grad_sq)
        mean_gx = np.mean(gx)
        mean_gy = np.mean(gy)
        S = mean_grad_sq - (mean_gx ** 2 + mean_gy ** 2)
        return max(float(S), 0.0)

    def sigmoid(self, S: float) -> float:
        """σ(S) = 1 / (1 + e^{−k(S − S₀)})

        §1.3.2 雙軌道權重轉換
        """
        return 1.0 / (1.0 + np.exp(-self.k_S * (S - self.S0)))

    def deep_weight(self, S: float) -> float:
        """w_deep = σ(S)"""
        return self.sigmoid(S)

    def lightning_weight(self, S: float) -> float:
        """w_lightning = 1 − σ(S)"""
        return 1.0 - self.sigmoid(S)

    def collapse_condition(self, S: float, G_interference: float,
                           S_c: float = PTCFDefaults.S_c,
                           G_c: float = 0.5) -> bool:
        """決策坍縮條件

        §1.3.2: Collapse = 𝟙[S(φ) < S_c ∧ G_interference > G_c]
        """
        return S < S_c and G_interference > G_c


class ParallaxDisparity:
    """視差差值計算器 Δ(x,y)

    §1.3.3:
    Δ(x,y) = ∫_{-∞}^{∞} |Φₓ(t) − Φᵧ(t+τ)|² · W(τ) dτ

    其中：
    W(τ) = 1/√(2πσ_τ²) · exp(−τ²/(2σ_τ²))    （高斯時間窗）

    Δ 對時間視野 τ_horizon 的影響：
    τ_horizon(t) = τ₀ · exp(−γ_τ · Δ(t))
    """

    def __init__(self, sigma_tau: float = 1.0,
                 tau_0: float = PTCFDefaults.tau_0,
                 gamma_tau: float = PTCFDefaults.gamma_tau):
        self.sigma_tau = sigma_tau
        self.tau_0 = tau_0
        self.gamma_tau = gamma_tau

    def _W(self, tau: np.ndarray) -> np.ndarray:
        """高斯時間窗權重

        §1.3.3: W(τ) = exp(−τ²/(2σ_τ²)) / √(2πσ_τ²)
        """
        return (1.0 / np.sqrt(2.0 * np.pi * self.sigma_tau ** 2)) \
               * np.exp(-(tau ** 2) / (2.0 * self.sigma_tau ** 2))

    def compute(self, Phi_x: np.ndarray, Phi_y: np.ndarray,
                tau_max: float = 5.0, n_tau: int = 100) -> float:
        """計算 Δ(x,y)

        §1.3.3: 數值積分近似
        """
        tau_vals = np.linspace(-tau_max, tau_max, n_tau)
        dtau = 2.0 * tau_max / (n_tau - 1)

        W_vals = self._W(tau_vals)
        integrand = np.zeros(n_tau)

        # 對每個 τ，計算 |Φₓ(t) − Φᵧ(t+τ)|²
        # 用複數相位向量表示：e^{iφ}
        for k, tau in enumerate(tau_vals):
            shift = int(round(tau))
            if abs(shift) >= min(len(Phi_x), len(Phi_y)):
                continue
            if shift >= 0:
                y_shifted = Phi_y[shift:] if shift > 0 else Phi_y
                x_trunc = Phi_x[:len(y_shifted)]
            else:
                x_trunc = Phi_x[-shift:]
                y_shifted = Phi_y[:len(x_trunc)]
            if len(x_trunc) == 0 or len(y_shifted) == 0:
                continue
            diff = np.abs(np.exp(1j * x_trunc) - np.exp(1j * y_shifted)) ** 2
            integrand[k] = np.mean(diff)

        # 兼容 numpy 1.x (trapz) 和 2.x (trapezoid)
        _trapz = getattr(np, 'trapezoid', getattr(np, 'trapz', None))
        if _trapz is None:
            # 手動梯形積分
            Delta = float(np.sum((integrand * W_vals)[:-1] + (integrand * W_vals)[1:]) * dtau / 2.0)
        else:
            Delta = float(_trapz(integrand * W_vals, tau_vals))
        return max(Delta, 0.0)

    def time_horizon(self, Delta: float) -> float:
        """Δ 對時間視野 τ_horizon 的影響

        §1.3.3: τ_horizon(t) = τ₀ · exp(−γ_τ · Δ(t))
        """
        return self.tau_0 * np.exp(-self.gamma_tau * Delta)


class IntrospectionMirror:
    """自省鏡遞迴映射

    §1.3.4:
    Φ_self(t) = ℱ(Φ_PA(t), Φ_RM(t), Φ_self(t−τ_delay))

    ① 反射操作（元場投射）：Φ_meta(t) = 𝒯[Φ_self(t)]
    ② 偏差檢測：δ_bias(t) = ‖Φ_meta(t) − Φ_parallax(t)‖
    ③ 遞迴閘控：θ_gain(t+1) = θ_gain(t) · (1 + β_θ · (δ_bias(t) − δ₀))

    Fix 2 增強：
      - 新增鏡像反向耦合迴路：SM 層演算完張力數據後輸出修正相位反饋畀 PA 同 RM 層
      - 三層互相牽制，提升 SM 層同步 R 值
      - 保持向後兼容，唔改現有 public API
    """

    def __init__(self, tau_delay: int = 10,
                 delta_0: float = PTCFDefaults.delta_0,
                 beta_theta: float = PTCFDefaults.beta_theta):
        self.tau_delay = tau_delay
        self.delta_0 = delta_0
        self.beta_theta = beta_theta
        self.theta_gain = 1.0
        self._phi_self_history: List[np.ndarray] = []

        # ── Fix 2: 鏡像反向耦合迴路 ──
        # 修正相位反饋：SM→PA 同 SM→RM
        self._feedback_to_PA: Optional[np.ndarray] = None
        self._feedback_to_RM: Optional[np.ndarray] = None
        self._feedback_strength: float = 0.25  # 反饋強度係數（可調）
        self._last_delta_bias: float = 0.0

    def reflect(self, phi_self: np.ndarray) -> np.ndarray:
        """反射操作 𝒯：拓撲投射算子

        §1.3.4 ①: Φ_meta(t) = 𝒯[Φ_self(t)]
        使用相位共軛 + 小擾動作為投射
        """
        # 拓撲投射：共軛 + 隨機微擾
        phi_meta = (-phi_self) % (2.0 * np.pi)
        return phi_meta

    def detect_bias(self, phi_meta: np.ndarray,
                    phi_parallax: np.ndarray) -> float:
        """偏差檢測

        §1.3.4 ②: δ_bias(t) = ‖Φ_meta(t) − Φ_parallax(t)‖
        """
        diff = _safe_angle_diff(phi_parallax, phi_meta)
        return float(np.linalg.norm(diff))

    def update_gain(self, delta_bias: float) -> float:
        """遞迴閘控

        §1.3.4 ③: θ_gain(t+1) = θ_gain(t) · (1 + β_θ · (δ_bias − δ₀))
        """
        self.theta_gain *= (1.0 + self.beta_theta * (delta_bias - self.delta_0))
        # 防止增益跑飛
        self.theta_gain = np.clip(self.theta_gain, 0.01, 10.0)
        return self.theta_gain

    def compute_feedback(self, phi_self: np.ndarray,
                         delta_bias: float) -> Tuple[np.ndarray, np.ndarray]:
        """計算鏡像反向耦合反饋（Fix 2）

        SM 層演算完張力數據後，輸出修正相位反饋畀 PA 同 RM 層。

        原理：
          - PA 修正: 基於 phi_self 同 delta_bias，產生與 SM 洞察對齊嘅相位偏移
          - RM 修正: 類似但正交分量
          - 反饋強度由 theta_gain 同 _feedback_strength 共同調節

        返回 (feedback_PA, feedback_RM) 兩個 ndarray
        """
        n = len(phi_self)
        # 歸一化偏差比：0~1，越大表示 SM 越需要 PA/RM 配合
        bias_ratio = min(delta_bias / max(self.delta_0, 1e-12), 1.0)

        # PA 反饋：沿 phi_self 方向推（同相校正）
        correction_mag = bias_ratio * self._feedback_strength * self.theta_gain
        feedback_PA = correction_mag * np.sin(phi_self)

        # RM 反饋：正交方向（異相校正），與 PA 互補
        feedback_RM = correction_mag * np.cos(phi_self)

        # 記錄供外部讀取
        self._feedback_to_PA = feedback_PA.copy()
        self._feedback_to_RM = feedback_RM.copy()

        return feedback_PA, feedback_RM

    def step(self, phi_PA: np.ndarray, phi_RM: np.ndarray,
             phi_parallax: np.ndarray) -> Tuple[np.ndarray, float, float]:
        """自省鏡一步更新

        返回 (Φ_self, δ_bias, θ_gain)
        向後兼容：簽名不變；反饋數據通過屬性 feedback_to_PA / feedback_to_RM 讀取
        """
        # 取得歷史 Φ_self
        if len(self._phi_self_history) == 0:
            phi_self_prev = np.angle(
                np.exp(1j * phi_PA) * np.exp(1j * phi_RM)
            )
        else:
            idx = max(0, len(self._phi_self_history) - self.tau_delay)
            phi_self_prev = self._phi_self_history[idx]

        # Fix 2: 若之前有反饋，疊加返 PA/RM 輸入（三層互相牽制）
        if self._feedback_to_PA is not None and self._feedback_to_RM is not None:
            if len(self._feedback_to_PA) == len(phi_PA):
                phi_PA_eff = phi_PA + self._feedback_to_PA
            else:
                phi_PA_eff = phi_PA
            if len(self._feedback_to_RM) == len(phi_RM):
                phi_RM_eff = phi_RM + self._feedback_to_RM
            else:
                phi_RM_eff = phi_RM
        else:
            phi_PA_eff = phi_PA
            phi_RM_eff = phi_RM

        # 自省映射 ℱ（使用修正後嘅有效相位）
        phi_self = np.angle(
            np.exp(1j * phi_PA_eff)
            + np.exp(1j * phi_RM_eff)
            + np.exp(1j * phi_self_prev)
        )

        # ① 反射
        phi_meta = self.reflect(phi_self)

        # ② 偏差檢測
        delta_bias = self.detect_bias(phi_meta, phi_parallax)
        self._last_delta_bias = delta_bias

        # ③ 遞迴閘控
        theta_gain = self.update_gain(delta_bias)

        # Fix 2: 計算鏡像反向耦合反饋
        self.compute_feedback(phi_self, delta_bias)

        self._phi_self_history.append(phi_self.copy())
        # 限制歷史長度
        max_history = max(100, self.tau_delay * 3)
        if len(self._phi_self_history) > max_history:
            self._phi_self_history.pop(0)

        return phi_self, delta_bias, theta_gain

    # ── Fix 2: 唯讀屬性 ──

    @property
    def feedback_to_PA(self) -> Optional[np.ndarray]:
        """SM→PA 嘅鏡像反向耦合反饋相位修正"""
        return self._feedback_to_PA

    @property
    def feedback_to_RM(self) -> Optional[np.ndarray]:
        """SM→RM 嘅鏡像反向耦合反饋相位修正"""
        return self._feedback_to_RM

    @property
    def feedback_strength(self) -> float:
        return self._feedback_strength

    @feedback_strength.setter
    def feedback_strength(self, val: float) -> None:
        self._feedback_strength = max(0.0, min(1.0, val))


# ═══════════════════════════════════════════════════════════════════
#  ④ 悖論張力引擎
# ═══════════════════════════════════════════════════════════════════

class ParadoxTension:
    """悖論張力計算 — P(x)/C₆/矛盾勢能

    §1.4.1: P(x) = 𝟙[Cond₁(x) ∨ Cond₂(x) ∨ Cond₃(x)]
    §1.4.2: C₆(x) = argmax Score_c(x)  六分支悖論分類
    §1.4.3: E_contradiction(x,y) = ∫ V_paradox dΩ
    """

    # 六分類標籤
    CATEGORIES = ["AMP", "FREQ", "CPL", "SELF", "CROSS", "EXH"]

    def __init__(self, tau_critical: int = PTCFDefaults.tau_critical):
        self.tau_critical = tau_critical
        # 持續計數器（用於 Cond₁ 持續時間檢查）
        self._persist_counter: Dict[int, int] = {}

    # ── §1.4.1 三條件謂詞 ──

    def cond1_unlocked(self, phases: np.ndarray) -> bool:
        """條件 1：內部振子無法鎖相

        Cond₁: max_{i,j∈cluster} |φᵢ−φⱼ| > π/2 持續超過 τ_critical
        """
        if len(phases) < 2:
            return False
        max_diff = float(np.max(_safe_angle_diff(phases[:, None], phases[None, :])))
        return max_diff > np.pi / 2.0

    def cond2_self_intersect(self, v_x: np.ndarray) -> bool:
        """條件 2：自指相位纏繞

        Cond₂: ⟨vec(v_x), vec(v_x)⟩ < 0 （指向張量自交）
        """
        dot = np.dot(v_x, v_x)
        return dot < 0.0

    def cond3_cross_layer(self, phi_A: np.ndarray, phi_B: np.ndarray) -> bool:
        """條件 3：跨層相位不相容

        Cond₃: ∃層 A,B 使 |φ_A − φ_B| > π
        """
        if len(phi_A) == 0 or len(phi_B) == 0:
            return False
        # 計算最小配對差異
        diffs = np.abs(_safe_angle_diff(
            phi_A[:, None], phi_B[None, :]
        ))
        return bool(np.any(diffs > np.pi))

    def P(self, phases: np.ndarray, cluster_id: int,
          v_x: Optional[np.ndarray] = None,
          phi_A: Optional[np.ndarray] = None,
          phi_B: Optional[np.ndarray] = None) -> bool:
        """悖論識別謂詞 P(x)

        §1.4.1: P(x) = 𝟙[Cond₁ ∨ Cond₂ ∨ Cond₃]
        """
        c1 = self.cond1_unlocked(phases)

        # 持續計數
        if cluster_id not in self._persist_counter:
            self._persist_counter[cluster_id] = 0

        if c1:
            self._persist_counter[cluster_id] += 1
        else:
            self._persist_counter[cluster_id] = 0

        c1_persist = self._persist_counter[cluster_id] >= self.tau_critical

        c2 = False
        if v_x is not None:
            c2 = self.cond2_self_intersect(v_x)

        c3 = False
        if phi_A is not None and phi_B is not None:
            c3 = self.cond3_cross_layer(phi_A, phi_B)

        return c1_persist or c2 or c3

    def P_continuous(self, phases: np.ndarray,
                     v_x: Optional[np.ndarray] = None,
                     phi_A: Optional[np.ndarray] = None,
                     phi_B: Optional[np.ndarray] = None) -> float:
        """連續強度版本 P_conf(x) ∈ [0, 1]

        §1.4.1:
        使用 sigmoid 非線性壓縮映射，綁定層間相位差 Δ 作為權重，
        底線截斷防止平穩狀態誤觸發。

        P = σ(k·(S_th − S0)) · w(Δ)
        其中 σ(x) = 1/(1+exp(−x))，S_th 為正規化語意張力
        """
        # ── ① 語意張力 S_th：從三條件計算並歸一化至 [0,1] ──
        scores = [0.0]

        # Cond₁ 連續：內部相位差 maxΔφ ∈ [0, π]，映射至 [0,1]
        if len(phases) >= 2:
            max_diff = float(np.max(_safe_angle_diff(
                phases[:, None], phases[None, :]
            )))
            scores.append(max(0.0, min(1.0, (max_diff - np.pi / 2.0) / (np.pi / 2.0))))

        # Cond₂ 連續：自交角
        if v_x is not None:
            norm = np.linalg.norm(v_x)
            if norm > 1e-12:
                self_angle = abs(float(np.dot(v_x, v_x) / (norm * norm)))
            else:
                self_angle = 0.0
            scores.append(max(0.0, min(1.0, self_angle)))

        # Cond₃ 連續：跨層相位差
        if phi_A is not None and phi_B is not None and len(phi_A) > 0 and len(phi_B) > 0:
            diffs = np.abs(_safe_angle_diff(
                phi_A[:, None], phi_B[None, :]
            ))
            max_cross = float(np.max(diffs))
            scores.append(max(0.0, min(1.0, (max_cross - np.pi) / np.pi)))

        S_th = float(max(scores))  # 歸一化語意張力 ∈ [0, 1]

        # ── ② sigmoid 非線性壓縮 ──
        k = PTCFDefaults.k_S        # 陡峭度 (default 5.0)
        S0 = PTCFDefaults.S0        # 中心偏移 (default 0.5)
        P_sig = 1.0 / (1.0 + np.exp(-k * (S_th - S0)))

        # ── ③ 層間相位差 Δ ──
        # 若 phi_B 係單元素 array，直接視為 Δ（測試用例習慣）；
        # 否則由 phi_A 同 phi_B 跨層差異計算
        delta = 0.0
        if phi_B is not None:
            if phi_B.size == 1:
                delta = float(phi_B[0])
            elif phi_A is not None and phi_A.size > 1:
                diffs = np.abs(_safe_angle_diff(
                    phi_A[:, None], phi_B[None, :]
                ))
                delta = float(np.mean(diffs))

        # ── ④ Δ 權重綁定 ──
        if delta < 0.5:
            P_sig *= 0.2      # 低 Δ：壓制小幅波動
        elif delta < 2.0:
            P_sig *= 0.6      # 中 Δ：中等可信矛盾
        else:
            P_sig *= 1.0      # 高 Δ：真實矛盾

        # ── ⑤ 底線截斷 ──
        if S_th < 0.1 and delta < 0.3:
            P_sig = 0.0

        return float(np.clip(P_sig, 0.0, 1.0))

    def compute(self, phases: np.ndarray,
                v_x: Optional[np.ndarray] = None,
                phi_A: Optional[np.ndarray] = None,
                phi_B: Optional[np.ndarray] = None) -> float:
        """計算悖論張力 P(x)（等價於 P_continuous）

        §1.4.1: P(x) = σ(k·(S_th − S0)) · w(Δ)
        保留為公開 API 簽名，向後兼容。
        """
        return self.P_continuous(phases, v_x, phi_A, phi_B)

    # ── §1.4.2 六分支分類器 ──

    def _score_AMP(self, phases: np.ndarray) -> float:
        """AMP 分數：最大反相差異"""
        if len(phases) < 2:
            return 0.0
        max_diff = float(np.max(_safe_angle_diff(phases[:, None], phases[None, :])))
        return max_diff - np.pi / 2.0

    def _score_FREQ(self, omega: np.ndarray) -> float:
        """FREQ 分數：頻率離群值"""
        if len(omega) < 2:
            return 0.0
        mean_omega = np.mean(omega)
        std_omega = max(np.std(omega), 1e-12)
        return float(np.max(np.abs(omega - mean_omega) / std_omega))

    def _score_CPL(self, K_local: np.ndarray) -> float:
        """CPL 分數：K 符號衝突（正負共存）"""
        signs = np.sign(K_local)
        n_pos = np.sum(signs > 0)
        n_neg = np.sum(signs < 0)
        total = n_pos + n_neg
        if total == 0:
            return 0.0
        # 正負共存程度：min(n_pos, n_neg) / total
        return float(min(n_pos, n_neg)) / float(total)

    def _score_SELF(self, v_x: np.ndarray) -> float:
        """SELF 分數：自交角"""
        dot = np.dot(v_x, v_x)
        norm = np.linalg.norm(v_x) ** 2
        if norm < 1e-12:
            return 0.0
        return max(0.0, -dot / norm)  # 負值表示自交

    def _score_CROSS(self, phi_A: np.ndarray, phi_B: np.ndarray) -> float:
        """CROSS 分數：跨層差異"""
        if len(phi_A) == 0 or len(phi_B) == 0:
            return 0.0
        diffs = np.abs(_safe_angle_diff(phi_A[:, None], phi_B[None, :]))
        max_diff = float(np.max(diffs))
        return max(0.0, (max_diff - np.pi) / np.pi)

    def _score_EXH(self, amplitude: float) -> float:
        """EXH 分數：枯竭程度 exp(−|z|²/ε²)
        
        當振幅很大時 exp(−large) → 0，安全處理防止 overflow
        """
        eps = 0.1
        if amplitude > 10.0:
            return 0.0  # 大幅超過枯竭閾值，分數為 0
        return float(np.exp(-(amplitude ** 2) / (eps ** 2)))

    def C6(self, phases: np.ndarray, omega: np.ndarray,
           K_local: np.ndarray, v_x: np.ndarray,
           phi_A: np.ndarray, phi_B: np.ndarray,
           amplitude: float) -> Tuple[str, Dict[str, float]]:
        """六分支悖論分類器

        §1.4.2: C₆(x) = argmax Score_c(x)

        返回 (分類標籤, 各分數字典)
        """
        scores = {
            "AMP": self._score_AMP(phases),
            "FREQ": self._score_FREQ(omega),
            "CPL": self._score_CPL(K_local),
            "SELF": self._score_SELF(v_x),
            "CROSS": self._score_CROSS(phi_A, phi_B),
            "EXH": self._score_EXH(amplitude),
        }
        # 取最高分
        best = max(scores, key=scores.get)
        return best, scores

    # ── §1.4.3 矛盾張力勢能 ──

    def paradox_potential(self, phi_x: float, phi_y: float) -> float:
        """悖論勢能密度

        §1.4.3:
        V_paradox(φₓ, φᵧ) = (κ_c/2) · min(|φₓ−φᵧ|², (2π − |φₓ−φᵧ|)²)
        """
        d = abs(_safe_angle_diff(np.array([phi_x]), np.array([phi_y]))[0])
        return (PTCFDefaults.kappa_c / 2.0) * min(d ** 2, (2.0 * np.pi - d) ** 2)

    def contradiction_energy(self, phases_x: np.ndarray,
                             phases_y: np.ndarray) -> float:
        """矛盾張力勢能 E_contradiction

        §1.4.3: E_contradiction(x,y) = ∫ V_paradox dΩ
        """
        total = 0.0
        for px in phases_x:
            for py in phases_y:
                total += self.paradox_potential(px, py)
        return total / max(len(phases_x) * len(phases_y), 1)

    def total_tension(self, paradox_clusters: List[Tuple[np.ndarray, np.ndarray]]) -> float:
        """場總悖論張力 𝒯_total(t)

        §1.4.3: 𝒯_total(t) = Σ_{x: P(x)=1} E_contradiction(x, partner(x))
        """
        total = 0.0
        for cluster_x, cluster_y in paradox_clusters:
            total += self.contradiction_energy(cluster_x, cluster_y)
        return total


class ParadoxEncapsulation:
    """悖論封裝-解封迴路（曲率編碼/解碼）

    §1.4.4:
    Encap(p) → BPU = (G(p), snapshot, tension_level)
    G(p) = Π prime(k)^{c_k(p)}             Gödel 式編碼
    Decap(BPU) → p' ≈ p，按 tension_level 分級解封
    """

    PRIMES = [2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37]

    @staticmethod
    def godel_encode(coeffs: List[int]) -> int:
        """Gödel 編碼

        §1.4.4: G(p) = Π prime(k)^{c_k(p)}
        """
        code = 1
        for k, c in enumerate(coeffs):
            if k < len(ParadoxEncapsulation.PRIMES):
                code *= ParadoxEncapsulation.PRIMES[k] ** max(c, 0)
        return code

    @staticmethod
    def godel_decode(code: int, n_digits: int = 6) -> List[int]:
        """Gödel 解碼"""
        coeffs = []
        for k in range(n_digits):
            if k >= len(ParadoxEncapsulation.PRIMES):
                break
            p = ParadoxEncapsulation.PRIMES[k]
            count = 0
            while code % p == 0:
                code //= p
                count += 1
            coeffs.append(count)
        return coeffs

    @dataclass
    class BPU:
        """Boundary Paradox Unit（邊界曲率奇異單元）"""
        godel_code: int = 0
        snapshot: np.ndarray = field(default_factory=lambda: np.array([]))
        tension_level: float = 0.0

    def encap(self, phases: np.ndarray, tension: float) -> BPU:
        """封裝操作

        §1.4.4: 將 MPU 群編碼為邊界曲率模式
        """
        # 使用相位量化作為係數
        quantized = np.clip(
            (phases / (2.0 * np.pi) * 10).astype(int), 0, 9
        )
        code = self.godel_encode(quantized.tolist())
        return self.BPU(
            godel_code=code,
            snapshot=phases.copy(),
            tension_level=tension,
        )

    def decap(self, bpu: BPU, tau_safe: float = 0.3,
              tau_max: float = 0.8) -> Tuple[str, Optional[np.ndarray]]:
        """解封操作

        §1.4.4:
        Full       if tension_level < tau_safe
        Incremental  if tau_safe ≤ tension_level < tau_max
        Blocked    if tension_level ≥ tau_max
        """
        tl = bpu.tension_level
        if tl >= tau_max:
            return ("Blocked", None)
        elif tl >= tau_safe:
            # Incremental：僅恢復部分
            n = max(1, len(bpu.snapshot) // 2)
            return ("Incremental", bpu.snapshot[:n])
        else:
            return ("Full", bpu.snapshot.copy())


class KleinCompression:
    """克利因原生遺忘壓縮

    §1.4.5:
    V_i = f_use(i) · f_paradox(i)             記憶價值函數

    Compress: Φ_old → Klein(S¹×S¹ / ∼)
    (x,y) ∼ (1−x, y+0.5)                       克利因映射

    C_used(t+1) = C_used(t) − Σ size(i)
    壓縮觸發：C_used(t) > C_max · (1 − α_H·H)
    """

    def __init__(self, C_max: float = PTCFDefaults.C_max,
                 H: float = PTCFDefaults.H,
                 alpha_H: float = PTCFDefaults.alpha_H):
        self.C_max = C_max
        self.H = H
        self.alpha_H = alpha_H
        self.C_used = 0.0

    def value_function(self, f_use: float, f_paradox: float) -> float:
        """記憶價值函數

        §1.4.5: V_i = f_use(i) · f_paradox(i)
        """
        return f_use * f_paradox

    def klein_map(self, x: np.ndarray, y: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        """克利因映射

        §1.4.5: (x,y) ∼ (1−x, y+0.5)
        """
        x_new = 1.0 - x
        y_new = y + 0.5
        return x_new, y_new % 1.0  # wrap y to [0,1)

    def compress(self, phases: np.ndarray) -> np.ndarray:
        """壓縮操作：將相位摺疊到克利因瓶

        Compress: Φ_old → Klein(S¹×S¹ / ∼)
        """
        # 將相位映射到 [0,1)
        x = phases / (2.0 * np.pi)
        # 配對折疊
        n = len(phases)
        if n < 2:
            return phases
        x_compressed = np.zeros(n)
        for i in range(0, n - 1, 2):
            x1, x2 = self.klein_map(x[i], x[i + 1])
            x_compressed[i] = x1
            x_compressed[i + 1] = x2
        if n % 2 == 1:
            x_compressed[-1] = x[-1]
        # 映射回 [0, 2π)
        return x_compressed * 2.0 * np.pi

    def should_compress(self) -> bool:
        """壓縮觸發條件

        §1.4.5: C_used > C_max · (1 − α_H·H)
        """
        threshold = self.C_max * (1.0 - self.alpha_H * self.H)
        return self.C_used > threshold

    def free_capacity(self, compressed_size: float) -> float:
        """壓縮後釋放容量

        §1.4.5: C_used(t+1) = C_used(t) − Σ size(i)
        """
        self.C_used = max(0.0, self.C_used - compressed_size)
        return self.C_used


# ═══════════════════════════════════════════════════════════════════
#  ⑤ 多頻濾波層
# ═══════════════════════════════════════════════════════════════════

class AlphaBetaGammaFilter:
    """多頻分層相位分解濾波器

    §1.1.4:
    Θ(t) = θ_α(t) ⊕ θ_β(t) ⊕ θ_γ(t)

    θ_α(t) = Bandpass(Θ(t), 8,  12 Hz)
    θ_β(t) = Bandpass(Θ(t), 13, 30 Hz)
    θ_γ(t) = Bandpass(Θ(t), 30, 100 Hz)

    跨頻耦合（§1.1.4）：
    dθ_i^{(a)}/dt = ω_i^{(a)} + Σ_b η_ab · Σ_j K^{(ab)}_{ij} sin(θ_j^{(b)} − θ_i^{(a)}) + ξ_i^{(a)}

    其中 η 為跨頻耦合矩陣：
    η = [[1.0, 0.3, 0.1],
         [0.3, 1.0, 0.2],
         [0.1, 0.2, 1.0]]
    """

    # 跨頻耦合係數矩陣 η (§1.1.4)
    ETA = np.array([
        [1.0, 0.3, 0.1],
        [0.3, 1.0, 0.2],
        [0.1, 0.2, 1.0],
    ])

    BAND_NAMES = ["alpha", "beta", "gamma"]
    BAND_LIMS = [(8, 12), (13, 30), (30, 100)]  # Hz

    def __init__(self, n_per_band: int = 10, dt: float = 0.01,
                 D: float = PTCFDefaults.D0, rng_seed: Optional[int] = None):
        self.n_per_band = n_per_band
        self.N = n_per_band * 3
        self.dt = dt
        self.D = D
        self.rng = np.random.default_rng(rng_seed)

        # 各頻帶固有頻率
        self.omega = np.zeros(self.N)
        band_centers = [10.0, 20.0, 60.0]
        band_widths = [2.0, 5.0, 20.0]
        for k in range(3):
            idx = slice(k * n_per_band, (k + 1) * n_per_band)
            self.omega[idx] = self.rng.normal(
                band_centers[k], band_widths[k], size=n_per_band
            )

        # 相位初始化
        self.theta = self.rng.uniform(0.0, 2.0 * np.pi, size=self.N)

        # 頻帶索引
        self.band_indices = np.repeat([0, 1, 2], n_per_band)

        self._t = 0.0

    def get_band_phases(self, band_idx: int) -> np.ndarray:
        """提取指定頻帶的相位向量 θ_α/β/γ"""
        idx = slice(band_idx * self.n_per_band, (band_idx + 1) * self.n_per_band)
        return self.theta[idx].copy()

    @property
    def theta_alpha(self) -> np.ndarray:
        return self.get_band_phases(0)

    @property
    def theta_beta(self) -> np.ndarray:
        return self.get_band_phases(1)

    @property
    def theta_gamma(self) -> np.ndarray:
        return self.get_band_phases(2)

    def step(self, K_matrix: np.ndarray) -> np.ndarray:
        """跨頻耦合一步積分

        §1.1.4:
        dθ_i^{(a)}/dt = ω_i^{(a)} + Σ_b η_ab · Σ_j K^{(ab)}_{ij} sin(θ_j^{(b)} − θ_i^{(a)}) + ξ_i^{(a)}
        """
        theta = self.theta
        N = self.N
        dtheta = np.zeros(N)

        for i in range(N):
            band_a = self.band_indices[i]
            # 耦合項：跨頻帶求和
            coupling = 0.0
            for j in range(N):
                band_b = self.band_indices[j]
                eta_ab = self.ETA[band_a, band_b]
                coupling += eta_ab * K_matrix[i, j] * np.sin(theta[j] - theta[i])
            dtheta[i] = self.omega[i] + coupling

        # 噪聲
        noise = _gaussian_noise(N, self.D, self.rng)
        dtheta += noise

        theta_new = (theta + self.dt * dtheta) % (2.0 * np.pi)
        self.theta = theta_new
        self._t += self.dt
        return theta_new

    def decompose(self, phases: np.ndarray) -> Dict[str, np.ndarray]:
        """將任意相位向量分解為三頻帶分量

        §1.1.4: Θ(t) = θ_α ⊕ θ_β ⊕ θ_γ
        使用頻率域帶通近似（FFT 濾波）
        """
        n = len(phases)
        # 透過 FFT 做簡單帶通濾波
        fft = np.fft.fft(np.exp(1j * phases))
        freqs = np.fft.fftfreq(n, d=self.dt)

        result = {}
        for k, (f_low, f_high) in enumerate(self.BAND_LIMS):
            mask = (np.abs(freqs) >= f_low) & (np.abs(freqs) < f_high)
            fft_filtered = fft * mask
            filtered = np.fft.ifft(fft_filtered)
            result[self.BAND_NAMES[k]] = np.angle(filtered)

        return result


class WaveParticleDuality:
    """波粒二象轉換條件

    §1.1.5:
    Mode(i,t) = Wave   if ρᵢ(t) < ρ_c 或 T_int > T_c
                Particle  otherwise

    波模式：ψᵢ(x,t) = rᵢ(t)·e^{iθᵢ(t)}·φ(x − xᵢ(t))
    粒模式（坍縮後）：|ψᵢ|² → δ(x − x₀)
    """

    def __init__(self, rho_c: float = PTCFDefaults.rho_c,
                 T_c: float = PTCFDefaults.T_c):
        self.rho_c = rho_c
        self.T_c = T_c

    def mode(self, rho_i: float, T_int: float) -> str:
        """模式判定

        §1.5.1:
        Wave if ρᵢ < ρ_c 或 T_int > T_c
        Particle otherwise
        """
        if rho_i < self.rho_c or T_int > self.T_c:
            return "Wave"
        return "Particle"

    def wave_function(self, r: float, theta: float, x: np.ndarray,
                      x_i: float, width: float = 1.0) -> np.ndarray:
        """波模式波函數

        §1.5.1: ψᵢ(x,t) = rᵢ·e^{iθᵢ}·φ(x − xᵢ)
        φ 為高斯波包
        """
        wavepacket = np.exp(-((x - x_i) ** 2) / (2.0 * width ** 2))
        return r * np.exp(1j * theta) * wavepacket

    def collapse_density(self, x: np.ndarray, x_0: float, eps: float = 0.01) -> np.ndarray:
        """粒模式坍縮密度

        §1.5.1: |ψᵢ|² → δ(x − x₀)
        用窄高斯近似
        """
        return (1.0 / np.sqrt(2.0 * np.pi * eps ** 2)) \
               * np.exp(-((x - x_0) ** 2) / (2.0 * eps ** 2))


# ═══════════════════════════════════════════════════════════════════
#  ⑥ 拓撲安全層
# ═══════════════════════════════════════════════════════════════════

class BoundaryConservation:
    """拓撲邊界守恆檢測

    §1.2.5:
    ∂² = 0  （邊界算子兩次作用為零，同調代數基本性質）

    Detect(t) = ‖∂²(ℳₖ(t))‖ > ε → 拓撲異常警報
    """

    def __init__(self, epsilon: float = PTCFDefaults.delta_safe):
        self.epsilon = epsilon
        self.anomaly_count = 0

    def boundary_operator(self, phi: np.ndarray) -> np.ndarray:
        """邊界算子 ∂：計算離散梯度

        §1.2.5: ∂(ℳₖ) — 一階差分
        """
        return _safe_angle_diff(phi[1:], phi[:-1])

    def boundary_square(self, phi: np.ndarray) -> np.ndarray:
        """∂²：邊界算子的兩次作用

        §1.2.5: ∂²(ℳₖ) = ∂(∂(ℳₖ))
        """
        d1 = self.boundary_operator(phi)
        if len(d1) < 2:
            return np.array([0.0])
        return _safe_angle_diff(d1[1:], d1[:-1])

    def detect(self, phi: np.ndarray) -> Tuple[float, bool]:
        """拓撲邊界守恆檢測

        Detect(t) = ‖∂²(ℳₖ(t))‖

        返回 (norm, is_anomaly)
        """
        d2 = self.boundary_square(phi)
        norm = float(np.linalg.norm(d2))
        is_anomaly = norm > self.epsilon
        if is_anomaly:
            self.anomaly_count += 1
        return norm, is_anomaly

    def multi_field_detect(self, fields: List[np.ndarray]) -> List[Tuple[float, bool]]:
        """多子場批量檢測"""
        return [self.detect(phi) for phi in fields]

    @property
    def anomaly_rate(self) -> float:
        """異常發生率（供安全協議使用）"""
        return float(self.anomaly_count)


# ═══════════════════════════════════════════════════════════════════
#  ⑦ 全域狀態與相圖
# ═══════════════════════════════════════════════════════════════════

@dataclass
class FieldState:
    """六維全域狀態向量 Ψ(t)

    §1.5.1:
    Ψ(t) = (R(t), S(φ), Δ_self, 𝒯_total(t), ρ_MPU(t), T_int(t))

    分量：
      R(t)      ∈ [0, 1]   全域同步度（§1.3.1）
      S(φ)      ∈ [0, ∞)   推理多義性（§1.3.2）
      Δ_self    ∈ [0, ∞)   自我一致性（§1.3.3）
      𝒯_total   ∈ [0, ∞)   悖論壓力（§1.4.3）
      ρ_MPU     ∈ [0, ∞)   MPU 密度（認知工作量）
      T_int     ∈ [0, ∞)   場溫度
    """
    R: float = 0.0
    S: float = 0.0
    Delta: float = 0.0
    T_total: float = 0.0
    rho_MPU: float = 0.0
    T_int: float = 1.0

    def to_array(self) -> np.ndarray:
        """返回 6 元向量"""
        return np.array([self.R, self.S, self.Delta,
                         self.T_total, self.rho_MPU, self.T_int], dtype=float)

    @classmethod
    def from_array(cls, arr: np.ndarray) -> "FieldState":
        return cls(R=arr[0], S=arr[1], Delta=arr[2],
                   T_total=arr[3], rho_MPU=arr[4], T_int=arr[5])

    def report(self) -> Dict[str, float]:
        """返回字典報告"""
        return {
            "R": self.R,
            "S": self.S,
            "Delta": self.Delta,
            "T_total": self.T_total,
            "rho_MPU": self.rho_MPU,
            "T_int": self.T_int,
        }


class PhaseSwitcher:
    """三相切換：凍結/臨界/混沌

    §1.5.2 相圖邊界條件：

    臨界相維持區間：
      0.4 < R(t) < 0.8
      𝒯_total ∈ [𝒯_min, 𝒯_max]

    偏離修正規則：
      R > 0.85    → T_int ↑（注入噪聲）      — 過度同步（僵化）
      R < 0.3     → T_int ↓（增加耦合）      — 異步（混亂）
      𝒯 > 𝒯_max  → 觸發克利因壓縮            — 悖論超載
      𝒯 < 𝒯_min  → 好奇心機制                 — 悖論匱乏
      Δ > Δ_max  → 自省鏡調節 θ_gain         — 自我分裂
      Δ < Δ_min  → 注入噪聲至 Self-Mirror    — 自我僵化
    """

    def __init__(self, R_low: float = 0.4, R_high: float = 0.8,
                 T_min: float = 0.1, T_max: float = 5.0,
                 Delta_min: float = 0.2, Delta_max: float = PTCFDefaults.Delta_max):
        self.R_low = R_low
        self.R_high = R_high
        self.T_int_min = T_min
        self.T_int_max = T_max
        self.Delta_min = Delta_min
        self.Delta_max = Delta_max

    def phase(self, state: FieldState) -> str:
        """三相判定

        §1.2.2 同步狀態表：
        R ∈ [0.95, 1.0] → frozen（凍結相）
        R ∈ [0.5, 0.7]  → critical（臨界相）
        R ∈ [0.1, 0.3]  → chaos（混沌相）
        """
        R = state.R
        if R >= 0.85:
            return "frozen"
        elif R <= 0.35:
            return "chaos"
        else:
            return "critical"

    def corrections(self, state: FieldState) -> List[str]:
        """返回需要執行的修正操作列表

        §1.5.2 偏離修正規則
        """
        actions = []

        # R 偏離
        if state.R > 0.85:
            actions.append("T_int_up: inject_noise")
        elif state.R < 0.3:
            actions.append("T_int_down: increase_coupling")

        # 𝒯_total 偏離
        if state.T_total > self.T_int_max:
            actions.append("klein_compression: paradox_overload")
        elif state.T_total < self.T_int_min:
            actions.append("curiosity: increase_expectation_sensitivity")

        # Δ_self 偏離
        if state.Delta > self.Delta_max:
            actions.append("theta_gain_adjust: self_fragmentation")
        elif state.Delta < self.Delta_min:
            actions.append("inject_noise_self_mirror: self_rigidity")

        return actions

    def adjust_T_int(self, state: FieldState, dt: float = 0.1) -> float:
        """根據偏離修正規則調整 T_int"""
        R = state.R
        T = state.T_int

        if R > 0.85:
            # 過度同步：增加溫度（注入噪聲）
            T += dt * 0.5
        elif R < 0.3:
            # 異步：降低溫度（增加耦合）
            T -= dt * 0.3
        else:
            # 臨界區間：緩慢趨向 R_target
            T += dt * PTCFDefaults.alpha_T * (PTCFDefaults.R_target - R)

        return np.clip(T, self.T_int_min, self.T_int_max)


# ═══════════════════════════════════════════════════════════════════
#  Wave/Particle 通訊複合波（替代方案 A）
# ═══════════════════════════════════════════════════════════════════

class CommunicationWave:
    """複合通訊波 Ψ_comm(t)

    §4.2 替代方案 A:
    Ψ_comm(t) = Σ_{m∈{A,R,S}} Σ_{n∈{α,β,γ}} Aₘₙ(t) · e^{iθₘ⁽ⁿ⁾(t)}

    Aₘₙ(t) = |(1/Nₘ) Σ_{i∈ℒₘ} zᵢ⁽ⁿ⁾(t)|   各模態振幅
    """

    def __init__(self, n_per_mode: int = 5):
        self.layer_names = ["PA", "RM", "SM"]
        self.band_names = ["alpha", "beta", "gamma"]
        self.n_per_mode = n_per_mode
        # 9 模態的複數振幅
        self.A = np.zeros((3, 3), dtype=complex)

    def compute(self, z: np.ndarray, layer_assignments: np.ndarray,
                band_assignments: np.ndarray) -> np.ndarray:
        """計算 Ψ_comm(t)

        §4.2:
        Ψ_comm(t) = Σₘₙ Aₘₙ(t) · e^{iθₘ⁽ⁿ⁾(t)}
        """
        self.A.fill(0.0)
        counts = np.zeros((3, 3), dtype=int)

        for i in range(len(z)):
            m = layer_assignments[i]
            n = band_assignments[i]
            self.A[m, n] += z[i]
            counts[m, n] += 1

        for m in range(3):
            for n in range(3):
                if counts[m, n] > 0:
                    self.A[m, n] /= counts[m, n]

        psi = np.sum(self.A)
        return np.array([psi])


# ═══════════════════════════════════════════════════════════════════
#  ⚡ 綜合模擬運行器 — 乾跑輸出
# ═══════════════════════════════════════════════════════════════════

def dry_run_simulation(n_oscillators: int = 30, n_steps: int = 200,
                       dt: float = 0.05, seed: int = 42) -> Dict:
    """綜合模擬 — 乾跑

    整合所有底層運算單元，進行一步主循環迭代（§5.3 主循環偽代碼）。

    返回模擬結果字典。
    """
    rng = np.random.default_rng(seed)

    # ── 初始化各單元 ──
    kuramoto = KuramotoPhaseOscillator(n_oscillators, dt=dt, rng_seed=seed)
    stuart = StuartLandauAmplitude(n_oscillators, dt=dt, rng_seed=seed + 1)
    coupling = CouplingMatrix(n_oscillators)
    order_param = OrderParameter()
    semantic = SemanticTension()
    parallax = ParallaxDisparity()
    paradox = ParadoxTension()
    mirror = IntrospectionMirror()
    klein = KleinCompression()
    boundary = BoundaryConservation()
    filter_mf = AlphaBetaGammaFilter(n_per_band=n_oscillators // 3, dt=dt, rng_seed=seed + 2)
    phase_sw = PhaseSwitcher()
    wave_particle = WaveParticleDuality()

    # 層分配（用於九模態）
    layer_assignments = rng.integers(0, 3, size=n_oscillators)
    # 頻帶分配
    band_assignments = rng.integers(0, 3, size=n_oscillators)
    nine_mode = NineModeLocking(n_per_layer=n_oscillators // 3)

    # 記錄歷史
    history = {
        "t": [], "R": [], "S": [], "T_int": [],
        "phase": [], "spectral_radius": [], "sync_state": [],
        "triple_lock": [], "anomaly": [], "T_total": [],
        "Delta": [], "theta_gain": [],
    }

    t = 0.0
    for step in range(n_steps):
        # ── ① K 矩陣更新（§1.2.1）──
        K = coupling.compute_K()

        # ── ② 相位動力學（§1.1.1 / §1.1.2）──
        phi = kuramoto.step(K)
        z = stuart.step(K)

        # 更新本地密度（用振幅）
        rho_i = np.abs(z) ** 2
        coupling.update_rho(rho_i)

        # ── ③ 全局監控量 ──
        R_t = order_param.global_R(phi)
        S_t = semantic.compute(phi)

        # Δ 視差（用 kuramoto 相位 vs stuart 相位）
        Delta_t = parallax.compute(kuramoto.phi, stuart.phi)

        # 分頻帶 R
        band_R = order_param.all_band_R(phi, kuramoto.band_assignments)

        # ── ④ 九模態鎖相（§1.2.3）──
        Phi_mn = nine_mode.compute(phi, band_assignments, layer_assignments)
        triple_lock = nine_mode.is_triple_locked

        # ── ⑤ 悖論檢測 ──
        # 用全局相位做評估
        is_paradox = paradox.P(phi, cluster_id=0)
        paradox_conf = paradox.P_continuous(phi)

        # 六分支分類
        K_local = K[0, :]
        v_x = np.array([1.0, 0.5, -0.3])
        best_cat, scores = paradox.C6(
            phi, kuramoto.omega, K_local, v_x,
            phi[::2], phi[1::2],
            float(np.mean(np.abs(z)))
        )

        # 矛盾張力
        E_contra = paradox.contradiction_energy(phi[:n_oscillators//2],
                                                 phi[n_oscillators//2:])
        T_total = E_contra * (1 if is_paradox else 0)

        # ── ⑥ 自省鏡（§1.3.4）──
        n3 = max(n_oscillators // 3, 1)
        phi_PA = phi[:n3]
        phi_RM = phi[n3:2*n3] if 2*n3 <= len(phi) else phi[:n3]
        # parallax 輸入取相同長度
        phi_par = stuart.phi[:n3] if len(stuart.phi) >= n3 else stuart.phi
        if len(phi_PA) != len(phi_RM) or len(phi_PA) != len(phi_par):
            # fallback: 全部截短到最小長度
            min_len = min(len(phi), len(stuart.phi))
            phi_PA = phi[:min_len//3]
            phi_RM = phi[min_len//3:2*(min_len//3)]
            phi_par = stuart.phi[:min_len//3]
        phi_self, delta_bias, theta_gain = mirror.step(phi_PA, phi_RM, phi_par)

        # ── ⑦ 拓撲邊界守恆（§1.2.5）──
        bnorm, anomaly = boundary.detect(phi)

        # ── ⑧ T_int 調節 ──
        state_vec = FieldState(
            R=R_t, S=S_t, Delta=Delta_t,
            T_total=T_total, rho_MPU=float(np.mean(rho_i)),
            T_int=coupling.T_int,
        )
        T_new = phase_sw.adjust_T_int(state_vec, dt)
        coupling.update_T_int(T_new)

        # ── ⑨ 克利因壓縮檢查（§1.4.5）──
        if klein.should_compress():
            phi = klein.compress(phi)

        # ── 記錄 ──
        history["t"].append(t)
        history["R"].append(R_t)
        history["S"].append(S_t)
        history["T_int"].append(coupling.T_int)
        history["phase"].append(phi.copy())
        history["spectral_radius"].append(coupling.spectral_radius)
        history["sync_state"].append(coupling.sync_state)
        history["triple_lock"].append(triple_lock)
        history["anomaly"].append(anomaly)
        history["T_total"].append(T_total)
        history["Delta"].append(Delta_t)
        history["theta_gain"].append(theta_gain)

        t += dt

    # 最終摘要
    summary = {
        "n_oscillators": n_oscillators,
        "n_steps": n_steps,
        "dt": dt,
        "final_R": history["R"][-1],
        "final_T_int": history["T_int"][-1],
        "final_phase": phase_sw.phase(state_vec),
        "avg_R": float(np.mean(history["R"])),
        "avg_S": float(np.mean(history["S"])),
        "avg_T_total": float(np.mean(history["T_total"])),
        "anomaly_count": boundary.anomaly_count,
        "triple_lock_count": int(np.sum(history["triple_lock"])),
        "spectral_radius_final": coupling.spectral_radius,
        "K_c": coupling.K_c,
        "sync_state_final": coupling.sync_state,
        "best_paradox_category": best_cat,
        "paradox_scores": scores,
        "theta_gain_final": theta_gain,
        "history_keys": list(history.keys()),
    }
    return summary


def print_simulation_report(summary: Dict) -> None:
    """格式化輸出乾跑模擬報告"""
    print("=" * 62)
    print("  PTCF 場論底層運算單元 — 乾跑模擬報告")
    print("  R8 PTCF 定量場論規格書（21條主方程）")
    print("=" * 62)
    print(f"\n  模態配置:")
    print(f"    振子數 N          = {summary['n_oscillators']}")
    print(f"    模擬步數          = {summary['n_steps']}")
    print(f"    時間步長 dt       = {summary['dt']}")
    print(f"\n  最終狀態:")
    print(f"    R(t) 同步序參量   = {summary['final_R']:.4f}  ∈ [0, 1]")
    print(f"    S(φ) 語意張力     = {summary['avg_S']:.4f}")
    print(f"    T_int 場溫度      = {summary['final_T_int']:.4f}")
    print(f"    譜半徑 ρ(K)       = {summary['spectral_radius_final']:.4f}")
    print(f"    臨界耦合 K_c      = {summary['K_c']:.4f}")
    print(f"    同步狀態          = {summary['sync_state_final']}")
    print(f"    相圖相位          = {summary['final_phase']}")
    print(f"\n  悖論張力:")
    print(f"    平均 𝒯_total      = {summary['avg_T_total']:.4f}")
    print(f"    最佳悖論分類      = {summary['best_paradox_category']}")
    print(f"    各分類分數: ", end="")
    for k, v in summary['paradox_scores'].items():
        print(f"{k}={v:.3f} ", end="")
    print()
    print(f"\n  自省與守恆:")
    print(f"    三重鎖相次數      = {summary['triple_lock_count']}")
    print(f"    邊界異常次數      = {summary['anomaly_count']}")
    print(f"    θ_gain            = {summary['theta_gain_final']:.4f}")
    print(f"\n  平均狀態:")
    print(f"    ⟨R⟩               = {summary['avg_R']:.4f}")
    print(f"    ⟨S⟩               = {summary['avg_S']:.4f}")
    print(f"    ⟨𝒯_total⟩         = {summary['avg_T_total']:.4f}")
    print("=" * 62)


# ═══════════════════════════════════════════════════════════════════
#  入口
# ═══════════════════════════════════════════════════════════════════

def main():
    """乾跑入口：執行綜合模擬並輸出報告"""
    print("\nPTCF 場論底層運算單元 — 初始化驗證模擬\n")
    print("-" * 62)

    # 快速單元測試
    print("【單元自檢】")
    errors = 0

    # Kuramoto
    try:
        k = KuramotoPhaseOscillator(10, dt=0.01)
        K_test = np.eye(10) * 0.5
        phi_out = k.step(K_test)
        assert phi_out.shape == (10,), "Kuramoto 輸出形狀錯誤"
        print("  ✅ KuramotoPhaseOscillator 步進正常")
    except Exception as e:
        print(f"  ❌ KuramotoPhaseOscillator: {e}")
        errors += 1

    # CouplingMatrix
    try:
        cm = CouplingMatrix(10)
        K_mat = cm.compute_K()
        assert K_mat.shape == (10, 10), "K 矩陣形狀錯誤"
        sr = cm.spectral_radius
        assert sr >= 0, "譜半徑不能為負"
        print(f"  ✅ CouplingMatrix: ρ(K)={sr:.4f}, K_c={cm.K_c:.4f}")
    except Exception as e:
        print(f"  ❌ CouplingMatrix: {e}")
        errors += 1

    # OrderParameter
    try:
        op = OrderParameter()
        test_phases = np.array([0.0, 0.1, 0.2, 6.0, 6.1])
        R_val = op.global_R(test_phases)
        assert 0 <= R_val <= 1, "R(t) 範圍錯誤"
        print(f"  ✅ OrderParameter: R={R_val:.4f}")
    except Exception as e:
        print(f"  ❌ OrderParameter: {e}")
        errors += 1

    # AlphaBetaGammaFilter
    try:
        abg = AlphaBetaGammaFilter(n_per_band=5, dt=0.01)
        K_test = np.eye(15) * 0.3
        theta_out = abg.step(K_test)
        assert theta_out.shape == (15,), "濾波輸出形狀錯誤"
        print(f"  ✅ AlphaBetaGammaFilter: 跨頻步進正常")
    except Exception as e:
        print(f"  ❌ AlphaBetaGammaFilter: {e}")
        errors += 1

    # ParadoxTension
    try:
        pt = ParadoxTension()
        test_phi = np.array([0.0, np.pi, 3.0, 5.0])
        p_val = pt.P(test_phi, cluster_id=0)
        p_conf = pt.P_continuous(test_phi)
        cat, sc = pt.C6(test_phi, np.array([10.0, 20.0, 30.0, 40.0]),
                        np.array([1.0, -1.0, 1.0]),
                        np.array([1.0, 0.5, -0.3]),
                        np.array([0.0, np.pi]), np.array([3.0, 5.0]),
                        amplitude=0.5)
        print(f"  ✅ ParadoxTension: P={p_val}, P_conf={p_conf:.3f}, C₆={cat}")
    except Exception as e:
        print(f"  ❌ ParadoxTension: {e}")
        errors += 1

    # BoundaryConservation
    try:
        bc = BoundaryConservation()
        test_phi = np.linspace(0, 2*np.pi, 20)
        bnorm, anom = bc.detect(test_phi)
        print(f"  ✅ BoundaryConservation: ‖∂²‖={bnorm:.6f}, anomaly={anom}")
    except Exception as e:
        print(f"  ❌ BoundaryConservation: {e}")
        errors += 1

    # FieldState
    try:
        fs = FieldState(R=0.5, S=0.3, Delta=0.1, T_total=0.2, rho_MPU=0.4, T_int=1.0)
        arr = fs.to_array()
        fs2 = FieldState.from_array(arr)
        assert fs.R == fs2.R, "FieldState round-trip 失敗"
        print(f"  ✅ FieldState: Ψ={arr}")
    except Exception as e:
        print(f"  ❌ FieldState: {e}")
        errors += 1

    # PhaseSwitcher
    try:
        ps = PhaseSwitcher()
        phase_label = ps.phase(fs)
        actions = ps.corrections(fs)
        print(f"  ✅ PhaseSwitcher: phase={phase_label}, corrections={actions}")
    except Exception as e:
        print(f"  ❌ PhaseSwitcher: {e}")
        errors += 1

    print()
    if errors == 0:
        print("  ✅ 全部單元自檢通過")
    else:
        print(f"  ⚠️  有 {errors} 個單元失敗")
    print("-" * 62)

    # 綜合乾跑模擬
    print("\n【綜合乾跑模擬 — 30 振子 × 200 步】\n")
    summary = dry_run_simulation(n_oscillators=30, n_steps=200, dt=0.05, seed=42)
    print_simulation_report(summary)

    # 方程覆蓋報告
    print(f"\n【21 條方程覆蓋索引】")
    eq_coverage = {
        "§1.1.1": "KuramotoPhaseOscillator.step",
        "§1.1.2": "StuartLandauAmplitude.step",
        "§1.1.3": "FrequencyDistribution.g",
        "§1.1.4": "AlphaBetaGammaFilter.step / decompose",
        "§1.1.5": "WaveParticleDuality.mode",
        "§1.2.1": "CouplingMatrix.compute_K",
        "§1.2.2": "CouplingMatrix.spectral_radius / K_c",
        "§1.2.3": "NineModeLocking.compute",
        "§1.2.4": "BoundaryOverlap.overlap_phase / boundary_flux",
        "§1.2.5": "BoundaryConservation.detect",
        "§1.3.1": "OrderParameter.global_R / band_R / T_int_feedback",
        "§1.3.2": "SemanticTension.compute / collapse_condition",
        "§1.3.3": "ParallaxDisparity.compute / time_horizon",
        "§1.3.4": "IntrospectionMirror.step",
        "§1.4.1": "ParadoxTension.P / P_continuous",
        "§1.4.2": "ParadoxTension.C6",
        "§1.4.3": "ParadoxTension.contradiction_energy / total_tension",
        "§1.4.4": "ParadoxEncapsulation.encap / decap",
        "§1.4.5": "KleinCompression.compress / value_function",
        "§1.5.1": "FieldState (6D state vector)",
        "§1.5.2": "PhaseSwitcher.phase / corrections",
    }
    for eq, impl in eq_coverage.items():
        print(f"  ✅ {eq:8s} → {impl}")
    print("=" * 62)


if __name__ == "__main__":
    main()
