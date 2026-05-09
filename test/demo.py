"""
批量推理车牌识别 Pipeline，并导出中间结果与标注信息。

推理逻辑：
1. 遍历 data 目录下所有 jpg/png/jpeg 图片（本示例为 5 张）
2. 调用 YOLOv11-pose 检测车牌框与四角关键点
3. 基于四角点进行四边形裁剪 + 透视矫正
4. 调用 LPRNet 识别车牌
5. 保存：
   - 裁剪图（四边形裁剪）
   - 透视变换图
   - 原图标注图（车牌框 + 四角点）
   - YOLO 推理结果（框与关键点）到 JSON 文件
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Literal, Optional

import cv2
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from PIL import Image, ImageDraw, ImageFont
from ultralytics import YOLO

# ---------------------------------------------------------------------------
# 兼容补丁：部分旧版 torch 缺少 register_pytree_node
# 会导致 torchvision -> torch.onnx -> transformers 导入失败
# ---------------------------------------------------------------------------
if hasattr(torch.utils, "_pytree"):
    _pytree = torch.utils._pytree
    if not hasattr(_pytree, "register_pytree_node") and hasattr(_pytree, "_register_pytree_node"):
        def _compat_register_pytree_node(cls, flatten_fn, unflatten_fn, *args, **kwargs):
            _ = args, kwargs
            return _pytree._register_pytree_node(cls, flatten_fn, unflatten_fn)

        _pytree.register_pytree_node = _compat_register_pytree_node

# ---------------------------------------------------------------------------
# 与训练脚本一致的字符集定义
# ---------------------------------------------------------------------------
PROVINCES: list[str] = [
    "皖", "沪", "津", "渝", "冀", "晋", "蒙", "辽", "吉", "黑",
    "苏", "浙", "京", "闽", "赣", "鲁", "豫", "鄂", "湘", "粤",
    "桂", "琼", "川", "贵", "云", "西", "陕", "甘", "青", "宁", "新",
]
ADS: list[str] = [
    "A", "B", "C", "D", "E", "F", "G", "H", "J", "K",
    "L", "M", "N", "P", "Q", "R", "S", "T", "U", "V",
    "W", "X", "Y", "Z", "0", "1", "2", "3", "4", "5",
    "6", "7", "8", "9",
]
CHARS: list[str] = PROVINCES + ADS
BLANK_IDX: int = len(CHARS)
CLASS_NUM: int = BLANK_IDX + 1

# ---------------------------------------------------------------------------
# 默认路径与尺寸
# ---------------------------------------------------------------------------
CODE_ROOT = Path(__file__).resolve().parent
YOLO_MODEL_PATH = str(CODE_ROOT / "weights" / "yolov11-pose.pt")
LPR_MODEL_PATH = str(CODE_ROOT / "weights" / "LPRNet.pt")
CHINESE_FONT_PATH = "/root/autodl-tmp/yolov11-LPRnet/LPRnet/LPRNet_Pytorch-master/data/NotoSansCJK-Regular.ttc"

RECTIFY_W, RECTIFY_H = 440, 140
UPSCALE = 3
LPR_INPUT_W, LPR_INPUT_H = 94, 24

# backbone 中用于多尺度融合的层索引（与训练一致）
FEATURE_INDICES = (2, 6, 10, 22)


class SmallBasicBlock(nn.Module):
    """轻量残差块：1×1 → 3×1 → 1×3 → 1×1，带残差连接。"""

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


class LPRNet(nn.Module):
    """LPRNet：多尺度特征融合，输出 CTC 序列。"""

    def __init__(
        self,
        class_num: int = CLASS_NUM,
        dropout_rate: float = 0.25,
        lpr_max_len: int = 8,  # 保留参数仅为与训练定义一致
        phase: Literal["train", "test"] = "test",  # 保留参数仅为与训练定义一致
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


def load_yolo(model_path: str) -> YOLO:
    return YOLO(model_path)


def load_lprnet(model_path: str, device: torch.device) -> LPRNet:
    model = LPRNet(class_num=CLASS_NUM, dropout_rate=0.25, phase="test").to(device).eval()
    ckpt = torch.load(model_path, map_location=device, weights_only=False)
    state = ckpt.get("state_dict", ckpt.get("model", ckpt))
    state = {k.replace("_orig_mod.", ""): v for k, v in state.items()}

    model_state = model.state_dict()
    filtered = {k: v for k, v in state.items() if k in model_state and v.shape == model_state[k].shape}
    model_state.update(filtered)
    model.load_state_dict(model_state, strict=False)
    return model


def _guess_weight_role(weight_path: str) -> str:
    """
    粗略判断权重用途：
    - "yolo"   : Ultralytics YOLO 权重
    - "lprnet" : LPRNet 权重
    - "unknown": 无法判断
    """
    try:
        ckpt = torch.load(weight_path, map_location="cpu", weights_only=False)
    except Exception:
        return "unknown"

    if not isinstance(ckpt, dict):
        return "unknown"

    model_obj = ckpt.get("model")
    if model_obj is not None and hasattr(model_obj, "to"):
        return "yolo"
    if "state_dict" in ckpt or "val_acc" in ckpt:
        return "lprnet"
    return "unknown"


def resolve_model_paths(yolo_path: str, lpr_path: str) -> tuple[str, str]:
    """根据权重内容自动纠正 YOLO 与 LPRNet 路径（若传反则自动交换）。"""
    yolo_role = _guess_weight_role(yolo_path)
    lpr_role = _guess_weight_role(lpr_path)
    if yolo_role == "lprnet" and lpr_role == "yolo":
        print("检测到权重路径疑似传反，已自动交换 YOLO 与 LPRNet 路径。")
        return lpr_path, yolo_path
    return yolo_path, lpr_path


def detect_plate(yolo: YOLO, image: np.ndarray):
    # 关闭逐图推理日志，避免刷屏
    return yolo(image, verbose=False)[0]


def sort_corners(pts: np.ndarray) -> np.ndarray:
    """将 4 个角点排列为 [左上, 右上, 右下, 左下]。"""
    pts = np.array(pts).reshape(4, 2).astype(np.float32)

    # 基于坐标和/差进行角点分类：
    # tl: x+y 最小, br: x+y 最大, tr: x-y 最大, bl: x-y 最小
    # 相比单纯按 y 分组，在大透视形变下更稳。
    s = pts[:, 0] + pts[:, 1]
    d = pts[:, 0] - pts[:, 1]
    idx = [int(np.argmin(s)), int(np.argmax(d)), int(np.argmax(s)), int(np.argmin(d))]

    # 若出现重复索引（极端情况下可能发生），回退到质心角度排序保证可用性。
    if len(set(idx)) < 4:
        center = pts.mean(axis=0, keepdims=True)
        angles = np.arctan2(pts[:, 1] - center[0, 1], pts[:, 0] - center[0, 0])
        ordered = pts[np.argsort(angles)]  # 按角度环绕排序
        start = int(np.argmin(ordered[:, 0] + ordered[:, 1]))  # 以 tl 作为起点
        ordered = np.roll(ordered, -start, axis=0)
        # 统一为 [tl, tr, br, bl]
        if ordered[1, 0] < ordered[3, 0]:
            ordered = np.array([ordered[0], ordered[3], ordered[2], ordered[1]], dtype=np.float32)
        return ordered.astype(np.float32)

    tl, tr, br, bl = pts[idx[0]], pts[idx[1]], pts[idx[2]], pts[idx[3]]
    return np.float32([tl, tr, br, bl])


def enhance_plate(img: np.ndarray) -> np.ndarray:
    denoised = cv2.fastNlMeansDenoisingColored(img, None, h=6, hColor=6, templateWindowSize=7, searchWindowSize=21)
    lab = cv2.cvtColor(denoised, cv2.COLOR_BGR2LAB)
    l_ch, a, b = cv2.split(lab)
    l_eq = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(4, 4)).apply(l_ch)
    enhanced = cv2.cvtColor(cv2.merge([l_eq, a, b]), cv2.COLOR_LAB2BGR)
    blur = cv2.GaussianBlur(enhanced, (0, 0), sigmaX=1.5)
    return cv2.addWeighted(enhanced, 1.6, blur, -0.6, 0)


def rectify_plate(
    image: np.ndarray,
    src_pts: np.ndarray,
    target_w: int = RECTIFY_W,
    target_h: int = RECTIFY_H,
    upscale: int = UPSCALE,
    enhance: bool = True,
) -> np.ndarray:
    src_pts = sort_corners(src_pts)
    h, w = image.shape[:2]
    up_interp = cv2.INTER_LINEAR if upscale <= 1 else cv2.INTER_LANCZOS4
    image_up = cv2.resize(image, (w * upscale, h * upscale), interpolation=up_interp)
    src_up = src_pts * upscale
    tw, th = target_w * upscale, target_h * upscale
    dst = np.float32([[0, 0], [tw - 1, 0], [tw - 1, th - 1], [0, th - 1]])
    mat = cv2.getPerspectiveTransform(src_up, dst)
    warp_interp = cv2.INTER_LINEAR if upscale <= 1 else cv2.INTER_LANCZOS4
    warped = cv2.warpPerspective(
        image_up,
        mat,
        (tw, th),
        flags=warp_interp,
        borderMode=cv2.BORDER_REPLICATE,
    )
    if enhance:
        warped = enhance_plate(warped)
    return cv2.resize(warped, (target_w, target_h), interpolation=cv2.INTER_AREA)


def preprocess_for_lprnet(img: np.ndarray) -> torch.Tensor:
    """
    与训练脚本验证/测试阶段一致：
    1) BGR -> RGB
    2) resize 到 94x24
    3) ToTensor + ImageNet mean/std normalize
    输出: [1, 3, H, W]
    """
    img = cv2.resize(img, (LPR_INPUT_W, LPR_INPUT_H), interpolation=cv2.INTER_LINEAR)
    img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
    mean = np.array([0.485, 0.456, 0.406], dtype=np.float32).reshape(1, 1, 3)
    std = np.array([0.229, 0.224, 0.225], dtype=np.float32).reshape(1, 1, 3)
    img = (img - mean) / std
    tensor = torch.from_numpy(img.transpose(2, 0, 1)).unsqueeze(0)
    return tensor


def decode_ctc(logits: torch.Tensor) -> str:
    pred_ids = logits.argmax(dim=1)
    decoded = []
    prev = BLANK_IDX
    for idx in pred_ids.tolist():
        if idx != BLANK_IDX and idx != prev and 0 <= idx < len(CHARS):
            decoded.append(CHARS[idx])
        prev = idx
    return "".join(decoded)


def recognize_plate(lprnet: LPRNet, plate_img: np.ndarray, device: torch.device) -> str:
    tensor = preprocess_for_lprnet(plate_img).to(device)
    with torch.no_grad():
        logits = lprnet(tensor)[0]
    return decode_ctc(logits)


def parse_plate_from_filename(file_path: Path) -> Optional[str]:
    """
    从文件名解析可能的真值车牌号：
    - 标准：皖AV518S.jpg
    - 带去重后缀：皖AV518S_1234.jpg
    非车牌命名会返回 None（例如“较远的车牌.jpg”）。
    """
    stem = file_path.stem.strip()
    if not stem:
        return None
    stem = re.sub(r"_\d+$", "", stem)
    # 车牌规则：省份汉字 + 6 位（字母/数字）
    if re.fullmatch(rf"[{''.join(PROVINCES)}][A-Z0-9]{{6}}", stem):
        return stem
    return None


def choose_best_kpts(results) -> Optional[torch.Tensor]:
    """
    从 YOLO 结果中选择一个车牌关键点：
    - 优先按关键点置信度选择（与关键点驱动流程一致）
    - 无关键点置信度时退化为第 1 个
    """
    if results.keypoints is None or len(results.keypoints.xy) == 0:
        return None

    kpts_xy = results.keypoints.xy

    # 关键点置信度（Ultralytics 通常为 [N, K]），按每个目标关键点均值选最佳
    if hasattr(results.keypoints, "conf") and results.keypoints.conf is not None:
        kpt_conf = results.keypoints.conf
        if len(kpt_conf):
            score = kpt_conf.mean(dim=1)
            best_idx = int(torch.argmax(score).item())
            if best_idx < len(kpts_xy):
                return kpts_xy[best_idx]
    return kpts_xy[0]


def crop_from_kpts(image: np.ndarray, pts: np.ndarray, pad: int = 10) -> np.ndarray:
    """
    根据四角关键点进行裁剪：
    1) 先用四边形 mask 抠出车牌区域（严格按关键点）
    2) 再按关键点外接框 + pad 提取 ROI
    3) 输出 BGRA（alpha 来自多边形 mask），背景透明
    """
    h, w = image.shape[:2]
    pts = sort_corners(pts)
    poly = pts.astype(np.int32).reshape(-1, 1, 2)
    mask = np.zeros((h, w), dtype=np.uint8)
    cv2.fillPoly(mask, [poly], 255)

    x1 = max(0, int(np.min(pts[:, 0])) - pad)
    y1 = max(0, int(np.min(pts[:, 1])) - pad)
    x2 = min(w, int(np.max(pts[:, 0])) + pad)
    y2 = min(h, int(np.max(pts[:, 1])) + pad)

    crop_bgr = image[y1:y2, x1:x2]
    crop_alpha = mask[y1:y2, x1:x2]
    if crop_bgr.size == 0:
        return np.zeros((0, 0, 4), dtype=np.uint8)
    return np.dstack([crop_bgr, crop_alpha])


def draw_yolo_annotations(image: np.ndarray, results, pts: Optional[np.ndarray]) -> np.ndarray:
    """绘制 YOLO 框和四角点。"""
    annotated = image.copy()
    if results.boxes is not None and len(results.boxes):
        for box in results.boxes.xyxy:
            x1, y1, x2, y2 = box.cpu().numpy().astype(int)
            cv2.rectangle(annotated, (x1, y1), (x2, y2), (80, 80, 80), 2, cv2.LINE_AA)

    if pts is not None and len(pts) >= 4:
        pts_i = pts.astype(int)
        cv2.polylines(annotated, [pts_i.reshape(-1, 1, 2)], True, (0, 165, 255), 2, cv2.LINE_AA)
        corner_names = ["TL", "TR", "BR", "BL"]
        corner_colors = [(0, 0, 255), (0, 255, 0), (255, 0, 0), (0, 200, 255)]
        for p, c, n in zip(pts_i, corner_colors, corner_names):
            cv2.circle(annotated, tuple(p), 5, c, -1, cv2.LINE_AA)
            cv2.putText(annotated, n, (int(p[0]) + 6, int(p[1]) - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.45, c, 1, cv2.LINE_AA)
    return annotated


def save_debug_stage_images(
    debug_dir: Path,
    image: np.ndarray,
    results,
    pts: Optional[np.ndarray],
    crop: Optional[np.ndarray],
    rectified: Optional[np.ndarray],
    gt: str,
    pred: str,
) -> None:
    """
    分步骤保存调试图：
    1) 原图
    2) YOLO 标注图
    3) 四角点裁剪图
    4) 透视变换图
    5) LPRNet 识别结果图（在透视图上叠字）
    """
    debug_dir.mkdir(parents=True, exist_ok=True)

    original_path = debug_dir / "01_original.jpg"
    yolo_path = debug_dir / "02_yolo_annotated.jpg"
    crop_path = debug_dir / "03_cropped.jpg"
    rectified_path = debug_dir / "04_rectified.jpg"
    lpr_path = debug_dir / "05_lpr_result.jpg"

    cv2.imwrite(str(original_path), image, [cv2.IMWRITE_JPEG_QUALITY, 95])

    annotated = draw_yolo_annotations(image, results, pts)
    cv2.imwrite(str(yolo_path), annotated, [cv2.IMWRITE_JPEG_QUALITY, 95])

    if crop is not None and crop.size > 0:
        cv2.imwrite(str(crop_path), crop, [cv2.IMWRITE_JPEG_QUALITY, 95])

    if rectified is not None and rectified.size > 0:
        cv2.imwrite(str(rectified_path), rectified, [cv2.IMWRITE_JPEG_QUALITY, 95])
        lpr_vis = rectified.copy()
        color = (0, 255, 0) if gt == pred else (0, 0, 255)
        lpr_vis = draw_unicode_text(
            lpr_vis,
            [
                ("GT: " + gt, (10, 6), (255, 255, 255)),
                ("Pred: " + pred, (10, 40), color),
            ],
            font_path=CHINESE_FONT_PATH,
            font_size=34,
        )
        cv2.imwrite(str(lpr_path), lpr_vis, [cv2.IMWRITE_JPEG_QUALITY, 95])
    else:
        # 未检测到时仍给出一张识别结果图，便于排查
        lpr_vis = np.zeros((RECTIFY_H, RECTIFY_W, 3), dtype=np.uint8)
        lpr_vis = draw_unicode_text(
            lpr_vis,
            [
                ("GT: " + gt, (10, 6), (255, 255, 255)),
                ("Pred: " + pred, (10, 40), (0, 0, 255)),
            ],
            font_path=CHINESE_FONT_PATH,
            font_size=34,
        )
        cv2.imwrite(str(lpr_path), lpr_vis, [cv2.IMWRITE_JPEG_QUALITY, 95])


def draw_unicode_text(
    image_bgr: np.ndarray,
    text_items: list[tuple[str, tuple[int, int], tuple[int, int, int]]],
    font_path: str,
    font_size: int = 34,
) -> np.ndarray:
    """
    使用指定 TTF/TTC 字体绘制中文文本。
    text_items: [(text, (x, y), (b, g, r)), ...]
    """
    image_rgb = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)
    pil_img = Image.fromarray(image_rgb)
    draw = ImageDraw.Draw(pil_img)

    try:
        font = ImageFont.truetype(font_path, font_size)
    except OSError:
        font = ImageFont.load_default()

    for text, (x, y), bgr_color in text_items:
        rgb_color = (int(bgr_color[2]), int(bgr_color[1]), int(bgr_color[0]))
        draw.text((x, y), text, font=font, fill=rgb_color)

    out_rgb = np.array(pil_img)
    return cv2.cvtColor(out_rgb, cv2.COLOR_RGB2BGR)


def result_to_dict(results) -> dict:
    """将 YOLO 单图结果转换为可落盘的结构化字典。"""
    out: dict = {"detections": []}
    if results.boxes is None or len(results.boxes) == 0:
        return out

    boxes_xyxy = results.boxes.xyxy.cpu().numpy()
    boxes_conf = results.boxes.conf.cpu().numpy() if results.boxes.conf is not None else None

    kpts_xy = None
    kpts_conf = None
    if results.keypoints is not None and len(results.keypoints.xy):
        kpts_xy = results.keypoints.xy.cpu().numpy()
        if hasattr(results.keypoints, "conf") and results.keypoints.conf is not None:
            kpts_conf = results.keypoints.conf.cpu().numpy()

    det_num = len(boxes_xyxy)
    for i in range(det_num):
        det: dict = {
            "bbox_xyxy": [float(v) for v in boxes_xyxy[i].tolist()],
            "bbox_conf": float(boxes_conf[i]) if boxes_conf is not None else None,
            "keypoints_xy": None,
            "keypoints_conf": None,
        }
        if kpts_xy is not None and i < len(kpts_xy):
            det["keypoints_xy"] = [[float(x), float(y)] for x, y in kpts_xy[i].tolist()]
        if kpts_conf is not None and i < len(kpts_conf):
            det["keypoints_conf"] = [float(v) for v in kpts_conf[i].tolist()]
        out["detections"].append(det)

    return out


def save_infer_outputs(
    out_dir: Path,
    image_path: Path,
    image: np.ndarray,
    results,
    pts: Optional[np.ndarray],
    crop: Optional[np.ndarray],
    rectified: Optional[np.ndarray],
    pred: str,
) -> None:
    """保存单张图的推理产物。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    crops_dir = out_dir / "crops"
    rectified_dir = out_dir / "rectified"
    annotated_dir = out_dir / "annotated"
    yolo_info_dir = out_dir / "yolo_info"
    crops_dir.mkdir(parents=True, exist_ok=True)
    rectified_dir.mkdir(parents=True, exist_ok=True)
    annotated_dir.mkdir(parents=True, exist_ok=True)
    yolo_info_dir.mkdir(parents=True, exist_ok=True)

    stem = image_path.stem
    crop_path = crops_dir / f"{stem}_crop.png"
    rectified_path = rectified_dir / f"{stem}_rectified.jpg"
    annotated_path = annotated_dir / f"{stem}_annotated.jpg"
    yolo_info_path = yolo_info_dir / f"{stem}_yolo_info.json"

    # 1) 保存四边形裁剪图（非框裁剪）
    if crop is not None and crop.size > 0:
        cv2.imwrite(str(crop_path), crop)
    else:
        empty = np.zeros((RECTIFY_H, RECTIFY_W, 4), dtype=np.uint8)
        cv2.imwrite(str(crop_path), empty)

    # 2) 保存透视矫正图
    if rectified is not None and rectified.size > 0:
        cv2.imwrite(str(rectified_path), rectified, [cv2.IMWRITE_JPEG_QUALITY, 95])
    else:
        empty = np.zeros((RECTIFY_H, RECTIFY_W, 3), dtype=np.uint8)
        cv2.imwrite(str(rectified_path), empty, [cv2.IMWRITE_JPEG_QUALITY, 95])

    # 3) 保存原图标注图（车牌框 + 四角点）
    annotated = draw_yolo_annotations(image, results, pts)
    annotated = draw_unicode_text(
        annotated,
        [("Pred: " + pred, (10, 10), (0, 255, 0) if pred != "<未检测到车牌>" else (0, 0, 255))],
        font_path=CHINESE_FONT_PATH,
        font_size=32,
    )
    cv2.imwrite(str(annotated_path), annotated, [cv2.IMWRITE_JPEG_QUALITY, 95])

    # 4) 保存 YOLO 检测框与关键点信息
    info = {
        "image_name": image_path.name,
        "prediction": pred,
        "best_keypoints_xy": None if pts is None else [[float(x), float(y)] for x, y in pts.tolist()],
        "yolo_result": result_to_dict(results),
    }
    with yolo_info_path.open("w", encoding="utf-8") as f:
        json.dump(info, f, ensure_ascii=False, indent=2)


def run_infer(
    data_dir: Path,
    yolo_path: str,
    lpr_path: str,
    out_dir: Path,
    rectify_upscale: int = UPSCALE,
    rectify_enhance: bool = True,
) -> None:
    image_paths = []
    for ext in ("*.jpg", "*.jpeg", "*.png", "*.JPG", "*.JPEG", "*.PNG"):
        image_paths.extend(data_dir.glob(ext))
    image_paths = sorted(image_paths)

    if not image_paths:
        print(f"未在目录中找到图片：{data_dir}")
        return

    out_dir.mkdir(parents=True, exist_ok=True)
    yolo_path, lpr_path = resolve_model_paths(yolo_path, lpr_path)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"推理设备：{device}")
    print("加载模型中...")
    yolo = load_yolo(yolo_path)
    lprnet = load_lprnet(lpr_path, device)
    print(f"推理图片数：{len(image_paths)}")
    print(f"结果输出目录：{out_dir}")
    print("=" * 72)

    ok_count = 0
    no_plate_count = 0
    fail_count = 0

    for img_path in image_paths:
        image = cv2.imread(str(img_path))
        if image is None:
            fail_count += 1
            print(f"[失败] 读图失败: {img_path.name}")
            continue

        results = detect_plate(yolo, image)
        best_kpts = choose_best_kpts(results)

        pts_np = None
        crop = None
        rectified = None
        pred = "<未检测到车牌>"

        if best_kpts is not None and best_kpts.shape[0] >= 4:
            # 统一角点顺序，避免裁剪/透视变换输入点顺序错乱导致的扭曲
            pts_np = sort_corners(best_kpts[:4].cpu().numpy())
            crop = crop_from_kpts(image, pts_np)
            rectified = rectify_plate(
                image,
                pts_np,
                upscale=max(1, int(rectify_upscale)),
                enhance=rectify_enhance,
            )
            pred = recognize_plate(lprnet, rectified, device)
            ok_count += 1
        else:
            no_plate_count += 1

        save_infer_outputs(
            out_dir=out_dir,
            image_path=img_path,
            image=image,
            results=results,
            pts=pts_np,
            crop=crop,
            rectified=rectified,
            pred=pred,
        )
        gt = parse_plate_from_filename(img_path)
        gt_show = gt if gt is not None else "<无真值>"
        print(f"[完成] {img_path.name} | GT={gt_show} | Pred={pred}")

    print("=" * 72)
    print("推理完成")
    print(f"总图片数         : {len(image_paths)}")
    print(f"成功推理         : {ok_count}")
    print(f"未检测到车牌     : {no_plate_count}")
    print(f"读图失败         : {fail_count}")
    print(f"输出目录         : {out_dir}")
    print("=" * 72)


def main() -> None:
    parser = argparse.ArgumentParser(description="批量推理车牌识别并导出中间结果")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path("/Users/auroral/ProjectDevelopment/毕业设计/毕业论文/fig/第五章/图5-2/data"),
        help="待推理图片目录",
    )
    parser.add_argument(
        "--yolo-path",
        type=str,
        default=YOLO_MODEL_PATH,
        help="YOLOv11-pose 权重路径",
    )
    parser.add_argument(
        "--lpr-path",
        type=str,
        default=LPR_MODEL_PATH,
        help="LPRNet 权重路径",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=CODE_ROOT / "outputs",
        help="推理结果输出目录",
    )
    parser.add_argument(
        "--rectify-upscale",
        type=int,
        default=1,
        help="透视变换超分倍率（越大越慢，默认 1）",
    )
    parser.add_argument(
        "--rectify-enhance",
        action="store_true",
        help="启用透视后的图像增强（较慢，默认关闭）",
    )
    parser.add_argument(
        "--fast-mode",
        action="store_true",
        help="快速模式：强制 rectify_upscale=1 且关闭增强",
    )
    args = parser.parse_args()

    if not args.data_dir.is_dir():
        print(f"测试目录不存在：{args.data_dir}")
        return

    rectify_upscale = args.rectify_upscale
    rectify_enhance = args.rectify_enhance
    if args.fast_mode:
        rectify_upscale = 1
        rectify_enhance = False

    run_infer(
        data_dir=args.data_dir,
        yolo_path=args.yolo_path,
        lpr_path=args.lpr_path,
        out_dir=args.out_dir,
        rectify_upscale=rectify_upscale,
        rectify_enhance=rectify_enhance,
    )


if __name__ == "__main__":
    main()
