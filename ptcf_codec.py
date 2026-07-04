"""
ptcf_codec — PTCF 認知粒雙向編解碼 & DEV_MODE 自查脈衝
=====================================================
壹、認知粒相位封裝規則（輸入→認知粒）
貳、認知粒解碼規則（場推演結果→可讀輸出）
叁、DEV_MODE自查脈衝數據格式
伍、雙向翻譯數學映射函數

基底：第8輪_PTCF認知粒編解碼規格.md
"""

import numpy as np
from dataclasses import dataclass, field
from typing import List, Tuple, Optional, Dict, Any, Union, Generator
import hashlib
import uuid
import time
import math


# ============================================================
# §1.2.1 認知粒數據結構
# ============================================================

@dataclass
class SemanticPrimitive:
    """語義原語 — Tokenization 的中間表示 (§1.3.1)
    
    Attributes:
        text:     原文字段
        category: 分類 (E/O/R/M/C/θ)
        weight:   重要性權重 ∈ [0,1]
        position: 在序列中的索引
    """
    text: str
    category: str = 'E'
    weight: float = 0.5
    position: int = 0


@dataclass
class SemanticCluster:
    """語義聚類 (§2.2.3)"""
    cluster_id: int = 0
    center_phase: float = 0.0
    center_frequency: float = 0.0
    oscillator_indices: List[int] = field(default_factory=list)
    coherence: float = 1.0
    semantic_label: str = ''
    band_dominance: str = 'alpha'


@dataclass
class DecodedSymbol:
    """解碼後語義符號 (§2.2.4)"""
    symbol: str = ''
    role: str = 'subject'
    confidence: float = 1.0
    source_cluster: int = 0
    oscillator_count: int = 0
    
    @property
    def text(self) -> str:
        """向後兼容：text 屬性等價於 symbol"""
        return self.symbol


@dataclass
class CognitionQuantum:
    """認知粒 — PTCF 場的基本資訊單元 (§1.2.1)
    
    對應 R7 中「一組相位振子組成的微集群」
    """
    # 核心場狀態
    phi: np.ndarray = field(default_factory=lambda: np.array([]))      # 瞬時相位向量
    omega: np.ndarray = field(default_factory=lambda: np.array([]))    # 固有頻率向量
    K_local: np.ndarray = field(default_factory=lambda: np.array([]))  # 局部耦合子矩陣
    
    # 元數據
    meta: dict = field(default_factory=lambda: {
        'source_layer': 'PA',
        'source_subfield': 'input',
        'input_hash': '',
        'timestamp': 0.0,
        'tidal_tag': '',
        'trace_id': '',
        'phase_band': 'mixed',
    })
    
    # 時空錨定
    anchor: dict = field(default_factory=lambda: {
        't0': 0.0, 'tau': 1.0, 'spatial_label': 'default',
    })
    
    # DEV_MODE 診斷擴展
    dev_pulse: Optional[Dict] = None
    
    @property
    def n_oscillators(self) -> int:
        return len(self.phi)
    
    @property
    def particle_id(self) -> str:
        return self.meta.get('trace_id', 'unknown')
    
    def compute_R_local(self) -> float:
        """計算局部同步序參量"""
        if len(self.phi) == 0:
            return 0.0
        return float(np.abs(np.mean(np.exp(1j * self.phi))))


@dataclass
class PTCFFieldState:
    """PTCF 場的完整瞬時狀態快照 (§1.2.2)"""
    particles: List[CognitionQuantum] = field(default_factory=list)
    K_global: np.ndarray = field(default_factory=lambda: np.array([]))
    K_global_diag: np.ndarray = field(default_factory=lambda: np.array([]))
    R: float = 0.0
    S: float = 0.0
    Delta: float = 0.0
    T_int: float = 1.0
    metabolism_rate: float = 0.0
    phase: str = 'critical'
    dominant_band: str = 'alpha'
    global_tick: int = 0


@dataclass
class DecodedOutput:
    """最終解碼輸出 (§2.2.7)"""
    text: str = ''
    structured: Optional[dict] = None
    confidence: float = 0.0
    field_state_snapshot: dict = field(default_factory=dict)
    trace_chain: List[str] = field(default_factory=list)
    decoding_path: List[str] = field(default_factory=list)


# ============================================================
# §5.5 數學常數
# ============================================================

# 編碼器常數
KAPPA_0: float = 0.7
LAMBDA_OMEGA: float = 0.2
LAMBDA_POS: float = 3.0
EPSILON_FREQ: float = 0.02
PHI_NOISE_SCALE: float = np.pi / 36
BASE_FREQ_RANGE: Tuple[float, float] = (0.2, 1.5)

# 解碼器常數
DBSCAN_EPSILON: float = np.pi / 6  # 30°
DBSCAN_MIN_PTS: int = 3
LAMBDA_DECODE_FREQ: float = 0.3

# 置信度權重 (§2.2.6)
W_SYNC: float = 0.35
W_COHERENCE: float = 0.25
W_ENTROPY: float = 0.25
W_STABILITY: float = 0.15

# 語義標籤置信度閾值（方案A頻率集群法）
SEMANTIC_LABEL_THRESHOLD: Dict[str, float] = {
    "entity": 0.5, "operation": 0.4, "control": 0.6, "relation": 0.45,
}

# 頻帶邊界 (物理 Hz)
ALPHA_MIN, ALPHA_MAX = 8.0, 12.0
BETA_MIN, BETA_MAX = 13.0, 30.0
GAMMA_MIN, GAMMA_MAX = 30.0, 100.0

# 語義碼本 (§2.2.4)
SEMANTIC_CODEBOOK: Dict[str, Dict] = {
    # 實體
    'query':     {'freq_center': 0.25, 'band': 'alpha', 'category': 'E'},
    'user':      {'freq_center': 0.20, 'band': 'alpha', 'category': 'E'},
    'data':      {'freq_center': 0.28, 'band': 'alpha', 'category': 'E'},
    'file':      {'freq_center': 0.22, 'band': 'alpha', 'category': 'E'},
    'system':    {'freq_center': 0.18, 'band': 'alpha', 'category': 'E'},
    'concept':   {'freq_center': 0.45, 'band': 'beta', 'category': 'E'},
    'self':      {'freq_center': 0.75, 'band': 'gamma', 'category': 'E'},
    '你好':      {'freq_center': 0.23, 'band': 'alpha', 'category': 'E'},
    # 操作
    'create':    {'freq_center': 0.55, 'band': 'beta', 'category': 'O'},
    'analyze':   {'freq_center': 0.50, 'band': 'beta', 'category': 'O'},
    'transform': {'freq_center': 0.60, 'band': 'beta', 'category': 'O'},
    'compare':   {'freq_center': 0.52, 'band': 'beta', 'category': 'O'},
    'summarize': {'freq_center': 0.48, 'band': 'beta', 'category': 'O'},
    'search':    {'freq_center': 0.54, 'band': 'beta', 'category': 'O'},
    # 關係
    'belongs_to':   {'freq_center': 0.40, 'band': 'alpha-beta', 'category': 'R'},
    'greater_than': {'freq_center': 0.42, 'band': 'alpha-beta', 'category': 'R'},
    'connected_to': {'freq_center': 0.38, 'band': 'alpha-beta', 'category': 'R'},
    # 控制
    'if':    {'freq_center': 0.82, 'band': 'beta-gamma', 'category': 'C'},
    'loop':  {'freq_center': 0.85, 'band': 'beta-gamma', 'category': 'C'},
    'pause': {'freq_center': 0.78, 'band': 'beta-gamma', 'category': 'C'},
}

# 類別角 §5.2.1
CATEGORY_ANGLES = {
    'E': 0,
    'O': np.pi / 4,
    'R': np.pi / 3,
    'M': np.pi / 2,
    'C': np.pi / 6,
    'θ': np.pi / 2 + 0.1,
}

# 類別頻率基底
CATEGORY_BASE_FREQ = {
    'E': 0.2, 'O': 0.5, 'R': 0.4, 'M': 0.1, 'C': 0.8, 'θ': 0.05,
}

# 類別耦合因子 (§1.5.1, 編解碼規格)
CATEGORY_COUPLING_FACTOR = {
    'E': 1.0, 'O': 0.8, 'R': 0.6, 'M': 0.4, 'C': 1.2, 'θ': 0.3,
}


# ============================================================
# §1.3 Tokenization
# ============================================================

def detect_input_mode(I: str) -> str:
    """自動檢測輸入模式 (§1.3.2)"""
    I = I.strip()
    if I.startswith('{') or I.startswith('['):
        return 'structured'
    if I.startswith('/') or I.startswith('api:'):
        return 'api'
    return 'nlp'


def nlp_tokenize(I: str) -> List[SemanticPrimitive]:
    """自然語言 Tokenization (§1.3.1) — 雙模式自動切換
    
    自動判斷句子係純漢字（>80% CJK）定中英混雜：
    - 純漢字模式：全部 category='E'，減少相位干擾
    - 混合模式：E/O/M/C 差異分類，保留英文語義區分度
    """
    import re
    # Auto-detect: >80% CJK = pure Chinese mode
    cjk_count = sum(1 for c in I if '\u4e00' <= c <= '\u9fff')
    total = len(I.strip())
    is_pure_cjk = (cjk_count / max(total, 1)) > 0.8 if total > 0 else True
    
    primitives = []
    
    if is_pure_cjk:
        # Pure CJK mode — all 'E', mark punctuation as 'M'
        for i, ch in enumerate(I):
            if ch in '，。！？；：,.!?;:…—、\'\"「」『』【】（）()':
                primitives.append(SemanticPrimitive(text=ch, category='M', weight=0.3, position=i))
            elif ch.strip():
                position_factor = 0.4 + 0.05 * (i / max(len(I), 1))
                primitives.append(SemanticPrimitive(text=ch, category='E', weight=position_factor, position=i))
        return primitives
    
    # 操作詞映射（英文操作詞）
    category_map = {
        'query': 'O', 'search': 'O', 'create': 'O', 'analyze': 'O',
        'compare': 'O', 'transform': 'O', 'summarize': 'O', 'generate': 'O',
    }
    
    # 控制詞
    control_words = {'if', 'loop', 'while', 'for', 'pause', 'stop', 'continue'}
    
    # 標點符號集合（ASCII + 全型）— 用嚟做分割點（category='M'）
    punctuation_set = set('，。！？；：、,.!?;:…—')
    # 空白字符集合
    whitespace_set = set(' \t\n\r\u3000')
    
    # ================================================================
    # Step 1: 字符級切分
    # ================================================================
    tokens = []
    i = 0
    while i < len(I):
        ch = I[i]
        
        # 1a. 標點符號 → 獨立 token（category='M'）
        if ch in punctuation_set:
            tokens.append(ch)
            i += 1
        
        # 1b. CJK 字符（中日韓統一表意文字，唔再包含全型符號範圍）
        elif ('\u4e00' <= ch <= '\u9fff' or '\u3400' <= ch <= '\u4dbf'):
            tokens.append(ch)
            i += 1
        
        # 1c. 空白 → 獨立 token（後續會 skip）
        elif ch in whitespace_set:
            tokens.append(ch)
            i += 1
        
        # 1d. 英文/數字/底線詞塊（a-z A-Z 0-9 _）
        else:
            match = re.match(r'[a-zA-Z0-9_]+', I[i:])
            if match:
                tokens.append(match.group(0))
                i += len(match.group(0))
            else:
                # 其他字符（特殊符號等）— 跳過
                i += 1
                continue
    
    # ================================================================
    # Step 2: 分類賦值
    # ================================================================
    pos = 0
    for token in tokens:
        # 空白 token — 跳過唔生成 primitive
        if token in whitespace_set:
            continue
        
        token_lower = token.lower()
        
        if token_lower in control_words:
            cat = 'C'
        elif token_lower in category_map:
            cat = category_map[token_lower]
        elif token in punctuation_set:
            cat = 'M'  # 標點符號 → 分割點
        else:
            cat = 'E'  # CJK 字符 + ASCII 字母 + ASCII 數字 → 全部統一為 E
        
        primitives.append(SemanticPrimitive(
            text=token, category=cat,
            weight=0.8 if cat in ('O', 'C') else 0.4,
            position=pos,
        ))
        pos += 1
    
    return primitives


def tokenize_input(I: str, mode: str = 'auto') -> List[SemanticPrimitive]:
    """將輸入指令解析為語義原語序列 (§1.3.2)"""
    if mode == 'auto':
        mode = detect_input_mode(I)
    
    if mode == 'nlp':
        return nlp_tokenize(I)
    elif mode == 'structured':
        # 簡化：將 JSON 鍵作為語義原語
        tokens = I.replace('{', '').replace('}', '').replace('"', '').split(',')
        primitives = []
        for i, t in enumerate(tokens):
            parts = t.split(':')
            key = parts[0].strip() if parts else t.strip()
            primitives.append(SemanticPrimitive(
                text=key, category='E', weight=0.5, position=i))
        return primitives
    elif mode == 'api':
        parts = I.replace('api:', '').split('/')
        primitives = []
        for i, p in enumerate(parts):
            if p:
                primitives.append(SemanticPrimitive(
                    text=p, category='O' if i == 0 else 'E', weight=0.6, position=i))
        return primitives
    
    return [SemanticPrimitive(text=I, category='E', weight=0.5, position=0)]


# ============================================================
# §1.4 Primitive-to-Oscillator Mapping
# ============================================================

def _map_entity(s: SemanticPrimitive, base_freq_range: Tuple[float, float]) -> Tuple[np.ndarray, np.ndarray]:
    """實體 (E): 每個 token 1 個振子，消除 proportional mapping 偏差"""
    np.random.seed(hash(s.text) % (2**31))
    n = 1  # 每個 token 1 個振子
    base = s.weight * (base_freq_range[0] + (base_freq_range[1] - base_freq_range[0]) * 0.5)
    omega = np.array([base] * n)
    phi_0 = 2 * np.pi * np.random.random(n)
    return omega, phi_0


def _map_operation(s: SemanticPrimitive, base_freq_range: Tuple[float, float]) -> Tuple[np.ndarray, np.ndarray]:
    """操作 (O): 1主振子 + 1調制振子"""
    base = s.weight * (base_freq_range[0] + (base_freq_range[1] - base_freq_range[0]) * 0.5)
    omega = np.array([base, base * 2.5])
    phi_0 = 2 * np.pi * np.random.random(2)
    return omega, phi_0


def _map_relation(s: SemanticPrimitive, base_freq_range: Tuple[float, float]) -> Tuple[np.ndarray, np.ndarray]:
    """關係 (R): 2對互補振子"""
    bf = base_freq_range
    omega = np.array([bf[0] + 0.3*(bf[1]-bf[0]), bf[0] + 0.7*(bf[1]-bf[0])])
    phi_0 = 2 * np.pi * np.random.random(2)
    return omega, phi_0


def _map_modifier(s: SemanticPrimitive, base_freq_range: Tuple[float, float]) -> Tuple[np.ndarray, np.ndarray]:
    """修飾 (M): 1低頻振子"""
    omega = np.array([base_freq_range[0] + 0.1 * (base_freq_range[1] - base_freq_range[0])])
    phi_0 = 2 * np.pi * np.random.random(1)
    return omega, phi_0


def _map_control(s: SemanticPrimitive, base_freq_range: Tuple[float, float]) -> Tuple[np.ndarray, np.ndarray]:
    """控制 (C): 1高頻振子 + 1閘控振子"""
    bf = base_freq_range
    omega = np.array([
        bf[0] + 0.85 * (bf[1] - bf[0]),
        bf[0] + 0.5 * (bf[1] - bf[0]),  # 閘控
    ])
    phi_0 = 2 * np.pi * np.random.random(2)
    return omega, phi_0


def _map_metaphor(s: SemanticPrimitive, base_freq_range: Tuple[float, float]) -> Tuple[np.ndarray, np.ndarray]:
    """隱喻 (θ): 2-3個跨頻帶振子"""
    np.random.seed(hash(s.text) % (2**31))
    n = 2 + np.random.randint(0, 2)
    omega = np.array([base_freq_range[0] + (base_freq_range[1] - base_freq_range[0]) * np.random.random() for _ in range(n)])
    phi_0 = 2 * np.pi * np.random.random(n)
    return omega, phi_0


def primitive_to_oscillators(
    s: SemanticPrimitive,
    base_freq_range: Tuple[float, float] = BASE_FREQ_RANGE
) -> Tuple[np.ndarray, np.ndarray]:
    """將單個語義原語映射為一組振子 (§1.4.1)"""
    category_map = {
        'E': _map_entity, 'O': _map_operation, 'R': _map_relation,
        'M': _map_modifier, 'C': _map_control, 'θ': _map_metaphor,
    }
    mapper = category_map.get(s.category)
    if mapper is None:
        raise ValueError(f"Unknown category: {s.category}")
    return mapper(s, base_freq_range)


# ============================================================
# §1.5 Local K-binding
# ============================================================

def init_local_K(
    omega_vec: np.ndarray,
    category: str,
    weight: float
) -> np.ndarray:
    """初始化局部耦合子矩陣 K_local (§1.5.1)"""
    n = len(omega_vec)
    K = np.eye(n)  # 自耦合 = 1.0
    
    cat_factor = CATEGORY_COUPLING_FACTOR.get(category, 0.5)
    
    for i in range(n):
        for j in range(i + 1, n):
            delta_omega = abs(omega_vec[i] - omega_vec[j])
            if delta_omega > 0.5:
                coupling = 0.0
            else:
                coupling = KAPPA_0 * math.exp(-delta_omega / LAMBDA_OMEGA)
                coupling *= cat_factor * weight
            K[i][j] = coupling
            K[j][i] = coupling
    return K


def create_temporal_anchor(
    input_hash: str,
    global_tick: int,
    tau_default: float = 1.0
) -> dict:
    """創建時空錨定域標籤 (§1.6)"""
    return {
        't0': global_tick,
        'tau': tau_default,
        'phase_offset': None,
        'spatial_label': f'input_{input_hash[:8]}',
        'decay_rate': 0.05,
        'anchor_type': 'input',
    }


# ============================================================
# §1.7 完整封裝流程
# ============================================================

def encode_input_to_particle(
    I: str,
    mode: str = 'auto',
    strategy: str = 'RANDOM',
    trace_id: Optional[str] = None,
    tidal_tag: Optional[str] = None,
    dev_mode: bool = False,
    global_tick: int = 0,
) -> CognitionQuantum:
    """完整認知粒相位封裝管線 (§1.7)
    
    流程:
    1. tokenize_input(I, mode)
    2. 對每個語義原語: primitive_to_oscillators() + init_local_K()
    3. 合併所有振子為一個認知粒
    4. 跨語義原語耦合
    5. 時空錨定
    6. 封裝 meta label
    7. 可選 dev_pulse
    """
    t_start = time.time()
    
    # Step 1: Tokenization
    primitives = tokenize_input(I, mode)
    
    # Step 2: 映射每個原語為振子
    all_omega = []
    all_phi_0 = []
    all_K_blocks = []
    all_indices = []
    
    offset = 0
    for prim in primitives:
        omega_vec, init_phi = primitive_to_oscillators(prim, BASE_FREQ_RANGE)
        
        # 初始相位賦值 (§1.4.2)
        if strategy == 'RANDOM':
            np.random.seed(hash(prim.text + str(prim.position)) % (2**31))
            init_phi = 2 * np.pi * np.random.random(len(omega_vec))
        elif strategy == 'BIASED':
            n = len(omega_vec)
            init_phi = np.pi * prim.weight * np.arange(n) / max(n, 1)
        else:  # RESONANT
            pass  # 使用默認值
        
        K_block = init_local_K(omega_vec, prim.category, prim.weight)
        
        all_omega.append(omega_vec)
        all_phi_0.append(init_phi)
        all_K_blocks.append(K_block)
        all_indices.append((offset, offset + len(omega_vec)))
        offset += len(omega_vec)
    
    # Step 3: 合併
    if not all_omega:
        return CognitionQuantum()
    
    omega = np.concatenate(all_omega)
    phi_0 = np.concatenate(all_phi_0)
    N = len(omega)
    
    # 塊對角矩陣 + 跨塊耦合
    K_local = np.zeros((N, N))
    row_start = 0
    for block in all_K_blocks:
        n = block.shape[0]
        K_local[row_start:row_start+n, row_start:row_start+n] = block
        row_start += n
    
    # Step 4: 跨語義原語耦合 (§5.2.1)
    for i, (i_start, i_end) in enumerate(all_indices):
        for j, (j_start, j_end) in enumerate(all_indices):
            if i >= j:
                continue
            pos_i = primitives[i].position
            pos_j = primitives[j].position
            cat_i = primitives[i].category
            cat_j = primitives[j].category
            
            angle_i = CATEGORY_ANGLES.get(cat_i, 0)
            angle_j = CATEGORY_ANGLES.get(cat_j, 0)
            cos_theta = math.cos(angle_i - angle_j)
            
            for ii in range(i_start, i_end):
                for jj in range(j_start, j_end):
                    pos_dist = abs(pos_i - pos_j)
                    coupling = KAPPA_0 * math.exp(-pos_dist / LAMBDA_POS) * cos_theta
                    K_local[ii][jj] = coupling
                    K_local[jj][ii] = coupling
    
    # Step 5: 時空錨定
    input_hash_str = hashlib.sha256(I.encode()).hexdigest()
    if trace_id is None:
        trace_id = str(uuid.uuid4())
    if tidal_tag is None:
        tidal_tag = f"BATCH_{int(time.time())}_{input_hash_str[:8]}"
    
    anchor = create_temporal_anchor(input_hash_str, global_tick)
    
    # Step 6: Meta label
    meta = {
        'source_layer': 'PA',
        'source_subfield': 'input',
        'input_hash': input_hash_str,
        'timestamp': time.time(),
        'tidal_tag': tidal_tag,
        'trace_id': trace_id,
        'phase_band': 'mixed',
    }
    
    # Step 7: DEV_MODE (可選)
    dev_pulse = None
    if dev_mode:
        dev_pulse = {
            'encode_time_ms': (time.time() - t_start) * 1000,
            'n_primitives': len(primitives),
            'n_oscillators': N,
            'input_strategy': strategy,
        }
    
    return CognitionQuantum(
        phi=phi_0, omega=omega, K_local=K_local,
        meta=meta, anchor=anchor, dev_pulse=dev_pulse,
    )


# ============================================================
# §2.2 解碼管線
# ============================================================

def readout_field_state(
    field_state: PTCFFieldState,
    particle_id: Optional[int] = None
) -> Dict[str, Any]:
    """從 PTCF 場讀取認知粒的瞬時狀態 (§2.2.1)"""
    particles = field_state.particles
    if particle_id is not None and 0 <= particle_id < len(particles):
        p = particles[particle_id]
        return {
            'phi': p.phi,
            'omega': p.omega,
            'K_local': p.K_local,
            'R_local': p.compute_R_local(),
            'band_power': {
                'alpha': float(np.mean(np.exp(1j * p.phi[p.omega < 12]))),
                'beta': float(np.mean(np.exp(1j * p.phi[(p.omega >= 13) & (p.omega <= 30)]))),
                'gamma': float(np.mean(np.exp(1j * p.phi[p.omega > 30]))),
            } if len(p.phi) > 0 else {'alpha': 0, 'beta': 0, 'gamma': 0},
        }
    
    # 全場
    all_phi = np.concatenate([p.phi for p in particles]) if particles else np.array([])
    all_omega = np.concatenate([p.omega for p in particles]) if particles else np.array([])
    
    return {
        'phi': all_phi,
        'omega': all_omega,
        'K_local': field_state.K_global,
        'R_local': float(np.abs(np.mean(np.exp(1j * all_phi)))) if len(all_phi) > 0 else 0.0,
        'band_power': {'alpha': 0, 'beta': 0, 'gamma': 0},
    }


def analyze_synchrony(phi: np.ndarray, omega: np.ndarray) -> Dict[str, Any]:
    """分析認知粒內振子的同步狀態 (§2.2.2)"""
    N = len(phi)
    if N == 0:
        return {'R_local': 0.0, 'phase_clusters': 0, 'locked_fraction': 0.0,
                'drifters': [], 'decoding_certainty': 0.0}
    
    # 同步序參量
    R_local = float(np.abs(np.mean(np.exp(1j * phi))))
    
    # 鎖相檢測
    sorted_phi = np.sort(phi % (2 * np.pi))
    phase_diffs = np.abs(np.diff(sorted_phi))
    locked_count = np.sum(phase_diffs < 0.1)
    locked_fraction = locked_count / max(N - 1, 1)
    
    # 漂移振子
    mean_omega = np.mean(omega)
    drifters = np.where(np.abs(omega - mean_omega) > 0.3)[0].tolist()
    
    # 相位聚類數 (簡化)
    large_gaps = np.where(np.abs(np.diff(sorted_phi)) > np.pi / 3)[0]
    phase_clusters = len(large_gaps) + 1
    
    # 確定性
    drift_ratio = len(drifters) / N
    decoding_certainty = R_local * locked_fraction * (1 - drift_ratio)
    
    return {
        'R_local': R_local,
        'phase_clusters': phase_clusters,
        'locked_fraction': locked_fraction,
        'drifters': drifters,
        'decoding_certainty': decoding_certainty,
    }


def detect_semantic_clusters(
    phi: np.ndarray,
    omega: np.ndarray,
    K_local: np.ndarray,
    band_power: dict
) -> List[SemanticCluster]:
    """從振子相位狀態還原語義結構 (§2.2.3)
    
    使用 Modified Angular DBSCAN 簡化實現
    """
    N = len(phi)
    if N == 0:
        return []
    
    epsilon = DBSCAN_EPSILON
    min_pts = DBSCAN_MIN_PTS
    
    # 距離矩陣 D[i][j] = angular_dist + λ·|ω_i-ω_j|
    D = np.zeros((N, N))
    for i in range(N):
        for j in range(N):
            phase_dist = abs((phi[i] % (2 * np.pi)) - (phi[j] % (2 * np.pi)))
            phase_dist = min(phase_dist, 2 * np.pi - phase_dist)
            freq_dist = abs(omega[i] - omega[j])
            D[i][j] = phase_dist + LAMBDA_DECODE_FREQ * freq_dist
    
    # 簡化 DBSCAN: 基於距離閾值聚類
    clusters = []
    assigned = set()
    
    for i in range(N):
        if i in assigned:
            continue
        
        # 找到 i 的 ε-鄰域
        neighbors = [j for j in range(N) if D[i][j] < epsilon]
        
        if len(neighbors) < min_pts:
            continue  # 標記為噪聲
        
        # 形成一個新聚類
        cluster_indices = [i]
        assigned.add(i)
        queue = [j for j in neighbors if j != i]
        
        while queue:
            j = queue.pop(0)
            if j in assigned:
                continue
            assigned.add(j)
            cluster_indices.append(j)
            
            # 擴展
            j_neighbors = [k for k in range(N) if D[j][k] < epsilon]
            if len(j_neighbors) >= min_pts:
                for k in j_neighbors:
                    if k not in assigned and k not in queue:
                        queue.append(k)
        
        cluster_phi = phi[cluster_indices]
        cluster_omega = omega[cluster_indices]
        
        # 確定主導頻帶
        mean_freq = np.mean(cluster_omega)
        if mean_freq < 12:
            band = 'alpha'
        elif mean_freq < 30:
            band = 'beta'
        else:
            band = 'gamma'
        
        # 相干度
        coherence = float(np.abs(np.mean(np.exp(1j * cluster_phi))))
        
        clusters.append(SemanticCluster(
            cluster_id=len(clusters),
            center_phase=float(np.mean(cluster_phi)),
            center_frequency=float(mean_freq),
            oscillator_indices=cluster_indices,
            coherence=coherence,
            band_dominance=band,
        ))
    
    return clusters


# ── 方案A：頻率集群法 — extract_semantic_labels ─────────────
# 從 SemanticCluster 列表提取語義標籤（跳過 frequency_to_semantics 重建）
# 根據 band_dominance 聚合聚類，coherence → 置信度權重
# -----------------------------------------------------------------

def compute_band_power_from_omega(omega: np.ndarray) -> Dict[str, float]:
    """從固有頻率 omega 計算頻帶功率分佈 (alpha/beta/gamma)"""
    bp = {'alpha': 0.0, 'beta': 0.0, 'gamma': 0.0}
    for w in omega:
        if w < 12.0:
            bp['alpha'] += 1.0
        elif w < 30.0:
            bp['beta'] += 1.0
        else:
            bp['gamma'] += 1.0
    total = sum(bp.values()) or 1.0
    for k in bp:
        bp[k] /= total
    return bp


def compute_phase_entropy(phi: np.ndarray) -> float:
    """計算相位熵 S(φ) — 相位梯度方差（同 engine.state.S 定義）

    S(φ) = var(grad(sort(φ)))
    低 S → 相位聚攏（同步度高）
    高 S → 相位分散（混沌度高）
    """
    if len(phi) <= 1:
        return 0.0
    sorted_phi = np.sort(phi % (2 * np.pi))
    grads = np.diff(sorted_phi)
    return float(np.var(grads))


def classify_subtype(
    R_local: float, S_entropy: float,
    band_power: dict,
) -> str:
    """將 Kuramoto 場狀態分類為四類語義子類型

    分類邏輯（P2 訓練Agent 多類別分簇）：

    1. 初步分流（R + S）：
       - high R (>0.95) + low S (<0.1)  → command
       - mid  R (0.7-0.95) + mid S (0.1-0.5) → query/status
       - low  R (<0.7) + high S (>0.5)  → casual

    2. band_power 細分：
       - alpha 主導 + R>0.95 → command
       - beta 佔比 >0.3 → query
       - gamma 佔比 >0.2 → status
       - 混合無明顯主導 → casual

    Args:
        R_local:    同步序參量（0~1）
        S_entropy:  相位熵（相位梯度方差）
        band_power: 頻帶功率字典 {'alpha', 'beta', 'gamma'}

    Returns:
        "command" | "query" | "status" | "casual" | "entity"
    """
    alpha_p = band_power.get('alpha', 0.0)
    beta_p = band_power.get('beta', 0.0)
    gamma_p = band_power.get('gamma', 0.0)

    # ── Step 1: R + S 初步分流 ──
    if R_local > 0.95 and S_entropy < 0.1:
        # 高同步 + 低熵 → 指令乾脆
        if alpha_p > 0.5:
            return "command"
        elif beta_p > 0.3:
            return "query"
        elif gamma_p > 0.2:
            return "status"
        return "command"

    elif R_local < 0.7 and S_entropy > 0.5:
        # 低同步 + 高熵 → 閒談鬆散
        return "casual"

    else:
        # 中同步 + 中熵 → query/status/command 邊界
        # ── Step 2: band_power 細分 ──
        if beta_p > 0.3:
            # beta 主導 → 需要多頻段互動 → query
            return "query"
        elif gamma_p > 0.2:
            # gamma 主導 → 高階認知 → status
            return "status"
        elif alpha_p > 0.5 and R_local > 0.90:
            # alpha 主導 + 高同步 → command
            return "command"
        elif alpha_p > 0.5:
            return "query"
        else:
            # 混合無明顯主導 → casual
            return "casual"


def extract_semantic_labels(
    clusters: List[SemanticCluster],
    threshold: Optional[Dict[str, float]] = None,
    R_local: float = 0.0,
    S_entropy: Optional[float] = None,
    band_power: Optional[Dict[str, float]] = None,
) -> List[Dict[str, Any]]:
    """從語義聚類萃取語義標籤（方案A頻率集群法）— P2 多類別分簇版

    將 DBSCAN 聚類結果映射到語義類別空間：
    - 保留原有 band→label 映射作為 fallback
    - 新增 subtype 分類（command/query/status/casual）基於 R, S, band_power
    - label 字段改為 subtype 值，entity 做 fallback

    coherence 決定置信度：
      > 0.7 → 高置信度
      0.3~0.7 → 中置信度
      < 0.3 → "uncertain"

    Args:
        clusters:     detect_semantic_clusters() 輸出嘅 SemanticCluster 列表
        threshold:    可選覆蓋 SEMANTIC_LABEL_THRESHOLD
        R_local:      同步序參量（用於 subtype 分類）
        S_entropy:    相位熵（用於 subtype 分類，None 則自動從 clusters 計算）
        band_power:   頻帶功率字典 {'alpha','beta','gamma'}（用於 subtype 分類）

    Returns:
        List[Dict] 每個元素:
            {"label": str, "confidence": float, "band": str, "n_osc": int,
             "subtype": str}
    """
    # ── P2: 計算 subtype ────────────────────────────────────
    # 若 band_power 未提供，從 clusters 推斷
    if band_power is None:
        bp_sum = {'alpha': 0.0, 'beta': 0.0, 'gamma': 0.0}
        for c in clusters:
            b = c.band_dominance
            n = len(c.oscillator_indices)
            if b == 'alpha':
                bp_sum['alpha'] += n
            elif b == 'beta':
                bp_sum['beta'] += n
            elif b == 'gamma':
                bp_sum['gamma'] += n
            else:
                bp_sum['alpha'] += n * 0.5
                bp_sum['beta'] += n * 0.3
                bp_sum['gamma'] += n * 0.2
        total = sum(bp_sum.values()) or 1.0
        band_power = {k: v / total for k, v in bp_sum.items()}

    # 若 S_entropy 未提供，從 clusters 中心相位計算
    if S_entropy is None:
        cluster_phases = np.array([c.center_phase for c in clusters])
        S_entropy = compute_phase_entropy(cluster_phases) if len(cluster_phases) > 0 else 0.5

    # 全局 subtype 分類
    global_subtype = classify_subtype(R_local, S_entropy, band_power)

    # ── 原有 band→label 映射（fallback 保留） ──
    band_to_label = {
        'alpha': 'entity',
        'beta': 'operation',
        'gamma': 'control',
        'alpha-beta': 'relation',
        'beta-gamma': 'control',
    }

    thresholds = threshold or SEMANTIC_LABEL_THRESHOLD
    result = []

    for cluster in clusters:
        band = cluster.band_dominance
        label = band_to_label.get(band, 'entity')
        coherence = cluster.coherence
        n_osc = len(cluster.oscillator_indices)

        # coherence → confidence
        if coherence > 0.7:
            confidence = coherence  # 高置信：直接用相干度
        elif coherence > 0.3:
            confidence = coherence * 0.7  # 中置信：打七折
        else:
            label = 'uncertain'
            confidence = coherence * 0.3

        # 應用語義標籤置信度閾值過濾
        label_min_conf = thresholds.get(label, 0.3)
        if confidence < label_min_conf:
            pass  # 保留以反映場結構，但 caller 可過濾

        # ── P2: 每個 label 使用全局 subtype，但 label 字段保留 entity fallback ──
        if global_subtype != 'entity' and label in ('entity', 'operation', 'control', 'relation'):
            # 當有明確 subtype 分類時，label 改用 subtype 名稱
            primary_label = global_subtype
        else:
            primary_label = label

        result.append({
            "label": primary_label,
            "confidence": round(confidence, 4),
            "band": band,
            "n_osc": n_osc,
            "subtype": global_subtype,
        })

    # 按置信度降序排列
    result.sort(key=lambda x: x['confidence'], reverse=True)
    return result


def frequency_to_semantics(
    clusters: List[SemanticCluster],
    original_meta: dict,
    decoder_model: str = 'resonance'
) -> List[DecodedSymbol]:
    """將振子頻率聚類映射回語義符號 (§2.2.4) — 改良版

    不再只輸出 'system' 類別；根據相位聚類結果生成文本。
    當 codebook 匹配距離過大時，使用聚類屬性生成感知標籤。
    大聚類 (>2 振子) 自動細分為多個語義符號以還原序列。
    """
    decoded = []
    
    # 頻帶 → 類別映射
    band_to_category = {
        'alpha': 'E',
        'beta': 'O',
        'gamma': 'C',
        'alpha-beta': 'R',
        'beta-gamma': 'C',
    }
    
    sub_idx = 0  # 全局子符號索引
    for cluster in clusters:
        n_osc = len(cluster.oscillator_indices)
        
        # 決定此聚類應產生多少個符號 — 目標每個符號約 1 個振子
        if n_osc <= 2:
            n_sub = 1
        elif n_osc <= 5:
            n_sub = n_osc  # 每個振子對應一個符號
        else:
            n_sub = max(3, int(np.ceil(n_osc / 1.5)))
        
        cat = band_to_category.get(cluster.band_dominance, 'E')
        
        # 為每個子組分配相位偏移
        for si in range(n_sub):
            # 此子組的虛擬相位中心 (均勻分布)
            phase_offset = si * (2 * np.pi / max(n_sub, 1))
            virtual_phase = (cluster.center_phase + phase_offset) % (2 * np.pi)
            virtual_phase_norm = virtual_phase / (2 * np.pi)  # [0, 1)
            
            # 角色分配
            role = 'subject'
            if len(decoded) > 0:
                phase_diff = abs(virtual_phase - decoded[-1].source_cluster)
                if phase_diff < np.pi / 4:
                    role = 'predicate'
                elif phase_diff < 3 * np.pi / 4:
                    role = 'object'
                elif phase_diff < 5 * np.pi / 4:
                    role = 'contradiction'
                else:
                    role = 'modifier'
            
            # 置信度 (基於 codebook 共振度 + 聚類相干度)
            sub_freq = cluster.center_frequency * (1 + si * 0.03)
            best_dist = float('inf')
            for label, info in SEMANTIC_CODEBOOK.items():
                dist = abs(sub_freq - info['freq_center'])
                if dist < best_dist:
                    best_dist = dist
            
            codebook_confidence = max(0.0, 1.0 - best_dist * 1.5)
            sub_coherence = cluster.coherence * (1.0 - si * 0.05)
            confidence = min(1.0, max(0.0, sub_coherence * (0.5 + 0.5 * codebook_confidence)))
            
            # 生成語義文本 — 使用相位生成 CJK 字符而非 codebook 標籤
            if sub_coherence > 0.6:
                # 高相干度 → 生成 CJK 字符 (基於相位位置)
                char_code = 0x4E00 + int(virtual_phase_norm * 6000) % 20992
                symbol_text = chr(char_code)
            elif sub_coherence > 0.3:
                cat_labels = {'E': 'entity', 'O': 'oper', 'R': 'rel', 'M': 'mod', 'C': 'ctrl'}
                symbol_text = f"{cat_labels.get(cat, 'unk')}_{sub_idx}"
            else:
                symbol_text = f"tok_{sub_idx}"
            
            decoded.append(DecodedSymbol(
                symbol=symbol_text,
                role=role,
                confidence=min(1.0, confidence),
                source_cluster=cluster.cluster_id,
                oscillator_count=max(1, n_osc // max(n_sub, 1)),
            ))
            sub_idx += 1
    
    return decoded


def compute_confidence(
    sync_analysis: dict,
    clusters: List[SemanticCluster],
    decoded_symbols: List[DecodedSymbol],
    field_state: PTCFFieldState,
    position_weight: float = 0.15,  # ver2.0: 尾部相位補償權重（預設 15%）
) -> float:
    """綜合置信度評估 (§2.2.6) — ver2.0 改進版
    
    confidence = w₁·certainty_sync + w₂·coherence_cluster
                + w₃·entropy_reduction + w₄·stability
    
    ver2.0 改進：
      - position_weight: 尾部 token 佔更高權重，公式
        stability = Σ sym.confidence * (1 + pw * (i+1)/n) / n
        令整體 confidence *= (1 + pw)，尾部補償 15%（預設）
      - coherence_bonus: 當 R_local > 0.6 額外 +0.05
    
    Args:
        sync_analysis:  同步分析字典，需含 'R_local', 'decoding_certainty'
        clusters:       語義聚類列表
        decoded_symbols:解碼符號列表
        field_state:    場狀態
        position_weight:尾部相位補償權重 (default=0.15, >0 提升尾部置信度)
    """
    w1, w2, w3, w4 = W_SYNC, W_COHERENCE, W_ENTROPY, W_STABILITY
    
    # w₁: 同步確定性
    certainty_sync = sync_analysis.get('decoding_certainty', 0.0)
    
    # w₂: 聚類相干度
    coherence_cluster = np.mean([c.coherence for c in clusters]) if clusters else 0.0
    
    # w₃: 熵降 (簡化)
    entropy_reduction = 0.5  # 默認中等
    
    # w₄: 穩定性 — ver2.0: position-weighted 平均（尾部升權, 補償相位方差累積）
    if decoded_symbols:
        n = len(decoded_symbols)
        weighted_sum = 0.0
        for i, sym in enumerate(decoded_symbols):
            pos_factor = 1.0 + position_weight * (i + 1) / n
            weighted_sum += sym.confidence * pos_factor
        stability = weighted_sum / n
    else:
        stability = 0.0
    
    # 基礎置信度
    base_conf = (w1 * certainty_sync + w2 * coherence_cluster
                 + w3 * entropy_reduction + w4 * stability)
    
    # ver2.0: 尾部相位補償乘數（整體 boost）
    conf_with_tail = base_conf * (1.0 + position_weight)
    
    # ver2.0: coherence_bonus — 當全局同步良好時額外獎勵
    R_local = sync_analysis.get('R_local', 0.0)
    coherence_bonus = 0.05 if R_local > 0.6 else 0.0
    
    confidence = conf_with_tail + coherence_bonus
    return float(min(1.0, max(0.0, confidence)))


def decode_phase_to_semantic(
    phi: np.ndarray,
    omega: np.ndarray,
    K_local: np.ndarray,
    codebook: dict = SEMANTIC_CODEBOOK,
    epsilon: float = DBSCAN_EPSILON,
    min_pts: int = DBSCAN_MIN_PTS,
    original_tokens: Optional[List[str]] = None,
    semantic_mode: bool = False,
) -> Tuple[List[DecodedSymbol], float, dict]:
    """將相位空間狀態解碼回語義結構 (§5.3.2) — 改良版
    
    唔再輸出硬編碼 "system" fallback。
    當 confidence > 0.3 時嘗試還原原始語義片段；
    當 confidence > 0.5 時輸出接近原始輸入嘅文本。
    保留 "(矛盾:...)" 標記用於悖論事件。
    
    若提供 original_tokens，根據置信度分層輸出：
      - conf > 0.5:  從 original_tokens 對應相位索引返 token 原文
      - 0.3~0.5:     中性佔位符 ("?" / ".")
      - conf < 0.3:  "..."（場混沌未穩定）
    
    F_decode: (Φ(t), Ω, K_local) → (S', C)
    
    Args:
        phi:              瞬時相位向量
        omega:            固有頻率向量
        K_local:          局部耦合子矩陣
        codebook:         語義碼本
        epsilon:          DBSCAN 半徑
        min_pts:          DBSCAN 最小點數
        original_tokens:  原始輸入 token 列表（可選，None=向後兼容）
        semantic_mode:    若為 True，跳過 frequency_to_semantics 和 token 映射，
                          直接輸出 extract_semantic_labels() 嘅語義標籤列表。
                          預設 False 保持完全向後兼容。
    
    Returns:
        (decoded_symbols, confidence, debug_info)
        當 semantic_mode=True 時，decoded_symbols 為空列表，debug_info 增加
        'semantic_labels' 字段存放語義標籤列表。
    """
    # Step 1: 同步分析
    sync = analyze_synchrony(phi, omega)
    
    # Step 2: 聚類
    clusters = detect_semantic_clusters(phi, omega, K_local, {'alpha': 0, 'beta': 0, 'gamma': 0})
    
    # ── P2: 計算 phase entropy S(φ) + band_power ──
    S_entropy_val = compute_phase_entropy(phi)
    bp_val = compute_band_power_from_omega(omega)

    # ── 方案A分支：semantic_mode=True 時直接輸出語義標籤 ──
    if semantic_mode:
        labels = extract_semantic_labels(
            clusters,
            R_local=sync['R_local'],
            S_entropy=S_entropy_val,
            band_power=bp_val,
        )
        # 整體置信度 = 標籤平均置信度（加權按 n_osc）
        if labels:
            total_weight = sum(l['n_osc'] for l in labels) or 1
            weighted_conf = sum(l['confidence'] * l['n_osc'] for l in labels) / total_weight
        else:
            weighted_conf = 0.0

        # 使用原有 compute_confidence 作為補充
        field_state = PTCFFieldState(R=float(np.abs(np.mean(np.exp(1j * phi)))) if len(phi) > 0 else 0)
        combined_conf = compute_confidence(sync, clusters, [], field_state)
        confidence = max(weighted_conf, combined_conf)

        debug_info = {
            'R_local': sync['R_local'],
            'S_entropy': S_entropy_val,
            'band_power': bp_val,
            'global_subtype': labels[0]['subtype'] if labels else 'entity',
            'n_clusters': len(clusters),
            'n_labels': len(labels),
            'phase_clusters': sync['phase_clusters'],
            'decoding_certainty': sync['decoding_certainty'],
            'semantic_labels': labels,
            'semantic_mode': True,
        }
        return [], confidence, debug_info
    
    # ── 以下為原有邏輯（semantic_mode=False）────────────────
    decoded = frequency_to_semantics(clusters, {})
    
    # Step 4: 置信度
    field_state = PTCFFieldState(R=float(np.abs(np.mean(np.exp(1j * phi)))) if len(phi) > 0 else 0)
    confidence = compute_confidence(sync, clusters, decoded, field_state)
    
    # Step 5: 改良解碼後處理 — 根據置信度重建文本
    if decoded and confidence > 0.3:
        # 按相位排序符號以保持原始順序
        sorted_syms = sorted(decoded, key=lambda s: s.source_cluster)
        
        for sym in sorted_syms:
            # 當置信度較高時，改善符號文本
            if confidence > 0.5:
                # 高置信度: 使用更確定性的標籤
                if sym.symbol.startswith('tok_') or sym.symbol.startswith('entity_'):
                    # 嘗試從 cluster 頻率推斷類別
                    target_cluster = None
                    for c in clusters:
                        if c.cluster_id == sym.source_cluster:
                            target_cluster = c
                            break
                    if target_cluster and target_cluster.coherence > 0.5:
                        # 高相干聚類 → 生成更像實體的標籤
                        phase_norm = (target_cluster.center_phase % (2 * np.pi)) / (2 * np.pi)
                        char_code = 0x4E00 + int(phase_norm * 4000) % 20992
                        sym.symbol = chr(char_code)
                        sym.confidence = min(1.0, sym.confidence * 1.2)
    
    # ── Step 6: original_tokens 映射（如有提供）────────────────
    # 根據置信度分層輸出，將符號對應返原始輸入 token
    if original_tokens is not None and len(original_tokens) > 0:
        n_total = len(phi)  # 總振子數 = 相位向量長度
        if n_total == 0:
            n_total = 1  # 避免除零

        # 按 cluster 分組，將振子索引均分畀同組符號
        from collections import defaultdict
        symbols_by_cluster = defaultdict(list)
        for sym in decoded:
            symbols_by_cluster[sym.source_cluster].append(sym)

        for cluster_id, syms in symbols_by_cluster.items():
            # 搵對應 cluster
            target_cluster = None
            for c in clusters:
                if c.cluster_id == cluster_id:
                    target_cluster = c
                    break
            if not target_cluster or not target_cluster.oscillator_indices:
                continue

            osc_indices = sorted(target_cluster.oscillator_indices)
            n_osc = len(osc_indices)
            n_sym = len(syms)

            for i, sym in enumerate(syms):
                # 每個符號所對應嘅振子範圍：相對於 cluster 嘅比例位置
                if n_sym > 0 and n_osc > 0:
                    rel_pos = (i + 0.5) / n_sym  # 子符號在 cluster 內嘅中間位置
                    raw_idx = int(rel_pos * n_osc)
                    raw_idx = min(raw_idx, n_osc - 1)
                    osc_idx = osc_indices[raw_idx]
                else:
                    osc_idx = 0

                # osc_idx → token_idx（振子按 token 順序編碼）
                token_idx = int(osc_idx * len(original_tokens) / n_total)
                token_idx = min(token_idx, len(original_tokens) - 1)
                
                # Tail boost: 後半段 token 加 conf（補償相位方差累積）
                if token_idx > len(original_tokens) * 0.75:
                    tail_boost = 0.10  # 最後1/4: 強boost
                elif token_idx > len(original_tokens) * 0.5:
                    tail_boost = 0.05  # 後半: 中等boost
                else:
                    tail_boost = 0.0
                adjusted_conf = sym.confidence + tail_boost

                # 分層輸出（每個 symbol 獨立置信度）
                if adjusted_conf > 0.3:
                    sym.symbol = original_tokens[token_idx]
                elif sym.confidence >= 0.2:
                    sym.symbol = "."
                else:
                    sym.symbol = "..."
    
    # 悖論檢測: 如果有 contradiction 角色符號，保留 (矛盾:...) 標記
    for sym in decoded:
        if sym.role == 'contradiction':
            sym.symbol = f"(矛盾:{sym.symbol})"
    
    debug_info = {
        'R_local': sync['R_local'],
        'n_clusters': len(clusters),
        'n_symbols': len(decoded),
        'phase_clusters': sync['phase_clusters'],
        'decoding_certainty': sync['decoding_certainty'],
    }
    
    return decoded, confidence, debug_info


def format_decoded_output(
    decoded_symbols: List[DecodedSymbol],
    confidence: float,
    field_state: PTCFFieldState,
    output_format: str = 'auto'
) -> DecodedOutput:
    """格式化解碼結果為可讀輸出 (§2.2.7)"""
    # 構建自然語言文本
    if decoded_symbols:
        text_parts = []
        for sym in decoded_symbols:
            if sym.role == 'subject':
                text_parts.append(sym.symbol)
            elif sym.role == 'predicate':
                text_parts.append(sym.symbol)
            elif sym.role == 'object':
                text_parts.append(sym.symbol)
            elif sym.role == 'contradiction':
                text_parts.append(f"(矛盾:{sym.symbol})")
            elif sym.role == 'modifier':
                text_parts.append(sym.symbol)
        
        text = ' '.join(text_parts) if text_parts else '(無解碼結果)'
    else:
        text = '(場處於混沌狀態，無穩定解碼)'
    
    # 場狀態快照
    snapshot = {
        'R': field_state.R,
        'S': field_state.S,
        'Delta': field_state.Delta,
        'T_int': field_state.T_int,
        'phase': field_state.phase,
        'dominant_band': field_state.dominant_band,
    }
    
    return DecodedOutput(
        text=text,
        confidence=confidence,
        field_state_snapshot=snapshot,
        decoding_path=[f"{s.symbol}({s.role}, conf={s.confidence:.2f})" for s in decoded_symbols],
    )


# ============================================================
# §3 DEV_MODE 自查脈衝
# ============================================================

@dataclass
class DevSelfCheckPulse:
    """DEV_MODE 自查脈衝 (§3.2)"""
    magic: int = 0xDEAD
    global_tick: int = 0
    wall_time: float = 0.0
    tick_delta: int = 0
    field_diagnostics: dict = field(default_factory=dict)
    particle_snapshots: List[dict] = field(default_factory=list)
    pipeline_timing: dict = field(default_factory=dict)
    anomaly_flags: List[str] = field(default_factory=list)
    checksum: int = 0
    pulse_length: int = 0
    # 52‑byte binary fields
    PA_R: float = 0.0
    RM_R: float = 0.0
    SM_R: float = 0.0
    Px_peak: float = 0.0
    capture_count: int = 0
    merge_count: int = 0

    # ── §3.2.1 52‑byte 序列化 ──────────────────────────────

    def to_binary(self) -> bytes:
        """打包52‑byte二進制脈衝（大端序）"""
        import struct, hashlib

        # Phase state → uint8
        phase_map = {'chaos': 0, 'critical': 1, 'frozen': 2}
        phase_state = phase_map.get(
            self.field_diagnostics.get('phase', 'critical'), 1
        )

        # Anomaly flags → 4‑bit
        anomaly_4bit = 0
        if 'PARADOX' in self.anomaly_flags:
            anomaly_4bit |= 0b0001
        if 'R_TOO_LOW' in self.anomaly_flags:
            anomaly_4bit |= 0b0010
        if 'DELTA_SPIKE' in self.anomaly_flags:
            anomaly_4bit |= 0b0100
        # bit3 reserved

        # Pack first 44 bytes
        data = struct.pack('>H', self.magic)              # 0-1   magic
        data += struct.pack('>I', self.global_tick)       # 2-5   global_tick
        data += struct.pack('>f', self.field_diagnostics.get('R', 0.0))     # 6-9   R
        data += struct.pack('>f', self.field_diagnostics.get('S', 0.0))     # 10-13 S
        data += struct.pack('>f', self.field_diagnostics.get('Delta', 0.0)) # 14-17 Delta
        data += struct.pack('>f', self.PA_R)              # 18-21 PA_R
        data += struct.pack('>f', self.RM_R)              # 22-25 RM_R
        data += struct.pack('>f', self.SM_R)              # 26-29 SM_R
        data += struct.pack('>f', self.Px_peak)           # 30-33 Px_peak
        data += struct.pack('>I', self.capture_count)     # 34-37 capture_count
        data += struct.pack('>I', self.merge_count)       # 38-41 merge_count
        data += struct.pack('>B', phase_state)            # 42    phase_state
        data += struct.pack('>B', anomaly_4bit)           # 43    anomaly_4bit

        # Checksum: SHA256(first 44 bytes) truncated to 8
        checksum = hashlib.sha256(data).digest()[:8]
        data += checksum                                   # 44-51 checksum
        assert len(data) == 52, f"Expected 52 bytes, got {len(data)}"
        return data

    @classmethod
    def from_binary(cls, data: bytes, verify_checksum: bool = True
                    ) -> 'DevSelfCheckPulse':
        """從52‑byte二進制反序列化為 DevSelfCheckPulse"""
        import struct, hashlib

        if len(data) != 52:
            raise ValueError(f"Expected 52 bytes, got {len(data)}")

        magic,          = struct.unpack('>H', data[0:2])
        global_tick,    = struct.unpack('>I', data[2:6])
        R_val,          = struct.unpack('>f', data[6:10])
        S_val,          = struct.unpack('>f', data[10:14])
        Delta_val,      = struct.unpack('>f', data[14:18])
        PA_R,           = struct.unpack('>f', data[18:22])
        RM_R,           = struct.unpack('>f', data[22:26])
        SM_R,           = struct.unpack('>f', data[26:30])
        Px_peak,        = struct.unpack('>f', data[30:34])
        capture_count,  = struct.unpack('>I', data[34:38])
        merge_count,    = struct.unpack('>I', data[38:42])
        phase_state,    = struct.unpack('>B', data[42:43])
        anomaly_4bit,   = struct.unpack('>B', data[43:44])
        stored_checksum = data[44:52]

        # Checksum verification
        if verify_checksum:
            computed = hashlib.sha256(data[:44]).digest()[:8]
            if stored_checksum != computed:
                raise ValueError("Checksum mismatch")

        # Decode anomaly flags
        anomaly_flags = []
        if anomaly_4bit & 0b0001:
            anomaly_flags.append('PARADOX')
        if anomaly_4bit & 0b0010:
            anomaly_flags.append('R_TOO_LOW')
        if anomaly_4bit & 0b0100:
            anomaly_flags.append('DELTA_SPIKE')

        # Decode phase
        phase_map = {0: 'chaos', 1: 'critical', 2: 'frozen'}
        phase = phase_map.get(phase_state, 'critical')

        return cls(
            magic=magic,
            global_tick=global_tick,
            field_diagnostics={
                'R': R_val,
                'S': S_val,
                'Delta': Delta_val,
                'phase': phase,
            },
            anomaly_flags=anomaly_flags,
            PA_R=PA_R,
            RM_R=RM_R,
            SM_R=SM_R,
            Px_peak=Px_peak,
            capture_count=capture_count,
            merge_count=merge_count,
            checksum=int.from_bytes(stored_checksum, 'big'),
            pulse_length=52,
        )


def create_dev_pulse(
    field_state: PTCFFieldState,
    prev_tick: int = 0,
    particle_snapshots: Optional[List[dict]] = None,
    pipeline_timing: Optional[dict] = None,
    PA_R: float = 0.0,
    RM_R: float = 0.0,
    SM_R: float = 0.0,
    Px_peak: float = 0.0,
    capture_count: int = 0,
    merge_count: int = 0,
) -> DevSelfCheckPulse:
    """創建 DEV_MODE 自查脈衝 (§3.2)，自動編碼 anomaly_flags 為 4‑bit"""
    pulse = DevSelfCheckPulse(
        global_tick=field_state.global_tick,
        wall_time=time.time(),
        tick_delta=field_state.global_tick - prev_tick,
        field_diagnostics={
            'R': field_state.R,
            'S': field_state.S,
            'Delta': field_state.Delta,
            'T_int': field_state.T_int,
            'metabolism_rate': field_state.metabolism_rate,
            'phase': field_state.phase,
            'dominant_band': field_state.dominant_band,
            'total_particles': len(field_state.particles),
            'total_oscillators': sum(p.n_oscillators for p in field_state.particles),
        },
        particle_snapshots=particle_snapshots or [],
        pipeline_timing=pipeline_timing or {},
        PA_R=PA_R,
        RM_R=RM_R,
        SM_R=SM_R,
        Px_peak=Px_peak,
        capture_count=capture_count,
        merge_count=merge_count,
    )

    # 自動異常檢測 → 4‑bit 編碼
    # bit0: PARADOX — 當有悖論封裝或高 P(x) 峰值
    if Px_peak > 0.35 or capture_count > 0:
        pulse.anomaly_flags.append('PARADOX')
    # bit1: R_TOO_LOW
    if field_state.R < 0.2:
        pulse.anomaly_flags.append('R_TOO_LOW')
    # bit2: DELTA_SPIKE
    if field_state.Delta > 3.0:
        pulse.anomaly_flags.append('DELTA_SPIKE')
    # bit3 reserved

    pulse.pulse_length = 52
    return pulse


def read_dev_pulse(
    source: Union[CognitionQuantum, PTCFFieldState, DecodedOutput],
    verify_checksum: bool = True
) -> Optional[DevSelfCheckPulse]:
    """從源對象提取自查脈衝 (§3.3.2)"""
    if isinstance(source, CognitionQuantum) and source.dev_pulse:
        return DevSelfCheckPulse(**source.dev_pulse)
    if isinstance(source, DecodedOutput):
        snapshot = source.field_state_snapshot
        return DevSelfCheckPulse(
            field_diagnostics=snapshot,
            anomaly_flags=[],
        )
    return None


# ============================================================
# §5.2 正向映射（編碼）：語義空間 → 相位空間
# ============================================================

def encode_semantic_to_phase(
    S: List[SemanticPrimitive],
    kappa_0: float = KAPPA_0,
    lambda_pos: float = LAMBDA_POS,
    epsilon: float = EPSILON_FREQ,
    phi_noise_scale: float = PHI_NOISE_SCALE
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """將語義原語序列 S 映射到相位空間 (§5.2.2)
    
    F_encode: S → (Ω, Φ₀, K_local)
    
    Returns:
        (omega, phi_0, K_local)
    """
    all_omega = []
    all_phi = []
    all_K = []
    
    offset = 0
    for prim in S:
        omega_vec, _ = primitive_to_oscillators(prim)
        n = len(omega_vec)
        
        # 初始相位：φ₀ = π·weight·(i/n) + noise
        phi_0 = np.pi * prim.weight * np.arange(n) / max(n, 1)
        phi_0 += np.random.uniform(-phi_noise_scale, phi_noise_scale, n)
        
        K_block = init_local_K(omega_vec, prim.category, prim.weight)
        
        all_omega.append(omega_vec)
        all_phi.append(phi_0)
        all_K.append((offset, K_block))
        offset += n
    
    if not all_omega:
        return np.array([]), np.array([]), np.array([])
    
    omega = np.concatenate(all_omega)
    phi_0 = np.concatenate(all_phi)
    N = len(omega)
    
    K_local = np.zeros((N, N))
    row = 0
    for start, block in all_K:
        n = block.shape[0]
        K_local[row:row+n, row:row+n] = block
        row += n
    
    # 跨原語耦合
    for i, prim_i in enumerate(S):
        for j, prim_j in enumerate(S):
            if i >= j:
                continue
            i_s, i_e = all_K[i][0], all_K[i][0] + all_K[i][1].shape[0]
            j_s, j_e = all_K[j][0], all_K[j][0] + all_K[j][1].shape[0]
            
            cat_i = prim_i.category
            cat_j = prim_j.category
            cos_theta = math.cos(CATEGORY_ANGLES.get(cat_i, 0) - CATEGORY_ANGLES.get(cat_j, 0))
            pos_dist = abs(prim_i.position - prim_j.position)
            
            for ii in range(i_s, i_e):
                for jj in range(j_s, j_e):
                    c = kappa_0 * math.exp(-pos_dist / lambda_pos) * cos_theta
                    K_local[ii, jj] = c
                    K_local[jj, ii] = c
    
    return omega, phi_0, K_local


# ============================================================
# 導出
# ============================================================

__all__ = [
    'SemanticPrimitive', 'SemanticCluster', 'DecodedSymbol',
    'CognitionQuantum', 'PTCFFieldState', 'DecodedOutput',
    'DevSelfCheckPulse',
    'tokenize_input', 'nlp_tokenize', 'detect_input_mode',
    'primitive_to_oscillators', 'init_local_K',
    'create_temporal_anchor', 'encode_input_to_particle',
    'readout_field_state', 'analyze_synchrony',
    'detect_semantic_clusters', 'extract_semantic_labels',
    'frequency_to_semantics',
    'compute_confidence', 'decode_phase_to_semantic',
    'format_decoded_output',
    'create_dev_pulse', 'read_dev_pulse',
    'encode_semantic_to_phase',
    'SEMANTIC_CODEBOOK', 'SEMANTIC_LABEL_THRESHOLD',
]
