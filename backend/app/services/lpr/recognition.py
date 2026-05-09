import os
from typing import Literal

import cv2
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

from app.services.lpr.constants import CHARS, BLANK_IDX


FEATURE_INDICES = (2, 6, 10, 22)
CLASS_NUM = BLANK_IDX + 1


class SmallBasicBlock(nn.Module):
    """与 pipeline_test.py 对齐的轻量残差块。"""

    def __init__(self, ch_in: int, ch_out: int):
        super().__init__()
        mid = ch_out // 4
        self.block = nn.Sequential(
            nn.Conv2d(ch_in, mid, kernel_size=1),
            nn.ReLU(inplace=True),
            nn.Conv2d(mid, mid, kernel_size=(3, 1), padding=(1, 0)),
            nn.ReLU(inplace=True),
            nn.Conv2d(mid, mid, kernel_size=(1, 3), padding=(0, 1)),
            nn.ReLU(inplace=True),
            nn.Conv2d(mid, ch_out, kernel_size=1),
        )
        self.shortcut = nn.Conv2d(ch_in, ch_out, kernel_size=1) if ch_in != ch_out else nn.Identity()

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.block(x) + self.shortcut(x)


class PipelineLPRNet(nn.Module):
    """与 pipeline_test.py 完全一致的 LPRNet 主体。"""

    def __init__(
        self,
        class_num: int = CLASS_NUM,
        dropout_rate: float = 0.25,
        lpr_max_len: int = 8,
        phase: Literal["train", "test"] = "test",
    ):
        super().__init__()
        _ = lpr_max_len, phase
        self.class_num = class_num

        self.backbone = nn.Sequential(
            nn.Conv2d(3, 64, kernel_size=3, stride=1, padding=1),
            nn.BatchNorm2d(64),
            nn.ReLU(inplace=True),
            nn.MaxPool2d(kernel_size=3, stride=1, padding=1),
            SmallBasicBlock(64, 128),
            nn.BatchNorm2d(128),
            nn.ReLU(inplace=True),
            nn.MaxPool2d(kernel_size=3, stride=2, padding=1),
            SmallBasicBlock(128, 384),
            nn.BatchNorm2d(384),
            nn.ReLU(inplace=True),
            SmallBasicBlock(384, 384),
            nn.BatchNorm2d(384),
            nn.ReLU(inplace=True),
            nn.MaxPool2d(kernel_size=(4, 2), stride=(4, 2)),
            nn.Dropout(dropout_rate),
            nn.Conv2d(384, 384, kernel_size=(1, 4), stride=1, padding=(0, 0)),
            nn.BatchNorm2d(384),
            nn.ReLU(inplace=True),
            nn.Dropout(dropout_rate),
            nn.Conv2d(384, class_num, kernel_size=(3, 1), stride=1, padding=(0, 0)),
            nn.BatchNorm2d(class_num),
            nn.ReLU(inplace=True),
        )
        self.container = nn.Conv2d(64 + 128 + 384 + class_num, class_num, kernel_size=1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        keep_features = []
        for i, layer in enumerate(self.backbone.children()):
            x = layer(x)
            if i in FEATURE_INDICES:
                keep_features.append(x)

        global_context = [F.adaptive_avg_pool2d(f, (1, 23)) for f in keep_features]
        x = torch.cat(global_context, dim=1)
        x = self.container(x)
        logits = x.squeeze(2).permute(0, 2, 1)
        return logits

class PlateRecognizer:
    def __init__(self, model_path: str, lpr_max_len=8, use_cuda=True):
        if not os.path.exists(model_path):
            raise FileNotFoundError(f"LPRNet model not found at {model_path}")
            
        self.device = torch.device("cuda:0" if use_cuda and torch.cuda.is_available() else "cpu")
        self.lprnet = PipelineLPRNet(class_num=CLASS_NUM, dropout_rate=0.25, phase="test").to(self.device).eval()
        self.lprnet.to(self.device)
        ckpt = torch.load(model_path, map_location=self.device, weights_only=False)
        state = self._extract_state_dict(ckpt)
        state = self._normalize_state_dict_keys(state)
        model_state = self.lprnet.state_dict()
        filtered = {k: v for k, v in state.items() if k in model_state and getattr(v, "shape", None) == model_state[k].shape}
        model_state.update(filtered)
        self.lprnet.load_state_dict(model_state, strict=False)
        self.lprnet.eval()
        self.lprnet_width = 94
        self.lprnet_height = 24

    @staticmethod
    def _extract_state_dict(ckpt):
        """兼容多种 checkpoint 格式。"""
        if isinstance(ckpt, dict):
            if "state_dict" in ckpt and isinstance(ckpt["state_dict"], dict):
                return ckpt["state_dict"]
            if "model" in ckpt and isinstance(ckpt["model"], dict):
                return ckpt["model"]
            # 直接是参数字典（如 OrderedDict）
            if ckpt and all(hasattr(v, "shape") for v in ckpt.values()):
                return ckpt
        return ckpt

    @staticmethod
    def _normalize_state_dict_keys(state):
        """去除常见编译/并行前缀，兼容 v1 权重。"""
        normalized = {}
        for k, v in state.items():
            nk = k
            for prefix in ("module.", "_orig_mod."):
                if nk.startswith(prefix):
                    nk = nk[len(prefix):]
            normalized[nk] = v
        return normalized

    def transform_for_lprnet(self, img):
        """与 pipeline_test.py 一致：BGR->RGB + ImageNet mean/std 归一化。"""
        img = cv2.resize(img, (self.lprnet_width, self.lprnet_height), interpolation=cv2.INTER_LINEAR)
        img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
        mean = np.array([0.485, 0.456, 0.406], dtype=np.float32).reshape(1, 1, 3)
        std = np.array([0.229, 0.224, 0.225], dtype=np.float32).reshape(1, 1, 3)
        img = (img - mean) / std
        img = np.transpose(img, (2, 0, 1))
        return img.astype(np.float32)

    def decode_ctc(self, logits: torch.Tensor) -> str:
        """与 pipeline_test.py 一致的 CTC 贪心解码。"""
        pred_ids = logits.argmax(dim=1)
        decoded = []
        prev = BLANK_IDX
        for idx in pred_ids.tolist():
            if idx != BLANK_IDX and idx != prev and 0 <= idx < len(CHARS):
                decoded.append(CHARS[idx])
            prev = idx
        return "".join(decoded)

    def recognize(self, plate_img):
        """
        使用LPRNet识别车牌号码
        
        Args:
            plate_img: 车牌图像（RGB或BGR，会被调整为LPRNet输入尺寸）
            
        Returns:
            plate_number: 识别的车牌号码字符串
            lprnet_input_rgb: 用于可视化的LPRNet输入图像
        """
        # 输入统一处理为 BGR
        if len(plate_img.shape) == 2:  # 灰度图
            plate_bgr = cv2.cvtColor(plate_img, cv2.COLOR_GRAY2BGR)
        elif plate_img.shape[2] == 3:
            plate_bgr = plate_img
        else:
            plate_bgr = plate_img

        lprnet_input = cv2.resize(plate_bgr, (self.lprnet_width, self.lprnet_height), interpolation=cv2.INTER_LINEAR)
        img_processed = self.transform_for_lprnet(plate_bgr)
        img_tensor = torch.from_numpy(img_processed).unsqueeze(0).to(self.device)

        with torch.no_grad():
            logits = self.lprnet(img_tensor)[0]
        plate_number = self.decode_ctc(logits)
        return plate_number, cv2.cvtColor(lprnet_input, cv2.COLOR_BGR2RGB)

