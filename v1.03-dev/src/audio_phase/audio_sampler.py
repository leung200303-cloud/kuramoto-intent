"""
audio_sampler.py — 音頻採樣 + MFCC 特徵提取
=============================================
職責：
  讀取 WAV 音頻文件（或 numpy 數組）→ 提取感知特徵 → 輸出 band_power

設計原則：
  - 零額外依賴：純 numpy（已安裝），唔需要 scipy/librosa/sounddevice
  - MFCC 純手工實現：預加重 → 分幀 → 漢寧窗 → FFT → Mel濾波 → DCT
  - 輸出格式與 PhaseMapper 完全相容（band_power dict）
  - 支援 WAV 文件讀取（Python 標準庫 wave）

⚠️ PoC 限制聲明：
  - 當前只支援 WAV 文件輸入（唔係實時麥克風）
  - 學到嘅係「TTS 特定聲線嘅相位特徵」，唔係通用人聲識別
  - 通用人聲需 Phase2 真實錄音 + 多說話者樣本庫
"""
from __future__ import annotations
import wave
import struct
import math
from dataclasses import dataclass, field
from typing import List, Optional, Tuple
import numpy as np


# ── 採樣配置 ──
SAMPLE_RATE   = 22050   # TTS 輸出常見採樣率
N_FFT         = 512     # FFT 點數
HOP_LENGTH    = 256     # 幀移（50% 重疊）
N_MELS        = 40      # Mel 濾波器數量
N_MFCC        = 13      # MFCC 係數數量
FMIN          = 80.0    # 最低頻率（Hz）
FMAX          = 8000.0  # 最高頻率（Hz）

# ── 頻段定義（對應 PhaseMapper 嘅 band_power）──
BAND_DEFINITIONS = {
    "alpha": (80,   300),   # 低頻基音 / 共振峰基底
    "beta":  (300,  3000),  # 中頻語音主帶
    "gamma": (3000, 8000),  # 高頻輔音 / 清音
}


@dataclass
class AudioSampleResult:
    """音頻採樣結果"""
    duration_sec: float           # 音頻長度（秒）
    sample_rate:  int             # 採樣率
    n_frames:     int             # 幀數
    mfcc:         np.ndarray      # shape: (n_mfcc, n_frames)
    band_power:   dict            # {"alpha": float, "beta": float, "gamma": float}
    rms:          float           # 均方根能量
    zero_cross:   float           # 過零率（語音活動指標）
    is_silent:    bool            # 靜音偵測

    @property
    def dominant_band(self) -> str:
        return max(self.band_power, key=self.band_power.get)

    def to_phase_kwargs(self) -> dict:
        """輸出格式直接傳入 IntentClassifier.classify()"""
        return {"band_power": self.band_power}


class AudioSampler:
    """音頻採樣器

    Usage:
        sampler = AudioSampler()

        # 從 WAV 文件
        result = sampler.sample_wav("path/to/audio.wav")

        # 從 numpy 數組（TTS 生成後直接傳入）
        result = sampler.sample_array(audio_array, sample_rate=22050)

        print(result.band_power)
        # {"alpha": 0.25, "beta": 0.60, "gamma": 0.15}
    """

    def __init__(self, sr: int = SAMPLE_RATE):
        self.sr       = sr
        self._mel_fb  = None   # 緩存 Mel 濾波器組

    # ──────────────────────────────────────────
    # 公開接口
    # ──────────────────────────────────────────

    def sample_wav(self, wav_path: str) -> AudioSampleResult:
        """讀取 WAV 文件並提取特徵"""
        audio, sr = self._load_wav(wav_path)
        if sr != self.sr:
            audio = self._resample_simple(audio, sr, self.sr)
        return self._extract(audio)

    def sample_array(
        self, audio: np.ndarray, sample_rate: int = SAMPLE_RATE
    ) -> AudioSampleResult:
        """從 numpy 數組提取特徵（TTS 直接輸出）"""
        if sample_rate != self.sr:
            audio = self._resample_simple(audio, sample_rate, self.sr)
        return self._extract(audio)

    def sample_synthetic(
        self,
        freq_hz: float = 440.0,
        duration_sec: float = 1.0,
        noise_level: float = 0.05,
    ) -> AudioSampleResult:
        """生成合成測試音頻（唔需要 TTS，PoC 用）"""
        t     = np.linspace(0, duration_sec, int(self.sr * duration_sec))
        audio = np.sin(2 * np.pi * freq_hz * t)
        # 加入諧波模擬人聲
        audio += 0.5 * np.sin(2 * np.pi * freq_hz * 2 * t)
        audio += 0.3 * np.sin(2 * np.pi * freq_hz * 3 * t)
        # 加入噪聲
        audio += noise_level * np.random.randn(len(t))
        audio = audio / (np.max(np.abs(audio)) + 1e-8)
        return self._extract(audio.astype(np.float32))

    # ──────────────────────────────────────────
    # 內部實現
    # ──────────────────────────────────────────

    def _load_wav(self, path: str) -> Tuple[np.ndarray, int]:
        """讀取 WAV 文件 → numpy float32"""
        with wave.open(path, 'rb') as wf:
            n_ch    = wf.getnchannels()
            sampw   = wf.getsampwidth()
            sr      = wf.getframerate()
            n_frame = wf.getnframes()
            raw     = wf.readframes(n_frame)

        # 解碼
        if sampw == 2:
            fmt = f"{n_frame * n_ch}h"
            samples = np.array(struct.unpack(fmt, raw), dtype=np.float32) / 32768.0
        elif sampw == 4:
            fmt = f"{n_frame * n_ch}i"
            samples = np.array(struct.unpack(fmt, raw), dtype=np.float32) / 2147483648.0
        else:
            raise ValueError(f"不支援 {sampw} 字節採樣寬度")

        # 立體聲 → 單聲道
        if n_ch == 2:
            samples = samples.reshape(-1, 2).mean(axis=1)

        return samples, sr

    def _resample_simple(
        self, audio: np.ndarray, orig_sr: int, target_sr: int
    ) -> np.ndarray:
        """簡單線性重採樣（精度夠 PoC 用）"""
        ratio   = target_sr / orig_sr
        new_len = int(len(audio) * ratio)
        indices = np.linspace(0, len(audio) - 1, new_len)
        return np.interp(indices, np.arange(len(audio)), audio).astype(np.float32)

    def _extract(self, audio: np.ndarray) -> AudioSampleResult:
        """主特徵提取流程"""
        # 靜音偵測
        rms       = float(np.sqrt(np.mean(audio ** 2)))
        is_silent = rms < 0.01

        # 過零率
        zc = float(np.mean(np.abs(np.diff(np.sign(audio)))) / 2)

        if is_silent:
            band_power = {"alpha": 0.333, "beta": 0.333, "gamma": 0.334}
            mfcc       = np.zeros((N_MFCC, 1))
        else:
            # MFCC 提取
            mfcc = self._compute_mfcc(audio)
            # 頻段功率
            band_power = self._compute_band_power(audio)

        return AudioSampleResult(
            duration_sec = len(audio) / self.sr,
            sample_rate  = self.sr,
            n_frames     = mfcc.shape[1],
            mfcc         = mfcc,
            band_power   = band_power,
            rms          = rms,
            zero_cross   = zc,
            is_silent    = is_silent,
        )

    def _compute_band_power(self, audio: np.ndarray) -> dict:
        """FFT → 頻段功率（歸一化）"""
        # 用全段 FFT 取頻譜包絡
        win  = np.hanning(len(audio))
        spec = np.abs(np.fft.rfft(audio * win)) ** 2
        freq = np.fft.rfftfreq(len(audio), d=1.0 / self.sr)

        powers = {}
        for band, (flo, fhi) in BAND_DEFINITIONS.items():
            mask       = (freq >= flo) & (freq < fhi)
            powers[band] = float(np.mean(spec[mask])) if mask.any() else 0.0

        total = sum(powers.values()) + 1e-10
        return {k: round(v / total, 6) for k, v in powers.items()}

    def _compute_mfcc(self, audio: np.ndarray) -> np.ndarray:
        """純 numpy MFCC：預加重 → 分幀 → 漢寧窗 → FFT → Mel → log → DCT"""
        # 1. 預加重
        pre = np.append(audio[0], audio[1:] - 0.97 * audio[:-1])

        # 2. 分幀
        frames = self._frame(pre, N_FFT, HOP_LENGTH)

        # 3. 漢寧窗
        win    = np.hanning(N_FFT)
        frames = frames * win

        # 4. FFT 功率譜
        spec   = np.abs(np.fft.rfft(frames, n=N_FFT)) ** 2  # (n_frames, N_FFT//2+1)

        # 5. Mel 濾波器組
        mel_fb = self._get_mel_filterbank()
        mel_s  = spec @ mel_fb.T                              # (n_frames, N_MELS)
        log_mel = np.log(mel_s + 1e-10)

        # 6. DCT（Type-II）
        mfcc = self._dct(log_mel)[:, :N_MFCC]               # (n_frames, N_MFCC)
        return mfcc.T                                         # (N_MFCC, n_frames)

    def _frame(self, signal: np.ndarray, frame_len: int, hop: int) -> np.ndarray:
        """信號分幀"""
        n_frames = 1 + (len(signal) - frame_len) // hop
        if n_frames <= 0:
            # 信號太短，補零
            padded = np.zeros(frame_len)
            padded[:len(signal)] = signal
            return padded[np.newaxis, :]
        idx = (np.arange(frame_len)[np.newaxis, :] +
               np.arange(n_frames)[:, np.newaxis] * hop)
        idx = np.clip(idx, 0, len(signal) - 1)
        return signal[idx]

    def _get_mel_filterbank(self) -> np.ndarray:
        """建立 Mel 濾波器組（緩存）"""
        if self._mel_fb is not None:
            return self._mel_fb

        def hz2mel(hz): return 2595 * math.log10(1 + hz / 700)
        def mel2hz(mel): return 700 * (10 ** (mel / 2595) - 1)

        mel_lo = hz2mel(FMIN)
        mel_hi = hz2mel(FMAX)
        mel_pts = np.linspace(mel_lo, mel_hi, N_MELS + 2)
        hz_pts  = np.array([mel2hz(m) for m in mel_pts])
        bin_pts = np.floor((N_FFT + 1) * hz_pts / self.sr).astype(int)

        fb = np.zeros((N_MELS, N_FFT // 2 + 1))
        for m in range(1, N_MELS + 1):
            lo, ctr, hi = bin_pts[m-1], bin_pts[m], bin_pts[m+1]
            for k in range(lo, ctr):
                fb[m-1, k] = (k - lo) / (ctr - lo + 1e-10)
            for k in range(ctr, hi):
                fb[m-1, k] = (hi - k) / (hi - ctr + 1e-10)

        self._mel_fb = fb
        return fb

    def _dct(self, x: np.ndarray) -> np.ndarray:
        """Type-II DCT（純 numpy）"""
        N = x.shape[1]
        n = np.arange(N)
        k = np.arange(N)[:, np.newaxis]
        dct_matrix = np.cos(np.pi * k * (2 * n + 1) / (2 * N))
        return x @ dct_matrix.T
