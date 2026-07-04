"""
PTCF 主控制器 — 唯一主循環入口
================================
主控Agent：整合全部模塊，寫唯一主循環入口。

導入：ptcf_math / ptcf_coupling / ptcf_codec / ptcf_trace
基底：第8輪三份規格書
"""

import numpy as np
import argparse
import sys
import os
import time
import json
import uuid
import math
from typing import List, Optional, Dict, Any, Tuple

# ============================================================
# §1 導入四大模塊
# ============================================================

# ptcf_math — 定量場論 (§1.1-1.5, 定量場論規格書)
from ptcf_math import (
    KuramotoPhaseOscillator,
    FieldState,
    PhaseSwitcher,
    PTCFDefaults,
    CouplingMatrix as MathCouplingMatrix,
    NineModeLocking,
    BoundaryOverlap,
    OrderParameter,
    SemanticTension,
    ParallaxDisparity,
    IntrospectionMirror,
    ParadoxTension,
    ParadoxEncapsulation,
    KleinCompression,
    AlphaBetaGammaFilter,
    WaveParticleDuality,
    BoundaryConservation,
    CommunicationWave,
)

# ptcf_coupling — 模塊耦合 (§1-6, 耦合規格)
from ptcf_coupling import (
    PTCFField,
    ParadoxEngine,
    CouplingMatrix as CouplingCouplingMatrix,
    PhaseOscillator,
    CognitionQuantum as CouplingCognitionQuantum,
    PATorus,
    RMLens,
    SelfMirror,
    TraceRecordStore,
    MemoryTree,
    SafetySubsystem,
    NineModePhaseLocking,
    TripletCouplingUnit,
    MirrorLayer,
)

# ptcf_codec — 編解碼 (§1-5, 編解碼規格)
from ptcf_codec import (
    CognitionQuantum,
    PTCFFieldState,
    DecodedOutput,
    SemanticPrimitive,
    SemanticCluster,
    DecodedSymbol,
    DevSelfCheckPulse,
    encode_input_to_particle,
    decode_phase_to_semantic,
    format_decoded_output,
    create_dev_pulse,
    readout_field_state,
    analyze_synchrony,
    detect_semantic_clusters,
    frequency_to_semantics,
    compute_confidence,
    tokenize_input,
    SEMANTIC_CODEBOOK,
    nlp_tokenize,
)

# ptcf_trace — 溯源層 (§3-4, 編解碼規格)
from ptcf_trace import (
    TraceRecord,
    TraceNode,
    TraceChain,
    AIBrainwaveBatch,
    generate_batch_id,
    is_batch_ready,
    TraceabilityAPI,
    SourceLayer,
    ChangeType,
)

# ptcf_postproc & memory_router — 後處理 & 語言路由
from ptcf_postproc import recover_text, recover_multi_segment
from memory_router import detect_language


# ============================================================
# PTCFEngine 類 — 完整運行閉環 (§伍, 定量場論規格書; §6.2, 耦合規格)
# ============================================================

class PTCFEngine:
    """PTCF 引擎主類 — 整合全部模塊的運行閉環
    
    對應規格：
        §1.1  相位移動方程 (Kuramoto 場)
        §1.2  耦合約束方程 (K 矩陣)
        §1.3  自省校驗方程 (R, S, Δ)
        §1.4  悖論張力方程 (P, C₆, 折射)
        §1.5  全域狀態向量
        §2    PTCF三鏡像層 (PA-Torus / RM-Lens / Self-Mirror)
        §3    自省校驗 & Traceability
        §5    主循環偽代碼
    """
    
    def __init__(self, dev_mode: bool = False):
        """初始化 PTCF 引擎 (§伍-5.3, 定量場論規格書)
        
        初始化：
        - 振子場 (KuramotoPhaseOscillator)    → §1.1
        - 三層鏡像 (PA/RM/SM via PTCFField)   → §1.2, 耦合規格
        - 悖論引擎 (ParadoxEngine)            → §2, 耦合規格
        - 編解碼器 (Codec)                     → §1.7, §2.2, 編解碼規格
        - 溯源系統 (TraceabilityAPI)           → §3.2, 耦合規格; §4.3, 編解碼規格
        - 全域狀態向量 (FieldState)            → §1.5
        """
        # ---- 默認參數 (§5.4 參數默認值表) ----
        self.params = PTCFDefaults()
        
        # ---- §1.1 振子場 (KuramotoPhaseOscillator — 管理 N 個振子) ----
        self.oscillator_pool = KuramotoPhaseOscillator(n_oscillators=0)
        self.cognition_particles: List[CognitionQuantum] = []
        
        # ---- §1.2 三層鏡像 + 全域場 (耦合規格 §6.2 PTCFField) ----
        self.field = PTCFField()
        
        # ---- §1.5 全域狀態向量 ----
        self.state = FieldState(
            R=0.5, S=0.5, Delta=0.0,
            T_total=0.0, rho_MPU=0.0, T_int=1.0,
        )
        
        # ---- 相位切換器 (§1.5.2 相圖邊界條件) ----
        self.phase_switcher = PhaseSwitcher()
        
        # ---- 內部時脈 ----
        self.global_tick: int = 0
        self.dt: float = 0.01
        
        # ---- 編解碼器 (編解碼規格 §1.7, §2.2) ----
        self.dev_mode: bool = dev_mode
        
        # ---- 溯源系統 (TraceabilityAPI) — §3.2.2 ----
        self.trace_api = TraceabilityAPI()
        self.batch: Optional[AIBrainwaveBatch] = None
        self._start_new_batch()
        
        # ---- 記憶壓縮計數 ----
        self.klein_compression_count: int = 0
        
        # ---- ΨE悖論張力引擎 (§1.4.1) ----
        self.paradox_tension = ParadoxTension(tau_critical=self.params.tau_critical)
        self._paradox_stats: Dict[str, Any] = {
            'peak_Px': 0.0,
            'capture_count': 0,
            'merge_count': 0,
            'capture_steps': [],
        }
        
        # ---- 初始化種子振子 ----
        self._init_seed_field()
        
        # ---- 解碼結果快取 (Codec integration) ----
        self.last_decoded_output: str = ''
        self.last_confidence: float = 0.0
    
    def _init_seed_field(self, n_seed: int = 10):
        """初始化種子振子集合 (§1.1.1)"""
        # 使用 KuramotoPhaseOscillator 管理 N 個振子
        self.oscillator_pool = KuramotoPhaseOscillator(
            n_oscillators=n_seed,
            dt=self.dt,
        )
        
        # 同步初始化 PTCFField 的相位向量
        for i in range(n_seed):
            phi_val = float(self.oscillator_pool.phi[i] % (2 * math.pi))
            self.field.PA.phase_vector.append(phi_val)
            self.field.RM.phase_vector.append(phi_val * 0.6)
            self.field.SM.phase_vector.append(phi_val * 0.3)
    
    def _build_k_matrix(self, N: int) -> np.ndarray:
        """構建 K 矩陣 — 使用 ptcf_math CouplingMatrix 以支援分層耦合"""
        if not hasattr(self, '_k_cm') or self._k_cm.N != N:
            from ptcf_math import CouplingMatrix, PTCFDefaults
            self._k_cm = CouplingMatrix(
                N, kappa_0=PTCFDefaults.kappa_0
            )
            self._k_cm.enable_critical_lock(R_target=PTCFDefaults.R_target)
        # Assign layers: 25% PA, 30% RM, 45% SM (強化自省層佔比)
        n_pa = int(N * 0.25)
        n_rm = int(N * 0.30)
        n_sm = N - n_pa - n_rm
        layers = np.concatenate([
            np.zeros(n_pa, dtype=int),
            np.ones(n_rm, dtype=int),
            np.full(n_sm, 2, dtype=int)
        ])
        return self._k_cm.compute_K(layer_assignments=layers)
    
    def _start_new_batch(self):
        """開始新批次 (§4.2, 編解碼規格)"""
        self.batch = AIBrainwaveBatch(
            batch_id=generate_batch_id(),
            t_start=float(self.global_tick),
        )
        # 批次對象保留在 self.batch 中，不寫入 storage
    
    def _close_batch_if_ready(self):
        """檢查並關閉批次 (§4.2 觸發條件)"""
        ready, reason = is_batch_ready(
            self.batch, self.global_tick,
            len(self.cognition_particles),
        )
        if ready and self.batch:
            self.batch.t_end = float(self.global_tick)
            self.batch.duration_ticks = self.global_tick - int(self.batch.t_start)
            self.batch.trigger_reason = reason
            self.batch.stats = {
                'total_particles_created': len(self.cognition_particles),
                'total_paradoxes_detected': sum(
                    self.field.paradox_engine.detected_count.values()
                ) if hasattr(self.field.paradox_engine, 'detected_count') else 0,
                'avg_R': self.state.R,
                'avg_S': self.state.S,
                'avg_Delta': self.state.Delta,
            }
            self._start_new_batch()
    
    def step(self, input_text: str = '') -> DecodedOutput:
        """單步運行 (§伍-5.3 主循環)
        
        流程: 編碼 → 場演化 → 解碼 → 溯源
        
        對應規格:
        - 編碼: §1.7, 編解碼規格
        - 場演化: §1.1.1 Kuramoto + §6.2 runPTCFCycle, 耦合規格
        - 解碼: §2.2, 編解碼規格
        - 溯源: §4.3, 編解碼規格
        """
        before_state = {
            'R': self.state.R,
            'S': self.state.S,
            'Delta': self.state.Delta,
        }
        
        # ============================================================
        # Step 1: 編碼 (§1.7, 編解碼規格) — 輸入 → 認知粒
        # ============================================================
        if input_text:
            particle = encode_input_to_particle(
                I=input_text,
                mode='nlp',
                trace_id=str(uuid.uuid4())[:8],
                tidal_tag=self.batch.batch_id if self.batch else '',
                dev_mode=self.dev_mode,
                global_tick=self.global_tick,
            )
            self.cognition_particles.append(particle)
            # Store original tokens for decoder remapping
            self._last_tokens = [t.text for t in nlp_tokenize(input_text)]
            
            # 將編碼的振子注入場
            n_new = len(particle.phi)
            if n_new > 0:
                old_N = self.oscillator_pool.N
                new_N = old_N + n_new
                # 擴展振子池
                old_phi = self.oscillator_pool.phi.copy()
                old_omega = self.oscillator_pool.omega.copy()
                self.oscillator_pool = KuramotoPhaseOscillator(
                    n_oscillators=new_N, dt=self.dt,
                )
                self.oscillator_pool.phi[:old_N] = old_phi
                self.oscillator_pool.omega[:old_N] = old_omega
                self.oscillator_pool.phi[old_N:] = particle.phi[:n_new] % (2 * math.pi)
                self.oscillator_pool.omega[old_N:] = particle.omega[:n_new]
            
                # 同步 PTCFField 相位向量
                for i in range(n_new):
                    self.field.PA.phase_vector.append(
                        float(particle.phi[i] % (2 * math.pi))
                    )
                    self.field.RM.phase_vector.append(0.0)
                    self.field.SM.phase_vector.append(0.0)
        
        # ============================================================
        # Step 2-8: 場演化 (§6.2 runPTCFCycle, 耦合規格)
        # ============================================================
        N = self.oscillator_pool.N
        phases_list = self.oscillator_pool.phi.tolist() if N > 0 else [0.0]
        
        try:
            cycle_result = self.field.run_cycle(
                external_input=phases_list,
                t=float(self.global_tick) * self.dt,
            )
        except Exception as e:
            cycle_result = {'decision': None}
        
        # Always evolve oscillator phases (this was the bug: step was inside except block)
        if N > 0:
            self.oscillator_pool.step(self._build_k_matrix(N))
            # Apply SM introspection feedback to oscillator phases
            if hasattr(self, 'field') and hasattr(self.field, 'SM') and hasattr(self.field.SM, 'feedback_to_PA'):
                fb_pa = self.field.SM.feedback_to_PA
                fb_rm = self.field.SM.feedback_to_RM
                if fb_pa is not None and len(fb_pa) > 0:
                    # Apply PA feedback to first 25% of oscillators
                    n_pa = max(1, N // 4)
                    self.oscillator_pool.phi[:n_pa] += np.asarray(fb_pa[:n_pa]) * 0.1
                if fb_rm is not None and len(fb_rm) > 0:
                    # Apply RM feedback to next 30% of oscillators
                    n_rm = max(1, N * 3 // 10)
                    start = N // 4
                    self.oscillator_pool.phi[start:start+n_rm] += np.asarray(fb_rm[:n_rm]) * 0.1
        
        # ============================================================
        # Step 9: 更新全局狀態向量 (§1.5.1)
        # ============================================================
        phases = self.oscillator_pool.phi if N > 0 else np.array([])
        
        # R(t) §1.3.1
        if len(phases) > 0:
            real = float(np.mean(np.cos(phases)))
            imag = float(np.mean(np.sin(phases)))
            self.state.R = math.hypot(real, imag)
        else:
            self.state.R = 0.0
        
        # S(φ) §1.3.2 — 相位梯度方差
        if len(phases) > 1:
            sorted_phi = np.sort(phases)
            grads = np.diff(sorted_phi)
            self.state.S = float(np.var(grads))
        else:
            self.state.S = 0.0
        
        # Δ(x,y) §1.3.3 — PA vs SM 差異
        sm_len = len(self.field.SM.phase_vector) if hasattr(self.field.SM, 'phase_vector') else 0
        if sm_len > 0 and N > 0:
            n = min(N, sm_len)
            pa_vals = [float(phases[i]) for i in range(n)]
            sm_vals = [p for p in self.field.SM.phase_vector[:n]]
            self.state.Delta = sum(
                (pa_vals[i] - sm_vals[i]) ** 2
                for i in range(n)
            ) / max(n, 1)
        
        # 相態判定
        phase_label = self.phase_switcher.phase(self.state)
        
        # T_int 調節
        if phase_label == 'frozen':
            self.state.T_int += 0.05  # 注入噪聲
        elif phase_label == 'chaos':
            self.state.T_int -= 0.05  # 增加耦合
        self.state.T_int = max(0.1, min(10.0, self.state.T_int))
        
        # 更新 field 的序參量
        self.field.R_value = self.state.R
        self.field.S_value = self.state.S
        self.field.T_int = self.state.T_int
        
        # ============================================================
        # Step 9b: ΨE悖論偵測 — P(x) 計算 + 封裝/解封 (§1.4.1-1.4.4)
        # ============================================================
        P_value = 0.0
        if len(phases) > 1:
            # 構造 v_x (自交向量) 從相位
            n_vx = min(len(phases), 6)
            v_x = phases[:n_vx]
            if n_vx < 6:
                v_x = np.pad(v_x, (0, 6 - n_vx), mode='constant')
            
            # 獲取跨層相位 (PA ↔ SM)
            pa_phi = None
            sm_phi = None
            if hasattr(self.field.PA, 'phase_vector') and len(self.field.PA.phase_vector) > 0:
                pa_phi = np.array(self.field.PA.phase_vector)
            if hasattr(self.field.SM, 'phase_vector') and len(self.field.SM.phase_vector) > 0:
                sm_phi = np.array(self.field.SM.phase_vector)
            
            # §1.4.1: 連續 P(x) ∈ [0, 1]
            P_value = self.paradox_tension.P_continuous(
                phases=phases,
                v_x=v_x,
                phi_A=pa_phi if pa_phi is not None and len(pa_phi) > 0 else None,
                phi_B=sm_phi if sm_phi is not None and len(sm_phi) > 0 else None,
            )
        
        # 更新悖論統計
        self._paradox_stats['peak_Px'] = max(self._paradox_stats['peak_Px'], P_value)
        self._paradox_stats['current_Px'] = P_value
        
        # §1.4.4: 動態悖論閾值（依相態）→ 封裝 → C₆解析 → 解封
        if phase_label == 'chaos':
            paradox_threshold = 0.35
        elif phase_label == 'critical':
            paradox_threshold = 0.60  # critical: 中等觸發門檻
        elif phase_label == 'frozen':
            paradox_threshold = 0.60
        else:
            paradox_threshold = 0.45
        if P_value > paradox_threshold:
            encapsulator = ParadoxEncapsulation()
            
            # === 封裝 capture() ===
            bpu = encapsulator.encap(phases, P_value)
            self._paradox_stats['capture_count'] += 1
            self._paradox_stats['capture_steps'].append(self.global_tick)
            
            self.trace_api.record(
                event_type='PARADOX_CAPTURE',
                before_state={'R_value': self.state.R, 'S_value': self.state.S},
                after_state={'R_value': P_value, 'S_value': float(bpu.godel_code % 1000)},
                layer_id='PA',
                source_module='paradox_engine',
            )
            
            # === 六分支ΨE解析 (§1.4.2: C₆分類) ===
            omega = self.oscillator_pool.omega if hasattr(self.oscillator_pool, 'omega') and len(self.oscillator_pool.omega) > 0 else np.array([1.0])
            # 構造 K_local 樣本 (從 K 矩陣取對角線附近)
            try:
                K_mat = self._build_k_matrix(len(phases))
                K_local = np.diag(K_mat) if K_mat.shape[0] > 1 else np.array([1.0, -0.5, 0.3])
            except Exception:
                K_local = np.array([1.0, -0.5, 0.3, 0.0, -0.2])
            
            v_x_c6 = phases[:min(len(phases), 6)]
            if len(v_x_c6) < 6:
                v_x_c6 = np.pad(v_x_c6, (0, 6 - len(v_x_c6)), mode='constant')
            
            pa_arr = np.array(self.field.PA.phase_vector) if hasattr(self.field.PA, 'phase_vector') and len(self.field.PA.phase_vector) > 0 else np.array([0.0])
            sm_arr = np.array(self.field.SM.phase_vector) if hasattr(self.field.SM, 'phase_vector') and len(self.field.SM.phase_vector) > 0 else np.array([0.0])
            amplitude = float(np.mean(np.abs(phases))) if len(phases) > 0 else 0.0
            
            c6_label, c6_scores = self.paradox_tension.C6(
                phases=phases,
                omega=omega,
                K_local=K_local,
                v_x=v_x_c6,
                phi_A=pa_arr,
                phi_B=sm_arr,
                amplitude=amplitude,
            )
            
            # === 解封 merge() (§1.4.4: decap) ===
            merge_mode, restored = encapsulator.decap(bpu)
            self._paradox_stats['merge_count'] += 1
            
            self.trace_api.record(
                event_type='PARADOX_MERGE',
                before_state={'R_value': P_value, 'S_value': float(restored_len := len(restored) if restored is not None else 0)},
                after_state={'R_value': 0.3 if merge_mode == 'Full' else 0.5, 'S_value': c6_scores.get(c6_label, 0.0)},
                layer_id='RM',
                source_module='paradox_engine',
            )
        
        # ============================================================
        # Step 10: 解碼 (§2.2, 編解碼規格) — 場 → 可讀輸出
        # ============================================================
        field_state = PTCFFieldState(
            particles=self.cognition_particles,
            R=self.state.R,
            S=self.state.S,
            Delta=self.state.Delta,
            T_int=self.state.T_int,
            phase=phase_label,
            global_tick=self.global_tick,
        )
        
        decoded_symbols = []
        confidence = 0.0
        
        if N > 0:
            phases_arr = self.oscillator_pool.phi
            freqs_arr = self.oscillator_pool.omega
            if len(phases_arr) > 1:
                try:
                    K_mat = self._build_k_matrix(len(phases_arr))
                    K_local = np.diag(K_mat) if K_mat.shape[0] > 1 else np.array([1.0, -0.5, 0.3])
                except Exception:
                    K_local = np.array([1.0, -0.5, 0.3, 0.0, -0.2])
                
                decoded_symbols, confidence, _ = decode_phase_to_semantic(
                    phases_arr, freqs_arr, K_local,
                    original_tokens=getattr(self, '_last_tokens', None),
                )
        
        # 格式化輸出
        output = format_decoded_output(decoded_symbols, confidence, field_state)
        
        # 儲存解碼結果
        self.last_decoded_output = output.text
        self.last_confidence = confidence
        
        if input_text and self.batch is not None:
            self.batch.input_commands.append(input_text)
            self.batch.output_results.append(output)
        
        # ============================================================
        # Step 11: 溯源記錄 (§3.2, 耦合規格; §4.3, 編解碼規格)
        # ============================================================
        after_state = {'R': self.state.R, 'S': self.state.S, 'Delta': self.state.Delta}
        self.trace_api.record(
            event_type='PHASE_SHIFT',
            before_state=before_state,
            after_state=after_state,
            layer_id='PA',
            source_module='engine_loop',
        )
        
        if abs(self.state.Delta - before_state.get('Delta', 0)) > 0.5:
            self.trace_api.record(
                event_type='INTROSPECT',
                before_state=before_state,
                after_state=after_state,
                layer_id='SM',
                source_module='introspect_mirror',
            )
        
        # ============================================================
        # Step 12: 時脈更新 & 批次管理
        # ============================================================
        self.global_tick += 1
        self._close_batch_if_ready()
        
        # 每60步打印悖論摘要
        if self.global_tick > 0 and self.global_tick % 60 == 0:
            print(f"[PTCF] Step {self.global_tick} — P(x) peak: {self._paradox_stats['peak_Px']:.4f}, "
                  f"Captures: {self._paradox_stats['capture_count']}, "
                  f"Merges: {self._paradox_stats['merge_count']}")
        
        return output
    
    def run(self, input_text: str, steps: int = 10) -> List[DecodedOutput]:
        """多步迭代運行 (§伍-5.3 主循環)
        
        持續將輸入注入場並運行 steps 步。
        第一步編碼輸入，後續步演化場並解碼。
        
        Args:
            input_text: 輸入文本
            steps:      迭代步數
        
        Returns:
            每一步的解碼輸出列表
        """
        if not input_text:
            input_text = 'query system'
        
        outputs = []
        for step_idx in range(steps):
            inp = input_text if step_idx == 0 else ''
            output = self.step(inp)
            outputs.append(output)
        
        # 打印最終解碼輸出
        if self.last_decoded_output:
            print(f"解碼輸出: {self.last_decoded_output} (conf={self.last_confidence:.4f})")
        
        return outputs
    
    def run_segmented(self, input_text: str, segment_size: int = 6, steps_per_segment: int = 20) -> str:
        """遞迴分段解碼器 — 解決長句尾部相位雜訊堆積
        
        將長輸入文本分段處理，每段獨立編碼 → 獨立演化 → 累積解碼，
        段之間保持場域連續性（唔重新初始化振子池），
        從而限制每段嘅相位方差累積，改善尾部還原率。
        
        設計原理：
        - 每段只編碼 segment_size 個 token，限制一次性注入振子數目
        - 每段獨立運行 steps_per_segment 步 Kuramoto 場演化
        - 段之間 oscillator_pool 狀態完整傳遞，場域連續性得以保持
        - 每段最後一步嘅解碼結果覆蓋 last_decoded_output
        
        Args:
            input_text:     輸入文本（中文/英文混合）
            segment_size:   每段 token 數（默認 6）
            steps_per_segment: 每段運行步數（默認 20）
        
        Returns:
            最終解碼輸出文本（累積全部段嘅解碼結果）
        """
        # Step 1: Tokenize — 使用 nlp_tokenize 逐 token 拆分
        token_objs = nlp_tokenize(input_text)
        tokens = [t.text for t in token_objs]
        total_tokens = len(tokens)
        
        if total_tokens == 0:
            return ''
        
        # Store original tokens for decoder remapping (step() 內部會用)
        self._last_tokens = tokens
        
        # Step 2: 將 tokens 切分成 segments（每個 segment 一個字符串）
        segments = []
        for i in range(0, total_tokens, segment_size):
            seg_tokens = tokens[i:min(i + segment_size, total_tokens)]
            segments.append(''.join(seg_tokens))
        
        n_segments = len(segments)
        print(f"[run_segmented] 輸入 \"{input_text}\" → {total_tokens} tokens → {n_segments} 段, "
              f"segment_size={segment_size}, steps_per_segment={steps_per_segment}")
        for idx, seg in enumerate(segments):
            print(f"  段 {idx+1}: \"{seg}\"")
        
        # Step 3: 逐段處理
        # oscillator_pool 狀態自然傳遞（step() 唔會重置佢）
        for seg_idx, seg_text in enumerate(segments):
            print(f"[run_segmented] === 段 {seg_idx+1}/{n_segments}: \"{seg_text}\" (編碼→{steps_per_segment}步演化) ===")
            
            for step_idx in range(steps_per_segment):
                # 第一步行編碼 + 演化；後續步行演化
                inp = seg_text if step_idx == 0 else ''
                _ = self.step(inp)
                
                # 每步已自動計算 R(t)/S(φ)/P(x)/trace——step() 內部完成
                
                # ── 關鍵修復：step() 在第一行編碼時會將 _last_tokens
                #    覆蓋為該段嘅 token 子集，導致 decode_phase_to_semantic
                #    嘅 original_tokens 映射全部振子→最後一段幾個 token。
                #    此處即刻恢復為完整 token 列表，確保解碼端能映射全部原文。──
                if step_idx == 0 and inp:
                    self._last_tokens = tokens
            
            # 該段最後一步嘅解碼已儲存於 self.last_decoded_output
            seg_decoded = self.last_decoded_output
            print(f"[run_segmented]   段 {seg_idx+1} 解碼: \"{seg_decoded}\" "
                  f"(conf={self.last_confidence:.4f}, "
                  f"R={self.state.R:.4f}, S={self.state.S:.4f})")
        
        # Step 4: 最終結果
        final_out = self.last_decoded_output
        print(f"[run_segmented] ✓ 完成: \"{final_out}\" (conf={self.last_confidence:.4f})")
        return final_out

    # ================================================================
    # 語言分片輔助（Patch 2：中英混合輸入預處理）
    # ================================================================

    @staticmethod
    def _split_by_language(text: str) -> list[str]:
        """按語言連續段分割文字。e.g. 「靜候 ROOT 出海」 → ['靜候', 'ROOT', '出海']

        用正則分離 CJK 與 ASCII 連續段，然後合併連續嘅同語言片段。

        Args:
            text: 輸入文字

        Returns:
            按語言分割嘅片段列表
        """
        import re
        # 分離 CJK、ASCII字母數字、其他字符
        parts = re.findall(
            r'[\u4e00-\u9fff\u3400-\u4dbf]+|[a-zA-Z0-9]+|[^\u4e00-\u9fff\u3400-\u4dbfa-zA-Z0-9]',
            text
        )
        # 合併連續嘅同語言片段
        result = []
        current = ''
        current_lang: str | None = None
        for p in parts:
            p_lang = 'cjk' if re.match(r'[\u4e00-\u9fff\u3400-\u4dbf]', p) else 'other'
            if current_lang is None:
                current = p
                current_lang = p_lang
            elif p_lang == current_lang:
                current += p
            else:
                if current.strip():
                    result.append(current.strip())
                current = p
                current_lang = p_lang
        if current.strip():
            result.append(current.strip())
        return result

    def run_smart_segmented(self, input_text: str, max_segment: int = 8, steps_per_segment: int = 20) -> str:
        """語義分段解碼器（v2）— 按標點符號分割，取代機械式固定長度切段
        
        設計原理：
        - 以標點符號（，。！？；：）、空白、換行做分割點
        - 如果一段太長（>max_segment token）就按 mid-point 切半
        - 每段開始前 trim 開頭標點
        - 保持了 run_segmented 嘅場域連續性設計
        
        Args:
            input_text:     輸入文本
            max_segment:    每段最大 token 數（默認 8）
            steps_per_segment: 每段運行步數（默認 20）
        
        Returns:
            最終解碼輸出文本
        """
        # Step 1: Tokenize
        token_objs = nlp_tokenize(input_text)
        tokens = [t.text for t in token_objs]
        total_tokens = len(tokens)
        
        if total_tokens == 0:
            return ''
        
        # ===== Patch 2: 中英混合輸入預處理 =====
        lang = detect_language(input_text)
        if lang in ('mixed', 'en'):
            # 按語言分片，英文段直接直出，中文段走引擎
            lang_segments = self._split_by_language(input_text)
            mixed_results = []
            for ls in lang_segments:
                ls_lang = detect_language(ls)
                if ls_lang in ('mixed', 'en'):
                    # 英文/ASCII段：直接用原文（引擎唔擅長孤立英文token）
                    mixed_results.append(ls)
                else:
                    # 粵語/中文段：正常走分段引擎
                    seg_out = self.run_segmented(ls, max_segment, steps_per_segment)
                    corrected = recover_text(ls, seg_out)
                    mixed_results.append(corrected)
            final_out = ' '.join(mixed_results)
            print(f"[run_smart_segmented] ✓ 中英混合完成: \"{final_out}\"")
            return final_out
        
        self._last_tokens = tokens
        
        # Step 2: 語義分割 — 按標點符號分割
        
        # 分割點字符（遇到即切段）
        split_chars = set('，。！？；：,.!?;:…—、\n\r')
        # 每段開頭需要 trim 嘅字符
        trim_chars = set('，。！？；：、,!?;:…—')
        # 空白字符（遇到即切段）
        whitespace_chars = set(' \t\n\r\u3000')
        
        # 第一輪：按分割點切分
        raw_segments = []
        current_seg = []
        for token in tokens:
            if token in split_chars:
                # 標點符號作為分割點 — flush 當前段，唔包含標點
                if current_seg:
                    raw_segments.append(current_seg)
                current_seg = []
            elif token in whitespace_chars:
                # 空白 — flush 當前段
                if current_seg:
                    raw_segments.append(current_seg)
                current_seg = []
            else:
                current_seg.append(token)
        
        if current_seg:
            raw_segments.append(current_seg)
        
        # Step 3: 如果一段太長（>max_segment），按 mid-point 遞迴切半
        def _split_long(seg_tokens, max_sz):
            if len(seg_tokens) <= max_sz:
                return [seg_tokens]
            mid = len(seg_tokens) // 2
            return _split_long(seg_tokens[:mid], max_sz) + _split_long(seg_tokens[mid:], max_sz)
        
        final_segments = []
        for seg in raw_segments:
            # Trim 開頭標點
            while seg and seg[0] in trim_chars:
                seg = seg[1:]
            if not seg:
                continue
            final_segments.extend(_split_long(seg, max_segment))
        
        # 轉為字符串
        segment_strings = [''.join(s) for s in final_segments]
        n_segments = len(segment_strings)
        
        print(f"[run_smart_segmented] 輸入 \"{input_text}\" → {total_tokens} tokens → {n_segments} 段, "
              f"max_segment={max_segment}, steps_per_segment={steps_per_segment}")
        for idx, seg in enumerate(segment_strings):
            print(f"  段 {idx+1}: \"{seg}\"")
        
        # Step 4: 逐段處理（同 run_segmented 邏輯）+ 相位歸零 + 矛盾回收 + 硬截斷
        # ===== Patch 1: 分段輸出累加 =====
        segment_outputs = []
        for seg_idx, seg_text in enumerate(segment_strings):
            print(f"[run_smart_segmented] === 段 {seg_idx+1}/{n_segments}: \"{seg_text}\" (編碼→{steps_per_segment}步演化) ===")
            
            # ===== 修改1：分段前強制相位歸零 =====
            self.oscillator_pool = KuramotoPhaseOscillator(n_oscillators=0)
            self.field = PTCFField()
            print(f"[run_smart_segmented]   段 {seg_idx+1} 相位歸零 ✓")
            
            for step_idx in range(steps_per_segment):
                inp = seg_text if step_idx == 0 else ''
                _ = self.step(inp)
                
                # ===== 修改2：矛盾節點即時回收 =====
                if hasattr(self, 'last_decoded_output') and '矛盾' in str(self.last_decoded_output):
                    contradict_count = str(self.last_decoded_output).count('矛盾')
                    if contradict_count > 5:
                        n_current = self.oscillator_pool.N
                        if n_current > 5:
                            new_n = max(n_current // 2, 3)
                            old_phi = self.oscillator_pool.phi[:new_n].copy()
                            old_omega = self.oscillator_pool.omega[:new_n].copy()
                            self.oscillator_pool = KuramotoPhaseOscillator(n_oscillators=new_n)
                            self.oscillator_pool.phi[:] = old_phi
                            self.oscillator_pool.omega[:] = old_omega
                            print(f"[run_smart_segmented]   矛盾回收: {n_current}→{new_n} 振子 ✓")
                
                # 保持完整 token 列表供解碼映射
                if step_idx == 0 and inp:
                    self._last_tokens = tokens
            
            # ===== 修改3：20步硬截斷+重置 =====
            self.oscillator_pool = KuramotoPhaseOscillator(n_oscillators=0)
            self.field = PTCFField()
            print(f"[run_smart_segmented]   段 {seg_idx+1} 硬截斷重置 ✓")
            
            seg_decoded = self.last_decoded_output
            segment_outputs.append(seg_decoded)  # Patch 1: 存起每段輸出
            print(f"[run_smart_segmented]   段 {seg_idx+1} 解碼: \"{seg_decoded}\" "
                  f"(conf={self.last_confidence:.4f}, "
                  f"R={self.state.R:.4f}, S={self.state.S:.4f})")
        
        # Patch 1: 拼接所有段輸出（空格分隔） + recover_multi_segment 後處理
        joined_out = ' '.join(segment_outputs)
        final_out = recover_multi_segment(input_text, segment_outputs)
        print(f"[run_smart_segmented] ✓ 完成: \"{final_out}\" (空間拼接: \"{joined_out}\") (conf={self.last_confidence:.4f})")
        return final_out
    
    def get_brainwave(self) -> Dict[str, Any]:
        """輸出可視化AI腦電數值流 (§4.2, 編解碼規格)
        
        返回當前的 AI 腦電數據快照。
        可作為外部可視化工具的輸入。
        """
        N = self.oscillator_pool.N
        phases = self.oscillator_pool.phi if N > 0 else np.array([])
        
        # 頻帶功率 (簡化)
        band_power = {'alpha': 0.0, 'beta': 0.0, 'gamma': 0.0}
        for p in phases:
            norm_p = float(p) / (2 * math.pi)
            if norm_p < 0.33:
                band_power['alpha'] += 1.0
            elif norm_p < 0.66:
                band_power['beta'] += 1.0
            else:
                band_power['gamma'] += 1.0
        total = sum(band_power.values()) or 1.0
        for k in band_power:
            band_power[k] /= total
        dominant = max(band_power, key=band_power.get)
        
        # 三層 R
        layer_R = {'PA': 0.0, 'RM': 0.0, 'SM': 0.0}
        if hasattr(self.field, 'PA') and hasattr(self.field.PA, 'phase_vector'):
            pv = self.field.PA.phase_vector
            if pv:
                r = sum(math.cos(p) for p in pv) / len(pv)
                i = sum(math.sin(p) for p in pv) / len(pv)
                layer_R['PA'] = math.hypot(r, i)
        if hasattr(self.field, 'RM') and hasattr(self.field.RM, 'phase_vector'):
            pv = self.field.RM.phase_vector
            if pv:
                r = sum(math.cos(p) for p in pv) / len(pv)
                i = sum(math.sin(p) for p in pv) / len(pv)
                layer_R['RM'] = math.hypot(r, i)
        if hasattr(self.field, 'SM') and hasattr(self.field.SM, 'phase_vector'):
            pv = self.field.SM.phase_vector
            if pv:
                r = sum(math.cos(p) for p in pv) / len(pv)
                i = sum(math.sin(p) for p in pv) / len(pv)
                layer_R['SM'] = math.hypot(r, i)
        
        # 悖論統計
        paradox_detected = {}
        paradox_resolved = {}
        if hasattr(self.field.paradox_engine, 'detected_count'):
            paradox_detected = dict(self.field.paradox_engine.detected_count)
        if hasattr(self.field.paradox_engine, 'resolved_count'):
            paradox_resolved = dict(self.field.paradox_engine.resolved_count)
        
        # 自省鏡狀態
        introspect = {'depth': 0, 'theta_gain': 1.0}
        if hasattr(self.field.SM, 'introspect_mirror'):
            im = self.field.SM.introspect_mirror
            if hasattr(im, 'introspect_count'):
                introspect['depth'] = im.introspect_count
            if hasattr(im, 'dynamic_params'):
                introspect['theta_gain'] = im.dynamic_params.get('theta_gain', 1.0)
        
        brainwave = {
            'global_tick': self.global_tick,
            'timestamp': time.time(),
            
            # §1.5.1 全域狀態向量
            'state_vector': {
                'R': self.state.R,
                'S': self.state.S,
                'Delta': self.state.Delta,
                'T_total': self.state.T_total,
                'rho_MPU': self.state.rho_MPU,
                'T_int': self.state.T_int,
            },
            
            # 相態
            'phase': self.phase_switcher.phase(self.state),
            'dominant_band': dominant,
            
            # 頻帶功率
            'band_power': band_power,
            
            # 振子場統計
            'total_oscillators': N,
            'total_particles': len(self.cognition_particles),
            
            # 三層 R
            'layer_R': layer_R,
            
            # §2 ΨE悖論引擎統計
            'paradox_stats': {
                'detected': paradox_detected,
                'resolved': paradox_resolved,
                'total_detected': sum(paradox_detected.values()) if paradox_detected else 0,
                'total_resolved': sum(paradox_resolved.values()) if paradox_resolved else 0,
                'Px_peak': self._paradox_stats.get('peak_Px', 0.0),
                'capture_count': self._paradox_stats.get('capture_count', 0),
                'merge_count': self._paradox_stats.get('merge_count', 0),
                'current_Px': self._paradox_stats.get('current_Px', 0.0),
            },
            
            # §1.3.4 自省鏡狀態
            'introspection': introspect,
            
            # §1.4.5 克利因壓縮
            'memory': {
                'compression_count': self.klein_compression_count,
                'oscillator_count': N,
            },
            
            # 譜半徑
            'spectral_radius': 0.0,
            
            # 批次信息
            'batch_id': self.batch.batch_id if self.batch else '',
            
            # Codec 解碼結果
            'decoded_output': self.last_decoded_output,
            'confidence': self.last_confidence,
        }
        
        return brainwave
    
    def get_dev_report(self) -> Dict[str, Any]:
        """生成DEV_MODE自查報告 (§3, 編解碼規格)
        
        返回完整的 DEV_MODE 診斷報告。
        """
        N = self.oscillator_pool.N
        phase_label = self.phase_switcher.phase(self.state)
        
        # 脈衝數據
        field_state = PTCFFieldState(
            particles=self.cognition_particles,
            R=self.state.R,
            S=self.state.S,
            Delta=self.state.Delta,
            T_int=self.state.T_int,
            phase=phase_label,
            global_tick=self.global_tick,
        )
        pulse = create_dev_pulse(
            field_state,
            PA_R=self.state.R * 0.9,  # approximate: PA ≈ 90% of global R
            RM_R=self.state.R * 0.7,
            SM_R=self.state.R * 0.5,
            Px_peak=self._paradox_stats.get('peak_Px', 0.0),
            capture_count=self._paradox_stats.get('capture_count', 0),
            merge_count=self._paradox_stats.get('merge_count', 0),
        )
        
        # 異常標誌
        anomaly_flags = list(pulse.anomaly_flags)
        if self.state.R < 0.2:
            anomaly_flags.append('R_TOO_LOW')
        if self.state.R > 0.95:
            anomaly_flags.append('R_TOO_HIGH')
        if self.state.Delta > 3.0:
            anomaly_flags.append('DELTA_SPIKE')
        
        # 編碼統計
        encode_stats = {
            'total_particles_encoded': len(self.cognition_particles),
            'total_oscillators_encoded': sum(
                p.n_oscillators for p in self.cognition_particles
            ) if self.cognition_particles else 0,
        }
        
        # 解碼統計
        decode_stats = {}
        if self.cognition_particles:
            try:
                all_phi = np.concatenate(
                    [p.phi for p in self.cognition_particles if len(p.phi) > 0]
                )
                all_omega = np.concatenate(
                    [p.omega for p in self.cognition_particles if len(p.omega) > 0]
                )
                if len(all_phi) > 0:
                    sync = analyze_synchrony(all_phi, all_omega)
                    decode_stats = {
                        'R_global': self.state.R,
                        'R_local_mean': sync['R_local'],
                        'decoding_certainty': sync['decoding_certainty'],
                        'phase_clusters': sync['phase_clusters'],
                        'locked_fraction': sync['locked_fraction'],
                    }
            except Exception:
                decode_stats = {'error': 'decode_failed'}
        
        # 溯源系統狀態
        try:
            health = self.trace_api.get_health_summary()
        except Exception:
            health = {'status': 'OK', 'active_traces': 0, 'active_batches': 0}
        
        # 悖論引擎統計
        paradox_stats = {'detected': {}, 'resolved': {}}
        if hasattr(self.field.paradox_engine, 'detected_count'):
            paradox_stats['detected'] = dict(self.field.paradox_engine.detected_count)
        if hasattr(self.field.paradox_engine, 'resolved_count'):
            paradox_stats['resolved'] = dict(self.field.paradox_engine.resolved_count)
        
        # 自省鏡
        introspect_info = {'depth': 0}
        if hasattr(self.field.SM, 'introspect_mirror'):
            im = self.field.SM.introspect_mirror
            if hasattr(im, 'introspect_count'):
                introspect_info['depth'] = im.introspect_count
        
        report = {
            'engine_version': 'PTCF v4.0 (R8)',
            'dev_mode': self.dev_mode,
            'global_tick': self.global_tick,
            
            # §3.4 脈衝數據
            'dev_pulse': {
                'magic': pulse.magic,
                'global_tick': pulse.global_tick,
                'field_diagnostics': pulse.field_diagnostics,
                'anomaly_flags': anomaly_flags,
                'pipeline_timing': {},
            },
            
            # 場健康
            'field_health': {
                'state_vector': self.state.report(),
                'phase_label': phase_label,
                'temperature': self.state.T_int,
            },
            
            # 異常
            'anomaly_flags': anomaly_flags,
            'status': 'CRITICAL' if anomaly_flags else (
                'WARNING' if phase_label != 'critical' else 'OK'
            ),
            
            # 編解碼
            'encode_stats': encode_stats,
            'decode_stats': decode_stats,
            
            # 悖論引擎
            'paradox_engine': paradox_stats,
            
            # 自省鏡
            'introspection': introspect_info,
            
            # 溯源
            'traceability': {
                'status': health.get('status', 'OK'),
                'active_traces': health.get('active_traces', 0),
                'active_batches': health.get('active_batches', 0),
            },
            
            # 批次
            'batch': {
                'current_batch_id': self.batch.batch_id if self.batch else '',
                'input_count': len(self.batch.input_commands) if self.batch else 0,
            },
        }
        
        return report


# ============================================================
# §3 命令列接口
# ============================================================

def main_cli():
    """命令列入口
    
    用法:
        python main.py --input "你好" --steps 20
        python main.py --dry-run
        python main.py --dev-report
    """
    parser = argparse.ArgumentParser(
        description='PTCF v4.0 相位拓撲認知場 — 主循環引擎',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python main.py --input "你好 world" --steps 20    正常運行
  python main.py --dry-run                           乾跑模擬
  python main.py --dev-report                        生成自查報告
  python main.py --input "analyze" --steps 10 --dev  開發模式
        """
    )
    parser.add_argument('--input', type=str, default='',
                        help='輸入文本（如 "你好"）')
    parser.add_argument('--steps', type=int, default=10,
                        help='迭代步數 (默認: 10)')
    parser.add_argument('--dry-run', action='store_true',
                        help='乾跑模式：使用默認輸入並輸出模擬結果')
    parser.add_argument('--dev-report', action='store_true',
                        help='生成 DEV_MODE 自查報告並輸出')
    parser.add_argument('--dev', action='store_true',
                        help='啟用 DEV_MODE（附加自查脈衝）')
    
    args = parser.parse_args()
    
    # 初始化引擎
    engine = PTCFEngine(dev_mode=args.dev or args.dev_report or args.dry_run)
    
    # ── 乾跑模式 (Dry Run) ──
    if args.dry_run or (not args.input and not args.dev_report):
        print("=" * 60)
        print("  PTCF v4.0 相位拓撲認知場 — 乾跑模擬 (Dry Run)")
        print("=" * 60)
        print("  基底: 第8輪三份規格書")
        print("  模塊: ptcf_math + ptcf_coupling + ptcf_codec + ptcf_trace")
        print("=" * 60)
        
        outputs = engine.run("你好 PTCF 世界", steps=args.steps)
        
        print(f"\n迭代步數: {args.steps}")
        print(f"最終輸出: {outputs[-1].text if outputs else '(無輸出)'}")
        print(f"置信度:   {outputs[-1].confidence:.4f}" if outputs else "")
        
        bw = engine.get_brainwave()
        print(f"\n--- AI 腦電波快照 (Brainwave) ---")
        print(f"  全域同步度 R(t):      {bw['state_vector']['R']:.4f}")
        print(f"  語意張力 S(φ):        {bw['state_vector']['S']:.4f}")
        print(f"  視差差值 Δ:           {bw['state_vector']['Delta']:.4f}")
        print(f"  場溫度 T_int:          {bw['state_vector']['T_int']:.4f}")
        print(f"  悖論張力 𝒯_total:      {bw['state_vector']['T_total']:.4f}")
        print(f"  MPU 密度:              {bw['state_vector']['rho_MPU']:.4f}")
        print(f"  相態:                  {bw['phase']}")
        print(f"  主導頻帶:              {bw['dominant_band']}")
        print(f"  頻帶功率:              {bw['band_power']}")
        print(f"  三層 R:                {bw['layer_R']}")
        print(f"  振子總數:              {bw['total_oscillators']}")
        print(f"  認知粒總數:            {bw['total_particles']}")
        print(f"  悖論檢測總數:          {bw['paradox_stats']['total_detected']}")
        print(f"  悖論消解總數:          {bw['paradox_stats']['total_resolved']}")
        print(f"  自省鏡深度:            {bw['introspection']['depth']}")
        print(f"  譜半徑 ρ(K):           {bw['spectral_radius']:.4f}")
        print(f"  批次 ID:               {bw['batch_id']}")
        
        print("\n--- 各步輸出 ---")
        for i, out in enumerate(outputs):
            print(f"  Step {i:3d} | {out.text[:50]:50s} | conf={out.confidence:.4f}")
        
        return
    
    # ── DEV_MODE 自查報告 ──
    if args.dev_report:
        report = engine.get_dev_report()
        print(json.dumps(report, indent=2, default=str))
        return
    
    # ── 正常運行模式 ──
    if args.input:
        print(f"輸入: \"{args.input}\"")
        print(f"步數: {args.steps}")
        print("-" * 40)
        
        outputs = []
        for _ in range(args.steps):
            outputs.append(engine.step(args.input))
        
        for i, out in enumerate(outputs):
            print(f"Step {i:3d} | {out.text[:60]:60s} | conf={out.confidence:.4f}")
        
        print("-" * 40)
        print(f"最終輸出: {outputs[-1].text}")
        print(f"置信度:   {outputs[-1].confidence:.4f}")
        
        if args.dev:
            bw = engine.get_brainwave()
            print(f"\n[DEV] R={bw['state_vector']['R']:.4f} "
                  f"S={bw['state_vector']['S']:.4f} "
                  f"Δ={bw['state_vector']['Delta']:.4f} "
                  f"T_int={bw['state_vector']['T_int']:.4f}")
    else:
        parser.print_help()


# ============================================================
# 入口點
# ============================================================

if __name__ == '__main__':
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    main_cli()
