"""
批量测试车牌识别 Pipeline 准确率。

评测逻辑：
1. 遍历测试目录下所有 jpg/png/jpeg 图片
2. 从文件名解析真值车牌（支持 dataset_process.py 的重名后缀，如 粤B12345_4821.jpg）
3. 调用 YOLO 检测 + 透视矫正 + LPRNet 识别
4. 统计整体准确率并输出错误样本
"""

from __future__ import annotations

import argparse
import re
import time
from pathlib import Path
from typing import Literal, Optional

import cv2
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from PIL import Image, ImageDraw, ImageFont
from tqdm import tqdm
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
YOLO_MODEL_PATH = "/Users/auroral/ProjectDevelopment/毕业设计/毕业论文/fig/weights/LPRNet.pt"
LPR_MODEL_PATH = "/Users/auroral/ProjectDevelopment/毕业设计/毕业论文/fig/weights/yolov11-pose.pt"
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


def detect_plate(yolo: YOLO, image: np.ndarray):
    # 关闭逐图推理日志，避免刷屏
    return yolo(image, verbose=False)[0]


def sort_corners(pts: np.ndarray) -> np.ndarray:
    """将 4 个角点排列为 [左上, 右上, 右下, 左下]。"""
    pts = np.array(pts).reshape(4, 2).astype(np.float32)
    top, bottom = pts[np.argsort(pts[:, 1])][:2], pts[np.argsort(pts[:, 1])][2:]
    tl, tr = top[np.argsort(top[:, 0])]
    bl, br = bottom[np.argsort(bottom[:, 0])]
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
    从文件名解析真值车牌号：
    - 标准：皖AV518S.jpg
    - 带去重后缀：皖AV518S_1234.jpg
    """
    stem = file_path.stem.strip()
    if not stem:
        return None
    return re.sub(r"_\d+$", "", stem)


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
    2) 再按关键点外接框 + pad 提取 ROI，便于可视化
    """
    h, w = image.shape[:2]
    poly = pts.astype(np.int32).reshape(-1, 1, 2)
    mask = np.zeros((h, w), dtype=np.uint8)
    cv2.fillPoly(mask, [poly], 255)
    masked = cv2.bitwise_and(image, image, mask=mask)

    x1 = max(0, int(np.min(pts[:, 0])) - pad)
    y1 = max(0, int(np.min(pts[:, 1])) - pad)
    x2 = min(w, int(np.max(pts[:, 0])) + pad)
    y2 = min(h, int(np.max(pts[:, 1])) + pad)
    return masked[y1:y2, x1:x2]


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


def run_single_debug(
    image_path: Path,
    yolo,
    lprnet,
    device: torch.device,
    debug_out: Path,
    rectify_upscale: int = UPSCALE,
    rectify_enhance: bool = True,
) -> None:
    """对单张图片执行完整流程并导出分步骤调试图。"""
    gt = parse_plate_from_filename(image_path) or "<unknown>"
    image = cv2.imread(str(image_path))
    if image is None:
        print(f"调试失败：无法读取图片 {image_path}")
        return

    pred = "<未检测到车牌>"
    pts_np = None
    crop = None
    rectified = None

    results = detect_plate(yolo, image)
    best_kpts = choose_best_kpts(results)
    if best_kpts is not None and best_kpts.shape[0] >= 4:
        pts_np = best_kpts[:4].cpu().numpy()
        crop = crop_from_kpts(image, pts_np)
        rectified = rectify_plate(
            image,
            pts_np,
            upscale=max(1, int(rectify_upscale)),
            enhance=rectify_enhance,
        )
        pred = recognize_plate(lprnet, rectified, device)

    save_debug_stage_images(debug_out, image, results, pts_np, crop, rectified, gt, pred)
    print(f"调试图目录已保存：{debug_out}")
    print(f"调试结果：GT={gt} | Pred={pred}")


def run_eval(
    data_dir: Path,
    yolo_path: str,
    lpr_path: str,
    save_wrong: Optional[Path] = None,
    debug_image: Optional[Path] = None,
    debug_out: Optional[Path] = None,
    debug_only: bool = False,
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

    if save_wrong is not None:
        save_wrong.mkdir(parents=True, exist_ok=True)

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"评测设备：{device}")
    print("加载模型中...")
    yolo = load_yolo(yolo_path)
    lprnet = load_lprnet(lpr_path, device)

    if debug_image is not None:
        if not debug_image.is_file():
            print(f"调试图片不存在：{debug_image}")
        else:
            out_path = debug_out or (Path("debug_outputs") / f"{debug_image.stem}_debug")
            run_single_debug(
                debug_image,
                yolo,
                lprnet,
                device,
                out_path,
                rectify_upscale=rectify_upscale,
                rectify_enhance=rectify_enhance,
            )
            if debug_only:
                return

    total = len(image_paths)
    correct = 0
    invalid_name = 0
    read_fail = 0
    no_plate = 0
    evaluated = 0

    wrong_details: list[tuple[str, str, str]] = []
    auto_debug_done = False
    yolo_time_sum = 0.0
    rectify_time_sum = 0.0
    lpr_time_sum = 0.0
    sample_time_sum = 0.0

    pbar = tqdm(image_paths, desc="评测进度")
    for img_path in pbar:
        sample_t0 = time.perf_counter()
        gt = parse_plate_from_filename(img_path)
        if not gt:
            invalid_name += 1
            cur_acc = (correct / evaluated * 100.0) if evaluated > 0 else 0.0
            pbar.set_postfix(acc=f"{cur_acc:.2f}%", done=evaluated, no_plate=no_plate)
            continue

        image = cv2.imread(str(img_path))
        if image is None:
            read_fail += 1
            wrong_details.append((img_path.name, gt, "<读图失败>"))
            evaluated += 1
            cur_acc = (correct / evaluated * 100.0) if evaluated > 0 else 0.0
            pbar.set_postfix(acc=f"{cur_acc:.2f}%", done=evaluated, no_plate=no_plate)
            continue

        t0 = time.perf_counter()
        results = detect_plate(yolo, image)
        yolo_ms = (time.perf_counter() - t0) * 1000.0
        best_kpts = choose_best_kpts(results)
        if best_kpts is None or best_kpts.shape[0] < 4:
            no_plate += 1
            wrong_details.append((img_path.name, gt, "<未检测到车牌>"))
            evaluated += 1
            yolo_time_sum += yolo_ms
            sample_time_sum += time.perf_counter() - sample_t0

            cur_acc = (correct / evaluated * 100.0) if evaluated > 0 else 0.0
            avg_yolo = yolo_time_sum / max(evaluated, 1)
            avg_rect = rectify_time_sum / max(evaluated, 1)
            avg_lpr = lpr_time_sum / max(evaluated, 1)
            pbar.set_postfix(
                acc=f"{cur_acc:.2f}%",
                done=evaluated,
                no_plate=no_plate,
                yolo_ms=f"{avg_yolo:.1f}",
                rect_ms=f"{avg_rect:.1f}",
                lpr_ms=f"{avg_lpr:.1f}",
            )
            continue

        pts = best_kpts[:4].cpu().numpy()
        t1 = time.perf_counter()
        crop = crop_from_kpts(image, pts)
        rectified = rectify_plate(
            image,
            pts,
            upscale=max(1, int(rectify_upscale)),
            enhance=rectify_enhance,
        )
        rectify_ms = (time.perf_counter() - t1) * 1000.0

        t2 = time.perf_counter()
        pred = recognize_plate(lprnet, rectified, device)
        lpr_ms = (time.perf_counter() - t2) * 1000.0

        evaluated += 1
        yolo_time_sum += yolo_ms
        rectify_time_sum += rectify_ms
        lpr_time_sum += lpr_ms
        sample_time_sum += time.perf_counter() - sample_t0

        if pred == gt:
            correct += 1
        else:
            wrong_details.append((img_path.name, gt, pred))
            if save_wrong is not None:
                save_path = save_wrong / img_path.name
                cv2.imwrite(str(save_path), image)

        # 全量评测时，自动导出第一张“检出车牌”的样本调试目录
        if not debug_only and debug_image is None and not auto_debug_done:
            out_path = debug_out or (Path("debug_outputs") / "first_sample_debug")
            save_debug_stage_images(out_path, image, results, pts, crop, rectified, gt, pred)
            print(f"\n首张样本调试目录已保存：{out_path}")
            auto_debug_done = True

        cur_acc = (correct / evaluated * 100.0) if evaluated > 0 else 0.0
        avg_yolo = yolo_time_sum / max(evaluated, 1)
        avg_rect = rectify_time_sum / max(evaluated, 1)
        avg_lpr = lpr_time_sum / max(evaluated, 1)
        avg_total = (sample_time_sum / max(evaluated, 1)) * 1000.0
        pbar.set_postfix(
            acc=f"{cur_acc:.2f}%",
            done=evaluated,
            no_plate=no_plate,
            yolo_ms=f"{avg_yolo:.1f}",
            rect_ms=f"{avg_rect:.1f}",
            lpr_ms=f"{avg_lpr:.1f}",
            total_ms=f"{avg_total:.1f}",
        )

    valid_total = total - invalid_name
    acc = (correct / valid_total * 100.0) if valid_total > 0 else 0.0

    print("\n" + "=" * 72)
    print("评测完成")
    print(f"总图片数               : {total}")
    print(f"文件名解析失败(跳过)   : {invalid_name}")
    print(f"有效评测样本数         : {valid_total}")
    print(f"预测正确数             : {correct}")
    print(f"整体准确率             : {acc:.2f}%")
    print(f"读图失败数             : {read_fail}")
    print(f"未检测到车牌数         : {no_plate}")
    print(f"预测错误数             : {len(wrong_details) - read_fail - no_plate}")
    if evaluated > 0:
        avg_yolo = yolo_time_sum / evaluated
        avg_rect = rectify_time_sum / evaluated
        avg_lpr = lpr_time_sum / evaluated
        avg_total = (sample_time_sum / evaluated) * 1000.0
        print("-" * 72)
        print("阶段平均耗时（ms/张）")
        print(f"YOLOv11-pose           : {avg_yolo:.2f}")
        print(f"裁剪+投射变换          : {avg_rect:.2f}")
        print(f"LPRNet                 : {avg_lpr:.2f}")
        print(f"端到端总耗时           : {avg_total:.2f}")
        if avg_total > 0:
            print(f"吞吐率                 : {1000.0 / avg_total:.2f} FPS")
    print("=" * 72)

    if wrong_details:
        print("\n错误样本示例（最多显示前 20 条）：")
        for name, gt, pred in wrong_details[:20]:
            print(f"- {name} | GT: {gt} | Pred: {pred}")

    if save_wrong is not None:
        print(f"\n错误原图已保存到：{save_wrong}")
    if not auto_debug_done and debug_image is None and not debug_only:
        print("\n提示：本次评测没有任何样本检测出车牌，因此未生成首张调试目录。")


def main() -> None:
    parser = argparse.ArgumentParser(description="批量评测车牌识别 pipeline 准确率")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path("/Users/auroral/ProjectDevelopment/毕业设计/毕业论文/fig/第五章/图5-2/data"),
        help="测试图片目录（默认使用 dataset_process.py 的输出目录）",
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
        "--save-wrong-dir",
        type=Path,
        default=None,
        help="可选：保存预测错误样本原图的目录",
    )
    parser.add_argument(
        "--debug-image",
        type=Path,
        default=None,
        help="可选：指定一张图片输出流程调试目录（原图/YOLO标注/裁剪/透视/LPR结果）",
    )
    parser.add_argument(
        "--debug-out",
        type=Path,
        default=None,
        help="可选：调试图输出目录（默认 debug_outputs/<图片名>_debug）",
    )
    parser.add_argument(
        "--debug-only",
        action="store_true",
        help="仅输出调试图，不执行全量评测",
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

    run_eval(
        data_dir=args.data_dir,
        yolo_path=args.yolo_path,
        lpr_path=args.lpr_path,
        save_wrong=args.save_wrong_dir,
        debug_image=args.debug_image,
        debug_out=args.debug_out,
        debug_only=args.debug_only,
        rectify_upscale=rectify_upscale,
        rectify_enhance=rectify_enhance,
    )


if __name__ == "__main__":
    main()
