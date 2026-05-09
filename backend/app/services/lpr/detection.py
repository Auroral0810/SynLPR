import cv2
import numpy as np
import torch
from ultralytics import YOLO
from app.services.lpr.constants import KPT_SHAPE, KPT_NAMES
import os
import sys

# 兼容旧版 torch：缺少 register_pytree_node 时补齐，避免 torchvision/transformers 导入报错
if hasattr(torch, "utils") and hasattr(torch.utils, "_pytree"):
    _pytree = torch.utils._pytree
    if not hasattr(_pytree, "register_pytree_node") and hasattr(_pytree, "_register_pytree_node"):
        def _compat_register_pytree_node(cls, flatten_fn, unflatten_fn, *args, **kwargs):
            _ = args, kwargs
            return _pytree._register_pytree_node(cls, flatten_fn, unflatten_fn)
        _pytree.register_pytree_node = _compat_register_pytree_node

class PlateDetector:
    def __init__(self, model_path: str, conf_threshold: float = 0.25):
        if not os.path.exists(model_path):
            raise FileNotFoundError(f"YOLO model not found at {model_path}")
        
        try:
            self.model = YOLO(model_path)
        except AttributeError as e:
            if "'C3k2'" in str(e):
                raise RuntimeError(
                    "Failed to load YOLO model due to version mismatch. "
                    "The model requires a newer version of 'ultralytics'. "
                    "Please upgrade by running: pip install --upgrade ultralytics"
                ) from e
            raise e
            
        # Initialize KPT_SHAPE if needed (though ultralytics usually handles this)
        if hasattr(self.model, 'model') and hasattr(self.model.model, 'kpt_shape'):
            self.model.model.kpt_shape = KPT_SHAPE
        self.conf_threshold = conf_threshold

    def detect(self, img_path: str):
        """
        使用YOLO检测车牌区域和关键点
        
        Returns:
            img_bgr: BGR格式原图（与 OpenCV / pipeline_test.py 一致）
            detections: 检测结果列表，每个元素包含 (bbox, conf, cls_name, keypoints, keypoints_conf)
        """
        # 读取图片
        img = cv2.imread(img_path)
        if img is None:
            raise FileNotFoundError(f"无法读取图片: {img_path}")
        
        # YOLO推理（与 pipeline_test.py 一致：直接用 ndarray 输入）
        result = self.model(img, conf=self.conf_threshold, verbose=False)[0]

        if result.boxes is None or len(result.boxes) == 0:
            return img, []

        # 与 choose_best_kpts 一致：按关键点均值置信度选目标，否则取第一个
        best_idx = 0
        if result.keypoints is not None and hasattr(result.keypoints, "conf") and result.keypoints.conf is not None:
            kpt_conf = result.keypoints.conf
            if len(kpt_conf):
                best_idx = int(torch.argmax(kpt_conf.mean(dim=1)).item())

        if best_idx >= len(result.boxes):
            best_idx = 0

        box = result.boxes[best_idx]
        x1, y1, x2, y2 = map(int, box.xyxy[0].cpu().numpy())
        conf = float(box.conf[0].cpu().numpy())
        cls_id = int(box.cls[0].cpu().numpy())
        cls_name = result.names[cls_id]

        keypoints = None
        keypoints_conf = None
        if result.keypoints is not None and len(result.keypoints.xy) > best_idx:
            keypoints = result.keypoints.xy[best_idx].cpu().numpy()
            if hasattr(result.keypoints, "conf") and result.keypoints.conf is not None and len(result.keypoints.conf) > best_idx:
                keypoints_conf = result.keypoints.conf[best_idx].cpu().numpy()

        detection = {
            "bbox": (x1, y1, x2, y2),
            "conf": conf,
            "cls_name": cls_name,
            "keypoints": keypoints,
            "keypoints_conf": keypoints_conf,
        }
        return img, [detection]
