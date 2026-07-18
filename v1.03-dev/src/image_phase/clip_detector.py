"""
clip_detector.py — CLIP 語義標籤識別（Layer 1 升級版）
======================================================
解決問題：固定 N 類嘅 YOLO/MobileNet 超出就唔識，唔通用。

CLIP 方案：
  - 圖像 → 512 維視覺向量
  - 你自己定嘅標籤列表 → 512 維文字向量
  - 點積最高 = 最匹配標籤
  - 標籤可以係任何自然語言：中文、英文、粵語描述都得
  - 唔需要重新訓練，換標籤列表即換識別範疇

延遲：
  - 首次加載模型：~3-8s（下載約 338MB，只需一次）
  - 之後每張圖：~50-150ms（CPU，ViT-B/32）

接口：同 MockDetector / MobileNetDetector 完全一致，插拔替換。
"""
from __future__ import annotations
import os
from typing import List, Optional, Dict
import numpy as np
from PIL import Image

from .object_detector import BaseDetector, DetectedObject


# ── 預設標籤集合（可完全替換）──
DEFAULT_LABELS_EN = [
    # 工業 / 機械人場景
    "industrial control panel",
    "robot arm",
    "conveyor belt",
    "circuit board",
    "warning indicator light",
    "factory floor",
    # 障礙物 / 安全
    "obstacle blocking the path",
    "person standing in the way",
    "vehicle approaching",
    "box on the ground",
    # 環境狀態
    "clear open path",
    "cluttered workspace",
    "dark low light environment",
    "bright well lit environment",
    # 通用物件
    "computer screen with text",
    "computer screen with charts",
    "hand holding an object",
    "door or entrance",
]

DEFAULT_LABELS_ZH: Dict[str, str] = {
    "industrial control panel":      "工業控制面板",
    "robot arm":                      "機械臂",
    "conveyor belt":                  "傳送帶",
    "circuit board":                  "電路板",
    "warning indicator light":        "警示燈",
    "factory floor":                  "廠房地板",
    "obstacle blocking the path":     "路徑障礙物",
    "person standing in the way":     "前方人員",
    "vehicle approaching":            "車輛接近",
    "box on the ground":              "地面箱子",
    "clear open path":                "空曠路徑",
    "cluttered workspace":            "雜亂工作區",
    "dark low light environment":     "低光暗環境",
    "bright well lit environment":    "光線充足環境",
    "computer screen with text":      "文字屏幕",
    "computer screen with charts":    "圖表屏幕",
    "hand holding an object":         "手持物件",
    "door or entrance":               "門口/入口",
}


class CLIPDetector(BaseDetector):
    """CLIP 語義標籤識別器（無限類別，用自然語言定義）

    Usage:
        detector = CLIPDetector()
        # 用默認 18 個工業/機械人標籤
        objects = detector.detect(img)

        # 完全自定義標籤（隨時替換，唔需要重訓練）
        detector.set_labels([
            "a broken machine part",
            "a properly assembled component",
            "sparks or fire hazard",
            "worker wearing safety helmet",
        ])
        objects = detector.detect(img)
    """

    MODEL_NAME = "ViT-B/32"   # 最輕量，~338MB，識別夠用
    # 換更強：ViT-L/14 (~890MB)，或 RN50 (~100MB，速度快但精度低)

    def __init__(
        self,
        labels: Optional[List[str]] = None,
        labels_zh: Optional[Dict[str, str]] = None,
        top_k: int = 3,
        confidence_threshold: float = 0.10,
        device: str = "cpu",
    ):
        self.top_k = top_k
        self.conf_threshold = confidence_threshold
        self.device = device
        self._model = None
        self._preprocess = None

        # 標籤（可隨時替換）
        self._labels    = labels    or DEFAULT_LABELS_EN
        self._labels_zh = labels_zh or DEFAULT_LABELS_ZH

        # 預計算文字向量（換標籤後需重算）
        self._text_features = None
        self._labels_hash   = None

    def set_labels(
        self,
        labels: List[str],
        labels_zh: Optional[Dict[str, str]] = None,
    ):
        """換標籤列表，唔需要重新加載模型"""
        self._labels     = labels
        self._labels_zh  = labels_zh or {}
        self._text_features = None  # 強制重算
        print(f"  [CLIP] 標籤更新：{len(labels)} 個")

    def _load_model(self):
        """懶加載模型（首次 detect 時觸發）"""
        if self._model is not None:
            return
        import clip, torch
        print(f"  [CLIP] 加載模型 {self.MODEL_NAME}…（首次約 3-8s）")
        self._model, self._preprocess = clip.load(
            self.MODEL_NAME, device=self.device, jit=False
        )
        self._model.eval()
        print(f"  [CLIP] 模型就緒")

    def _get_text_features(self):
        """獲取文字向量（緩存，換標籤才重算）"""
        import clip, torch
        cur_hash = hash(tuple(self._labels))
        if self._text_features is not None and self._labels_hash == cur_hash:
            return self._text_features

        # 每個標籤包裝成 prompt
        prompts = [f"a photo of {label}" for label in self._labels]
        tokens  = clip.tokenize(prompts).to(self.device)
        with torch.no_grad():
            feats = self._model.encode_text(tokens)
            feats = feats / feats.norm(dim=-1, keepdim=True)  # 正規化

        self._text_features = feats
        self._labels_hash   = cur_hash
        return feats

    def detect(self, image: Image.Image) -> List[DetectedObject]:
        """
        Args:
            image: PIL Image（任意尺寸，自動 resize）
        Returns:
            top_k 個匹配標籤，按置信度降序
        """
        import torch
        self._load_model()
        W, H = image.size

        # 圖像向量
        img_input = self._preprocess(image.convert("RGB")).unsqueeze(0).to(self.device)
        with torch.no_grad():
            img_feats = self._model.encode_image(img_input)
            img_feats = img_feats / img_feats.norm(dim=-1, keepdim=True)

        # 計算相似度（softmax over 標籤）
        text_feats  = self._get_text_features()
        similarity  = (100.0 * img_feats @ text_feats.T).softmax(dim=-1)
        probs       = similarity[0].cpu().numpy()

        # 取 top_k
        top_indices = np.argsort(probs)[::-1][:self.top_k]
        objects = []
        for idx in top_indices:
            conf  = float(probs[idx])
            if conf < self.conf_threshold:
                continue
            label = self._labels[idx]
            objects.append(DetectedObject(
                label=label,
                confidence=conf,
                bbox=(0, 0, W, H),   # CLIP 唔輸出 bbox，用全圖
                label_zh=self._labels_zh.get(label, label),
            ))

        return objects

    def zero_shot_classify(
        self,
        image: Image.Image,
        question: str,
        choices: List[str],
    ) -> tuple:
        """零樣本問答：「呢幅圖係A定係B？」

        Args:
            question: 描述問題，如「係咩類型嘅環境」
            choices:  選項列表，如 ["危險環境", "安全環境"]
        Returns:
            (最佳選項, 置信度)
        """
        import clip, torch
        self._load_model()

        prompts = [f"{question}: {c}" for c in choices]
        tokens  = clip.tokenize(prompts).to(self.device)

        img_input = self._preprocess(image.convert("RGB")).unsqueeze(0).to(self.device)
        with torch.no_grad():
            img_feats  = self._model.encode_image(img_input)
            text_feats = self._model.encode_text(tokens)
            img_feats  = img_feats  / img_feats.norm(dim=-1, keepdim=True)
            text_feats = text_feats / text_feats.norm(dim=-1, keepdim=True)
            sim = (100.0 * img_feats @ text_feats.T).softmax(dim=-1)

        probs   = sim[0].cpu().numpy()
        best_i  = int(np.argmax(probs))
        return choices[best_i], float(probs[best_i])
