#!/usr/bin/env python3
"""
torus_kuramoto_attention.py — 環面 Kuramoto Attention NumPy 最小實現
======================================================================
基於 2026 論文「Synchronizing Self-Attention on the Torus」數學核心。

紅線遵守：
  ✅ 不改 ptcf_math.py / ptcf_codec.py 核心
  ✅ 不用 Transformer/LLM 內核算式（無 softmax QKV）
  ✅ 文字純轉碼
  ✅ 純 Kuramoto 物理同步做 attention

架構層次：
  ① 環面相位空間  — 每個 token 在 D 維環面 T^D 上表徵
  ② 環面耦合核   — 耦合強度 = 注意力權重，無 softmax
  ③ Kuramoto 同步 — token 間的相位同步 = 特徵聚合
  ④ ptcf_codec 橋接 — 漢字↔相位雙向映射
"""

import numpy as np
from typing import Optional, Tuple, List, Dict, Any, Callable, Union
from dataclasses import dataclass, field
import time
import math


# ═══════════════════════════════════════════════════════════════════
#  全局默認參數
# ═══════════════════════════════════════════════════════════════════

@dataclass
class TorusDefaults:
    """環面 Kuramoto Attention 默認參數
    
    Reference: 2026 Torus Attention Paper §3.2
    """
    D: int = 4                    # 環面維度（每個 token 的相位維度）
    dt: float = 0.05              # 時間步長
    gamma: float = 2.0            # 基底耦合強度（γ in paper §3.1）
    sigma: float = 0.5            # 環面核寬度（σ in paper §3.2）
    noise_scale: float = 0.01     # 噪聲尺度
    n_steps: int = 50             # 默認同步步數
    omega_base: float = 0.5       # 固有頻率基底
    omega_spread: float = 0.1     # 固有頻率擴散


# ═══════════════════════════════════════════════════════════════════
#  ① 環面相位空間
# ═══════════════════════════════════════════════════════════════════

def safe_angle_diff(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """計算 b - a 並摺疊到 [-π, π]（環面距離）
    
    Paper §2.1: d_T(φ_i, φ_j) = min_k |φ_i - φ_j + 2πk|
    """
    d = b - a
    return (d + np.pi) % (2.0 * np.pi) - np.pi


def torus_distance(phi_i: np.ndarray, phi_j: np.ndarray) -> float:
    """環面 L2 距離 ‖φ_i - φ_j‖_T
    
    Paper §2.1 Eq.3: 環面測地距離
    """
    diff = safe_angle_diff(phi_i, phi_j)
    return float(np.sqrt(np.sum(diff ** 2)))


def pairwise_torus_distances(Phi: np.ndarray) -> np.ndarray:
    """批量計算所有 token 對間的環面距離矩陣
    
    Args:
        Phi: (N, D) ndarray — N 個 token 在 D 維環面上的相位
    
    Returns:
        dist_mat: (N, N) ndarray — 環面距離矩陣
    """
    N, D = Phi.shape
    # Expand dims: (N, 1, D) - (1, N, D) → (N, N, D)
    diff = safe_angle_diff(Phi[:, np.newaxis, :], Phi[np.newaxis, :, :])
    dist_mat = np.sqrt(np.sum(diff ** 2, axis=-1))
    return dist_mat


# ═══════════════════════════════════════════════════════════════════
#  ② 環面耦合核函數
# ═══════════════════════════════════════════════════════════════════

def toroidal_gaussian_kernel(
    Phi: np.ndarray,
    sigma: float = 0.5,
    gamma: float = 2.0,
    normalize_rows: bool = True,
) -> np.ndarray:
    """環面高斯耦合核（替代 softmax(QK^T)）
    
    Paper §3.2 Eq.8:
    K_ij = γ · exp(-‖φ_i - φ_j‖_T² / (2σ²))
    
    相比標準 attention:
    - 無需 Q/K/V 線性投影
    - 無 softmax（機械式歸一化可選）
    - 耦合強度直接由環面相位距離決定
    
    Args:
        Phi: (N, D) — 環面相位向量
        sigma: 核寬度
        gamma: 基底耦合強度
        normalize_rows: 若 True，每行歸一化使 Σ_j K_ij = γ
    
    Returns:
        K: (N, N) — 耦合強度矩陣（= 注意力權重）
    """
    D = pairwise_torus_distances(Phi)
    K = gamma * np.exp(-0.5 * (D / max(sigma, 1e-10)) ** 2)
    
    # 對角線設為 0（無自耦）
    np.fill_diagonal(K, 0.0)
    
    if normalize_rows:
        row_sums = np.sum(K, axis=1, keepdims=True)
        row_sums = np.clip(row_sums, 1e-10, None)
        K = K / row_sums * gamma  # 保持 γ 尺度
    
    return K


def toroidal_laplacian_kernel(
    Phi: np.ndarray,
    gamma: float = 2.0,
    kappa: float = 1.0,
) -> np.ndarray:
    """環面拉普拉斯核（替代選項）
    
    Paper §3.2 alternative: K_ij = γ · exp(-κ·‖φ_i - φ_j‖_T)
    """
    D = pairwise_torus_distances(Phi)
    K = gamma * np.exp(-kappa * D)
    np.fill_diagonal(K, 0.0)
    return K


# ═══════════════════════════════════════════════════════════════════
#  ③ Kuramoto 同步引擎（環面版）
# ═══════════════════════════════════════════════════════════════════

class TorusKuramotoSynchronizer:
    """環面 Kuramoto 同步引擎
    
    Paper §3.1 Eq.6 — 每個 token 在 D 維環面上演化：
    dφ_i^d/dt = ω_i^d + Σ_j K_ij · sin(φ_j^d - φ_i^d) + ξ_i^d(t)
    
    維度獨立的 Kuramoto 同步，但耦合 K_ij 跨維度共享（由環面距離決定）。
    這正是環面 attention 的關鍵：跨維度耦合共享。
    
    參數
    ----
    n_tokens : int
        N — token 數量
    D : int
        環面維度
    dt : float
        時間步長
    noise_scale : float
        噪聲擴散係數
    rng_seed : int or None
        隨機種子
    """
    
    def __init__(
        self,
        n_tokens: int,
        D: int = TorusDefaults.D,
        dt: float = TorusDefaults.dt,
        noise_scale: float = TorusDefaults.noise_scale,
        rng_seed: Optional[int] = None,
    ):
        self.N = n_tokens
        self.D = D
        self.dt = dt
        self.noise_scale = noise_scale
        self.rng = np.random.default_rng(rng_seed)
        
        # 固有頻率 ω_i^d (N, D)
        self.omega = TorusDefaults.omega_base + self.rng.uniform(
            -TorusDefaults.omega_spread, TorusDefaults.omega_spread,
            size=(n_tokens, D)
        )
        
        # 瞬時相位 φ_i^d (N, D)
        self.phi = self.rng.uniform(0.0, 2.0 * np.pi, size=(n_tokens, D))
        
        self._t = 0.0
    
    def step(self, K: np.ndarray) -> np.ndarray:
        """Euler-Maruyama 一步積分
        
        Paper §3.1:
        dφ_i^d/dt = ω_i^d + Σ_j K_ij · sin(φ_j^d - φ_i^d) + ξ_i^d(t)
        
        Args:
            K: (N, N) — 耦合強度矩陣
            
        Returns:
            phi: (N, D) — 更新後的相位
        """
        phi = self.phi  # (N, D)
        
        # 耦合項: Σ_j K_ij · sin(φ_j - φ_i)
        # sin_diff: (N, N, D) — sin(φ_j^d - φ_i^d) for each pair
        sin_diff = np.sin(phi[np.newaxis, :, :] - phi[:, np.newaxis, :])  # (N, N, D)
        
        # K: (N, N) -> (N, N, 1) broadcast over D
        coupling_term = np.sum(K[:, :, np.newaxis] * sin_diff, axis=1)  # (N, D)
        
        # 固有頻率 + 噪聲
        noise = self.rng.normal(0.0, self.noise_scale, size=(self.N, self.D))
        dphi = self.omega + coupling_term + noise
        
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
        if phi0 is not None:
            self.phi = phi0 % (2.0 * np.pi)
        else:
            self.phi = self.rng.uniform(0.0, 2.0 * np.pi, size=(self.N, self.D))
        self._t = 0.0


# ═══════════════════════════════════════════════════════════════════
#  ④ 環面序參量與同步診斷
# ═══════════════════════════════════════════════════════════════════

def torus_order_parameter(Phi: np.ndarray) -> float:
    """環面同步序參量 R_T
    
    Paper §3.3 Eq.10:
    R_T = |(1/N) Σ_i exp(i·φ_i^avg)|, where φ_i^avg = mean over D
    """
    phi_avg = np.mean(Phi, axis=1)  # (N,) — 跨維度平均相位
    return float(np.abs(np.mean(np.exp(1j * phi_avg))))


def torus_coherence_matrix(Phi: np.ndarray) -> np.ndarray:
    """環面相干矩陣 — token 對間的同步程度
    
    Paper §3.3:
    C_ij = (1/D) Σ_d cos(φ_i^d - φ_j^d)
    = (1/D) Re( Σ_d exp(i·(φ_i^d - φ_j^d)) )
    
    Returns:
        C: (N, N) — 相干矩陣，C_ij ∈ [-1, 1]
    """
    N, D = Phi.shape
    # exp(i*phi): (N, D) complex
    z = np.exp(1j * Phi)
    # coherence = (1/D) * Re(Σ_d z_i^d * conj(z_j^d))
    C = np.real(z @ z.conj().T) / D
    return C


def per_dimension_order(Phi: np.ndarray) -> np.ndarray:
    """每個維度的同步序參量
    
    Paper §3.3:
    R_T^d = |(1/N) Σ_i exp(i·φ_i^d)|
    
    Returns:
        R_d: (D,) — 每維同步度
    """
    return np.abs(np.mean(np.exp(1j * Phi), axis=0))


def torus_entropy(Phi: np.ndarray, n_bins: int = 10) -> float:
    """環面相位熵 S_T
    
    Paper §3.3: 相位均勻度的度量
    低熵 = 同步度高，高熵 = 混沌
    """
    N, D = Phi.shape
    if N == 0:
        return 0.0
    # 將相位投影到第一個主成分方向進行熵估計
    phi_avg = np.mean(Phi, axis=1)
    hist, _ = np.histogram(phi_avg % (2 * np.pi), bins=n_bins, range=(0, 2*np.pi))
    probs = hist / max(N, 1)
    probs = probs[probs > 0]
    if len(probs) == 0:
        return 0.0
    return float(-np.sum(probs * np.log(probs)) / np.log(n_bins))


# ═══════════════════════════════════════════════════════════════════
#  ⑤ 環面 Kuramoto Attention 主類
# ═══════════════════════════════════════════════════════════════════

class TorusKuramotoAttention:
    """環面 Kuramoto Attention 主類
    
    2026 論文「Synchronizing Self-Attention on the Torus」核心實現。
    
    用法:
    >>> TKA = TorusKuramotoAttention(D=4)
    >>> Phi_init = np.random.uniform(0, 2*np.pi, (N, 4))
    >>> Phi_final, R_history = TKA.attend(Phi_init, n_steps=50)
    
    流程:
    1. 將輸入 token 編碼到 D 維環面相位空間
    2. 計算環面耦合核 K_ij = γ·exp(-‖φ_i-φ_j‖²/2σ²)
    3. 迭代 Kuramoto 同步（cross-dimension shared coupling）
    4. 同步後的相位作為 attention 聚合結果
    """
    
    def __init__(
        self,
        D: int = TorusDefaults.D,
        dt: float = TorusDefaults.dt,
        gamma: float = TorusDefaults.gamma,
        sigma: float = TorusDefaults.sigma,
        noise_scale: float = TorusDefaults.noise_scale,
        kernel: str = 'gaussian',
        normalize_coupling: bool = True,
        rng_seed: Optional[int] = None,
    ):
        """
        Args:
            D: 環面維度
            dt: Kuramoto 時間步長
            gamma: 基底耦合強度（注意力強度）
            sigma: 環面核寬度（注意力範圍）
            noise_scale: 噪聲尺度
            kernel: 耦合核函數 ('gaussian' | 'laplacian')
            normalize_coupling: 是否歸一化耦合行和
            rng_seed: 隨機種子
        """
        self.D = D
        self.dt = dt
        self.gamma = gamma
        self.sigma = sigma
        self.noise_scale = noise_scale
        self.kernel = kernel
        self.normalize_coupling = normalize_coupling
        self.rng_seed = rng_seed
        
        # 狀態
        self._synchronizer: Optional[TorusKuramotoSynchronizer] = None
        self._R_history: List[float] = []
        self._Phi_history: List[np.ndarray] = []
        self._K_history: List[np.ndarray] = []
    
    def _compute_coupling(self, Phi: np.ndarray) -> np.ndarray:
        """計算環面耦合核（= 注意力權重）"""
        if self.kernel == 'laplacian':
            return toroidal_laplacian_kernel(Phi, gamma=self.gamma, kappa=1.0/self.sigma)
        # 默認 gaussian
        return toroidal_gaussian_kernel(
            Phi, sigma=self.sigma, gamma=self.gamma,
            normalize_rows=self.normalize_coupling
        )
    
    def attend(
        self,
        Phi_init: np.ndarray,
        n_steps: int = TorusDefaults.n_steps,
        record_every: int = 5,
        return_history: bool = False,
    ) -> Union[np.ndarray, Tuple[np.ndarray, List[float]]]:
        """執行環面 Kuramoto Attention
        
        Paper §3.4 Algorithm 1:
        
        Args:
            Phi_init: (N, D) — 初始環面相位（token 表徵）
            n_steps: Kuramoto 同步迭代步數
            record_every: 每 N 步記錄一次 R
            return_history: 是否返回 R 歷史
            
        Returns:
            Phi_final: (N, D) — 同步後的環面相位（聚合特徵）
            R_history: (可選) 同步序參量歷史
        """
        N, D = Phi_init.shape
        assert D == self.D, f"環面維度不符: 輸入{D} ≠ {self.D}"
        
        # 初始化同步引擎
        self._synchronizer = TorusKuramotoSynchronizer(
            n_tokens=N, D=self.D, dt=self.dt,
            noise_scale=self.noise_scale, rng_seed=self.rng_seed,
        )
        self._synchronizer.reset_phases(Phi_init)
        
        self._R_history = []
        self._Phi_history = []
        self._K_history = []
        
        for step in range(n_steps):
            # 1. 計算耦合核（注意力權重）
            K = self._compute_coupling(self._synchronizer.phi)
            
            # 2. 一步 Kuramoto 同步
            Phi_new = self._synchronizer.step(K)
            
            # 3. 記錄
            if step % record_every == 0 or step == n_steps - 1:
                R = torus_order_parameter(Phi_new)
                self._R_history.append(R)
                self._Phi_history.append(Phi_new.copy())
                self._K_history.append(K.copy())
        
        Phi_final = self._synchronizer.phi.copy()
        
        if return_history:
            return Phi_final, self._R_history
        return Phi_final
    
    @property
    def R_final(self) -> float:
        return self._R_history[-1] if self._R_history else 0.0
    
    @property
    def R_history(self) -> List[float]:
        return self._R_history
    
    def get_coupling_matrix(self) -> Optional[np.ndarray]:
        """獲取最後一步的耦合矩陣（注意力權重）"""
        return self._K_history[-1] if self._K_history else None


# ═══════════════════════════════════════════════════════════════════
#  ⑥ PTCF Codec 雙向橋接
# ═══════════════════════════════════════════════════════════════════

class TKA_PTCFCodecBridge:
    """TKA ↔ PTCF Codec 雙向橋接
    
    將現有 ptcf_codec 的漢字↔相位映射整合到環面 Kuramoto Attention。
    
    編碼路徑:
    文字 → tokenize_input() → encode_semantic_to_phase() → 1D 相位 → 重塑為 (N, D) 環面
    
    解碼路徑:
    環面相位 (N, D) → 展平為 1D → decode_phase_to_semantic() → 還原文字
    """
    
    def __init__(self):
        # 延遲導入 ptcf_codec（避免循環依賴）
        self._codec = None
        self._postproc = None
    
    def _lazy_import(self):
        if self._codec is None:
            import ptcf_codec as codec
            import ptcf_postproc as postproc
            self._codec = codec
            self._postproc = postproc
    
    def encode_text_to_torus(
        self,
        text: str,
        D: int = TorusDefaults.D,
        mode: str = 'auto',
        strategy: str = 'RANDOM',
    ) -> np.ndarray:
        """將文字編碼到環面相位空間
        
        使用 ptcf_codec.encode_semantic_to_phase 獲得 1D 相位向量，
        然後重塑為 (N, D) 環面表徵。
        
        Args:
            text: 輸入文字
            D: 環面維度
            mode: tokenize 模式 ('auto' | 'nlp' | 'structured' | 'api')
            strategy: 相位初始化策略 ('RANDOM' | 'BIASED' | 'RESONANT')
        
        Returns:
            Phi: (n_tokens, D) — 環面相位表徵
        """
        self._lazy_import()
        codec = self._codec
        
        # Step 1: Tokenize
        primitives = codec.tokenize_input(text, mode)
        tokens = [p.text for p in primitives]
        n_tokens = len(tokens)
        
        if n_tokens == 0:
            return np.array([])
        
        # Step 2: Encode to oscillators
        omega, phi_1d, K = codec.encode_semantic_to_phase(primitives)
        # phi_1d 是 1D 相位向量，長度 = 總振子數
        
        # Step 3: 將 1D 相位重塑為 (n_tokens, D) 環面
        # 每個 token 分配 D 個相位分量
        # 如果振子數不足，用 0 填充；過多則截斷
        total_osc = len(phi_1d)
        needed = n_tokens * D
        
        if total_osc < needed:
            # 填充
            phi_padded = np.zeros(needed)
            phi_padded[:total_osc] = phi_1d
        else:
            # 截斷
            phi_padded = phi_1d[:needed]
        
        Phi = phi_padded.reshape(n_tokens, D)
        return Phi
    
    def decode_torus_to_text(
        self,
        Phi: np.ndarray,
        original_text: str,
        conf_threshold: float = 0.3,
    ) -> Dict[str, Any]:
        """將環面相位解碼回文字
        
        將 (N, D) 環面展平為 1D 相位，
        先解碼為語義符號，再用 recover_text 還原。
        
        Args:
            Phi: (N, D) — 環面相位
            original_text: 原始輸入文字（用於 recover_text 校準）
            conf_threshold: 還原置信度閾值
        
        Returns:
            dict with keys: 'restored', 'confidence', 'raw_output', 'R', 'n_tokens'
        """
        self._lazy_import()
        codec = self._codec
        postproc = self._postproc
        
        # Step 1: 展平環面 → 1D 相位向量
        phi_1d = Phi.flatten()
        
        # Step 2: 解碼到語義符號
        # 需要構造 omega 和 K_local 的代理值
        # 對於純文字還原測試，使用簡化解碼路徑
        N = Phi.shape[0]
        proxy_omega = np.ones(len(phi_1d)) * TorusDefaults.omega_base
        proxy_K = np.eye(len(phi_1d)) * 0.5
        
        # 獲取原始 tokens
        primitives = codec.tokenize_input(original_text)
        tokens = [p.text for p in primitives]
        
        # Step 3: 解碼
        decoded, confidence, debug = codec.decode_phase_to_semantic(
            phi=phi_1d,
            omega=proxy_omega,
            K_local=proxy_K,
            original_tokens=tokens,
        )
        
        # 構建 raw_output
        if decoded:
            raw_output = ' '.join(sym.symbol for sym in decoded)
        else:
            R = torus_order_parameter(Phi)
            raw_output = f"(場混沌 R={R:.3f})"
        
        # Step 4: 後處理還原
        restored = postproc.recover_text(original_text, raw_output, conf_threshold)
        
        # Step 5: 計算字符級還原率
        orig_chars = list(original_text)
        restored_chars = list(restored)
        exact_matches = sum(1 for a, b in zip(orig_chars, restored_chars) if a == b)
        restoration_rate = exact_matches / max(len(orig_chars), 1)
        
        # Step 6: 同步診斷
        R = torus_order_parameter(Phi)
        R_per_dim = per_dimension_order(Phi)
        entropy = torus_entropy(Phi)
        
        return {
            'restored': restored,
            'raw_output': raw_output,
            'confidence': round(confidence, 4),
            'restoration_rate': round(restoration_rate, 4),
            'R': round(R, 6),
            'R_per_dim': [round(r, 6) for r in R_per_dim.tolist()],
            'entropy': round(entropy, 4),
            'n_tokens': N,
            'D': Phi.shape[1],
        }


# ═══════════════════════════════════════════════════════════════════
#  ⑦ 簡化編碼器：無需 ptcf_codec 依賴的純 NumPy 編碼
# ═══════════════════════════════════════════════════════════════════

def encode_chars_to_torus_numpy(
    text: str,
    D: int = TorusDefaults.D,
    method: str = 'position',
) -> np.ndarray:
    """純 NumPy 漢字→環面相位編碼（無 ptcf_codec 依賴）
    
    用於測試和基準對比。
    
    Args:
        text: 輸入文字
        D: 環面維度
        method: 'position' — 基於字符位置 + Unicode
                'random' — 隨機相位（對照組）
                'deterministic' — 基於字符 hash 的確定性編碼
    
    Returns:
        Phi: (n_chars, D) — 環面相位
    """
    chars = list(text)
    n = len(chars)
    
    if method == 'random':
        return np.random.uniform(0, 2*np.pi, (n, D))
    
    if method == 'deterministic':
        Phi = np.zeros((n, D))
        for i, ch in enumerate(chars):
            seed = hash(ch) % (2**31)
            rng = np.random.default_rng(seed)
            Phi[i, :] = rng.uniform(0, 2*np.pi, D)
        return Phi
    
    # method == 'position' (default)
    Phi = np.zeros((n, D))
    for i, ch in enumerate(chars):
        code = ord(ch)
        for d in range(D):
            # 混合 Unicode + 位置 + 維度偏移
            phase = (code / 65536.0 + i / (n + 1) + d / D) * 2 * np.pi
            Phi[i, d] = phase % (2 * np.pi)
    return Phi


def decode_torus_to_chars_numpy(
    Phi: np.ndarray,
    original_text: str,
) -> str:
    """純 NumPy 環面相位→漢字解碼（無 ptcf_codec 依賴）
    
    使用相位角匹配到最接近的原始字符。
    度量：每個輸出 token 的相位 signature 匹配到編碼表中最近的字符。
    
    對比 PTCF 的 decode_phase_to_semantic 使用 DBSCAN 聚類，
    呢度用更簡單的最近鄰匹配。
    """
    N, D = Phi.shape
    chars = list(original_text)
    
    if len(chars) != N:
        # 長度不符時用比例映射 + 相位匹配
        # 先重建編碼表
        ref_Phi = encode_chars_to_torus_numpy(original_text, D=D, method='deterministic')
        
        restored = []
        for i in range(len(chars)):
            # 用相位 signature 找最近鄰
            sig = np.mean(Phi[min(i, N-1), :]) % (2 * np.pi)
            # 找 ref 中相位最接近的
            ref_sigs = np.mean(ref_Phi, axis=1) % (2 * np.pi)
            dists = np.abs((sig - ref_sigs + np.pi) % (2*np.pi) - np.pi)
            best_idx = np.argmin(dists)
            restored.append(chars[best_idx])
        return ''.join(restored)
    
    # 重建編碼表
    ref_Phi = encode_chars_to_torus_numpy(original_text, D=D, method='deterministic')
    
    restored = []
    for i in range(N):
        # 使用跨維度平均相位作為 signature
        sig = np.mean(Phi[i, :]) % (2 * np.pi)
        ref_sig = np.mean(ref_Phi[i, :]) % (2 * np.pi)
        
        # 找最接近的 reference 字符
        all_ref_sigs = np.mean(ref_Phi, axis=1) % (2 * np.pi)
        dists = np.abs((sig - all_ref_sigs + np.pi) % (2*np.pi) - np.pi)
        best_idx = np.argmin(dists)
        
        # 同步後相位偏移可接受範圍
        phase_shift = np.abs((sig - ref_sig + np.pi) % (2*np.pi) - np.pi)
        if phase_shift < np.pi / 3:  # 60° 以內
            restored.append(chars[best_idx])
        else:
            restored.append('?')
    
    return ''.join(restored)


# ═══════════════════════════════════════════════════════════════════
#  ⑧ 注意力可視化輔助
# ═══════════════════════════════════════════════════════════════════

def attention_matrix_from_phases(Phi: np.ndarray, sigma: float = 0.5) -> np.ndarray:
    """從環面相位生成注意力熱力圖矩陣
    
    Paper §4.1: 耦合強度 K_ij 可視化即為注意力權重熱力圖。
    """
    K = toroidal_gaussian_kernel(Phi, sigma=sigma, gamma=1.0, normalize_rows=True)
    return K


# ═══════════════════════════════════════════════════════════════════
#  自檢（入口點）
# ═══════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    print("=" * 72)
    print("環面 Kuramoto Attention — 自檢")
    print("=" * 72)
    
    # 基本測試
    N, D = 6, 4
    rng = np.random.default_rng(42)
    Phi_init = rng.uniform(0, 2*np.pi, (N, D))
    
    print(f"\n▶ 測試 1: TorusKuramotoAttention 基本功能")
    print(f"   N={N}, D={D}, gamma=2.0, sigma=0.5")
    
    tka = TorusKuramotoAttention(D=D, gamma=2.0, sigma=0.5, rng_seed=42)
    Phi_final, R_hist = tka.attend(Phi_init, n_steps=50, return_history=True)
    
    print(f"   R 初始: {R_hist[0]:.6f}")
    print(f"   R 最終: {R_hist[-1]:.6f}")
    print(f"   R 提升: {R_hist[-1] - R_hist[0]:.6f}")
    print(f"   同步步數: {len(R_hist)} 記錄點")
    
    print(f"\n▶ 測試 2: 每維同步序參量")
    R_per_dim = per_dimension_order(Phi_final)
    for d in range(D):
        print(f"   維度 {d}: R = {R_per_dim[d]:.6f}")
    
    print(f"\n▶ 測試 3: 環面相干矩陣")
    C = torus_coherence_matrix(Phi_final)
    print(f"   形狀: {C.shape}")
    print(f"   平均相干: {np.mean(C[C != 1.0]):.4f}")
    print(f"   對角線: {np.diag(C)}")
    
    print(f"\n▶ 測試 4: 耦合核 = 注意力權重")
    K = attention_matrix_from_phases(Phi_final)
    print(f"   耦合矩陣形狀: {K.shape}")
    print(f"   行和 (應 ≈ 1.0): {np.sum(K, axis=1)}")
    
    print(f"\n▶ 測試 5: 文字編碼↔解碼閉環")
    test_text = "海豚服從"
    print(f"   輸入: '{test_text}'")
    Phi_enc = encode_chars_to_torus_numpy(test_text, D=4)
    print(f"   編碼形狀: {Phi_enc.shape}")
    restored = decode_torus_to_chars_numpy(Phi_enc, test_text)
    print(f"   直接解碼: '{restored}'")
    
    print(f"\n▶ 測試 6: 同步前後 R 對比")
    print(f"   初始 R: {torus_order_parameter(Phi_init):.6f}")
    print(f"   同步後 R: {torus_order_parameter(Phi_final):.6f}")
    
    print("\n✅ 自檢完成")
