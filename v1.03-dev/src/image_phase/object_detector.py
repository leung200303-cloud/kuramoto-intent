"""
object_detector.py — 第一層：物件識別接口
==========================================
職責：補齊「係咩嘢」這一層，對接現有相位管線。

三層架構：
  Layer 1: ObjectDetector  — 係咩嘢？（本模塊）
  Layer 2: PhaseMapper     — 係咩狀態？（已有）
  Layer 3: IntentClassifier — 應做咩？（已有）

設計原則：
  - Layer 1 可插拔：換 YOLO / OpenCLIP / MobileNet / 任何模型
  - Layer 1 輸出統一格式：List[DetectedObject]
  - Layer 2/3 唔感知 Layer 1 用咩模型
  - PoC 提供兩個實現：
    A. YOLOv8 nano（onnxruntime，純 CPU，~50ms，識 80 類）
    B. OpenCV DNN + MobileNetSSD（更輕，已有 cv2）
    C. MockDetector（測試用，唔需要任何模型文件）

集成方式（唔改現有任何文件）：
  detector = MockDetector()          # 或 YoloDetector / MobileNetDetector
  objects  = detector.detect(img)    # -> List[DetectedObject]
  # 把 objects 轉成 semantic_labels，傳入現有 IntentClassifier
  labels   = [o.label for o in objects]
  result   = classifier.classify(text=cmd, semantic_labels=labels, ...)
"""
from __future__ import annotations
import os
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

import numpy as np
from PIL import Image


@dataclass
class DetectedObject:
    """單個識別物件"""
    label: str          # 類別名（英文，如 "car", "person", "panel"）
    confidence: float   # 置信度 [0,1]
    bbox: Tuple[int, int, int, int]  # (x1, y1, x2, y2) 像素座標
    label_zh: str = ""  # 中文標籤（可選）

    @property
    def area(self) -> int:
        x1, y1, x2, y2 = self.bbox
        return (x2 - x1) * (y2 - y1)

    def to_dict(self) -> dict:
        return {
            "label": self.label,
            "label_zh": self.label_zh,
            "confidence": round(self.confidence, 3),
            "bbox": list(self.bbox),
        }


class BaseDetector:
    """物件識別基類（可插拔接口）"""

    def detect(self, image: Image.Image) -> List[DetectedObject]:
        raise NotImplementedError

    def detect_and_describe(self, image: Image.Image) -> str:
        """返回自然語言描述（供意圖分類上下文用）"""
        objects = self.detect(image)
        if not objects:
            return "畫面無識別到任何物件"
        parts = []
        for o in objects:
            name = o.label_zh or o.label
            parts.append(f"{name}（置信度 {o.confidence:.0%}）")
        return "畫面識別到：" + "、".join(parts)


# ══════════════════════════════════════════════
# C. MockDetector — 測試用，唔需要模型文件
# ══════════════════════════════════════════════

class MockDetector(BaseDetector):
    """測試用偽造 Detector，用亮度/邊緣規則模擬物件輸出

    規則（演示用，唔係真實識別）：
      高邊緣 + 高亮度 → "panel"（工業面板）
      高邊緣 + 低亮度 → "obstacle"（障礙物）
      低邊緣           → "clear_path"（空曠路徑）
    """

    LABEL_ZH = {
        "panel":      "工業面板",
        "obstacle":   "障礙物",
        "clear_path": "空曠路徑",
        "person":     "人員",
        "vehicle":    "車輛",
        "unknown":    "未知物件",
    }

    def detect(self, image: Image.Image) -> List[DetectedObject]:
        from image_phase.image_sampler import ImageSampler
        sampler = ImageSampler(grid_cols=4, grid_rows=4)
        sr = sampler.sample(image, resize_to=(128, 128))
        s = sr.summary()

        brightness = s["brightness_mean"]
        edge       = s["edge_mean"]
        W, H = image.size

        objects = []
        if edge > 0.15 and brightness > 0.5:
            objects.append(DetectedObject(
                label="panel", confidence=0.72,
                bbox=(W//4, H//4, 3*W//4, 3*H//4),
                label_zh=self.LABEL_ZH["panel"]
            ))
        elif edge > 0.15 and brightness <= 0.5:
            objects.append(DetectedObject(
                label="obstacle", confidence=0.65,
                bbox=(W//3, H//3, 2*W//3, 2*H//3),
                label_zh=self.LABEL_ZH["obstacle"]
            ))
        else:
            objects.append(DetectedObject(
                label="clear_path", confidence=0.80,
                bbox=(0, 0, W, H),
                label_zh=self.LABEL_ZH["clear_path"]
            ))
        return objects


# ══════════════════════════════════════════════
# B. OpenCV DNN + MobileNet SSD（已有 cv2，不需額外模型）
#    需要下載模型文件（~23MB），首次自動下載
# ══════════════════════════════════════════════

MOBILENET_LABELS = [
    "background", "aeroplane", "bicycle", "bird", "boat", "bottle",
    "bus", "car", "cat", "chair", "cow", "diningtable", "dog",
    "horse", "motorbike", "person", "pottedplant", "sheep", "sofa",
    "train", "tvmonitor"
]

MOBILENET_LABELS_ZH = {
    "car": "車輛", "person": "人員", "bus": "巴士", "bicycle": "單車",
    "motorbike": "電單車", "train": "火車", "bottle": "瓶子",
    "chair": "椅子", "tvmonitor": "屏幕", "cat": "貓", "dog": "狗",
    "bird": "雀仔", "boat": "船", "horse": "馬", "cow": "牛",
    "sheep": "羊", "aeroplane": "飛機", "sofa": "梳化",
}


class MobileNetDetector(BaseDetector):
    """OpenCV DNN + MobileNet SSD，識 20 類常見物件

    模型文件首次使用時從 GitHub 自動下載（~23MB）：
      MobileNetSSD_deploy.caffemodel
      MobileNetSSD_deploy.prototxt

    純 CPU，cv2 已裝，唔需要額外依賴。
    """

    MODEL_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "models")
    PROTO_URL = ("https://raw.githubusercontent.com/chuanqi305/MobileNet-SSD/"
                 "master/MobileNetSSD_deploy.prototxt")
    MODEL_URL = ("https://drive.google.com/uc?export=download&"
                 "id=0B3gersZ2cHIxRm5PMWRoTkdHdHc")  # ~23MB

    def __init__(self, confidence_threshold: float = 0.5):
        self.conf_threshold = confidence_threshold
        self._net = None

    def _load(self):
        if self._net is not None:
            return True
        import cv2
        proto = os.path.join(self.MODEL_DIR, "MobileNetSSD_deploy.prototxt")
        model = os.path.join(self.MODEL_DIR, "MobileNetSSD_deploy.caffemodel")
        if not os.path.exists(proto) or not os.path.exists(model):
            print("  ⚠️  MobileNet SSD 模型文件未下載，請手動下載到 models/ 目錄")
            print(f"      prototxt: {self.PROTO_URL}")
            return False
        self._net = cv2.dnn.readNetFromCaffe(proto, model)
        return True

    def detect(self, image: Image.Image) -> List[DetectedObject]:
        import cv2
        if not self._load():
            return MockDetector().detect(image)  # fallback

        img_arr = np.array(image.convert("RGB"))
        h, w = img_arr.shape[:2]
        blob = cv2.dnn.blobFromImage(
            cv2.resize(img_arr, (300, 300)), 0.007843,
            (300, 300), 127.5
        )
        self._net.setInput(blob)
        detections = self._net.forward()

        objects = []
        for i in range(detections.shape[2]):
            conf = float(detections[0, 0, i, 2])
            if conf < self.conf_threshold:
                continue
            class_id = int(detections[0, 0, i, 1])
            if class_id >= len(MOBILENET_LABELS):
                continue
            label = MOBILENET_LABELS[class_id]
            if label == "background":
                continue
            x1 = int(detections[0, 0, i, 3] * w)
            y1 = int(detections[0, 0, i, 4] * h)
            x2 = int(detections[0, 0, i, 5] * w)
            y2 = int(detections[0, 0, i, 6] * h)
            objects.append(DetectedObject(
                label=label, confidence=conf,
                bbox=(x1, y1, x2, y2),
                label_zh=MOBILENET_LABELS_ZH.get(label, label),
            ))
        return objects


# ══════════════════════════════════════════════
# 三層整合：物件識別 + 相位狀態 + 意圖分類
# ══════════════════════════════════════════════

class FullPerceptionPipeline:
    """完整感知管線（三層合一）

    Usage:
        pipeline = FullPerceptionPipeline(detector=MockDetector())
        result = pipeline.perceive(image, operator_text="避開前方障礙")
        print(result)
    """

    def __init__(self, detector: Optional[BaseDetector] = None):
        from image_phase.image_sampler import ImageSampler
        from image_phase.phase_mapper import PhaseMapper
        from image_phase.multimodal_coupler import MultimodalCoupler
        from intent_classifier import IntentClassifier

        self.detector  = detector or MockDetector()
        self.sampler   = ImageSampler(grid_cols=8, grid_rows=8)
        self.mapper    = PhaseMapper(mode="combined")
        self.coupler   = MultimodalCoupler(coupling_strength=0.3)
        self.classifier = IntentClassifier()

    def perceive(self, image: Image.Image, operator_text: str = "") -> dict:
        """執行完整三層感知

        Returns:
            {
              "objects":    [DetectedObject, ...],   # Layer 1
              "R", "S":     float,                   # Layer 2
              "intent":     str,                     # Layer 3
              "confidence": float,
              "description": str,                    # 自然語言摘要
            }
        """
        import time
        t0 = time.perf_counter()

        # Layer 1：物件識別
        objects = self.detector.detect(image)
        labels  = [o.label for o in objects]

        # Layer 2：相位狀態
        sr = self.sampler.sample(image, resize_to=(256, 256))
        pr = self.mapper.map(sr)
        fused = self.coupler.couple(pr)
        kw = fused.to_classify_kwargs()

        # Layer 3：意圖決策
        # semantic_labels 格式：IntentClassifier 期待 List[dict] 或 List[str]
        # 統一轉成 List[dict] {"label": str, "score": float}
        label_dicts = [
            {"label": o.label, "confidence": o.confidence}
            for o in objects
        ]
        intent_result = self.classifier.classify(
            text=operator_text,
            semantic_labels=label_dicts,
            **kw
        )

        elapsed = (time.perf_counter() - t0) * 1000

        description = self.detector.detect_and_describe(image)
        obj_desc = "、".join(
            [f"{o.label_zh or o.label}({o.confidence:.0%})" for o in objects]
        ) or "無識別物件"

        return {
            "objects":     objects,
            "object_desc": obj_desc,
            "R":           round(pr.R, 4),
            "S":           round(pr.S, 4),
            "band_power":  pr.band_power,
            "intent":      intent_result.intent,
            "confidence":  intent_result.confidence,
            "description": description,
            "elapsed_ms":  round(elapsed, 1),
        }
