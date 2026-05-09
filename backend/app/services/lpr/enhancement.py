import cv2
import numpy as np

class PlateEnhancer:
    @staticmethod
    def _sort_corners(pts):
        """与 demo.py 对齐：和差法排序，异常时回退质心角度排序。"""
        pts = np.array(pts).reshape(4, 2).astype(np.float32)
        s = pts[:, 0] + pts[:, 1]
        d = pts[:, 0] - pts[:, 1]
        idx = [int(np.argmin(s)), int(np.argmax(d)), int(np.argmax(s)), int(np.argmin(d))]

        if len(set(idx)) < 4:
            center = pts.mean(axis=0, keepdims=True)
            angles = np.arctan2(pts[:, 1] - center[0, 1], pts[:, 0] - center[0, 0])
            ordered = pts[np.argsort(angles)]
            start = int(np.argmin(ordered[:, 0] + ordered[:, 1]))
            ordered = np.roll(ordered, -start, axis=0)
            if ordered[1, 0] < ordered[3, 0]:
                ordered = np.array([ordered[0], ordered[3], ordered[2], ordered[1]], dtype=np.float32)
            return ordered.astype(np.float32)

        tl, tr, br, bl = pts[idx[0]], pts[idx[1]], pts[idx[2]], pts[idx[3]]
        return np.float32([tl, tr, br, bl])

    @staticmethod
    def enhance_plate(img_bgr):
        """
        与 pipeline_test.py 对齐的增强逻辑（BGR 输入 / BGR 输出）。
        """
        denoised = cv2.fastNlMeansDenoisingColored(
            img_bgr, None, h=6, hColor=6, templateWindowSize=7, searchWindowSize=21
        )
        lab = cv2.cvtColor(denoised, cv2.COLOR_BGR2LAB)
        l_ch, a, b = cv2.split(lab)
        l_eq = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(4, 4)).apply(l_ch)
        enhanced = cv2.cvtColor(cv2.merge([l_eq, a, b]), cv2.COLOR_LAB2BGR)
        blur = cv2.GaussianBlur(enhanced, (0, 0), sigmaX=1.5)
        return cv2.addWeighted(enhanced, 1.6, blur, -0.6, 0)

    @staticmethod
    def rectify_plate_with_keypoints(img_bgr, keypoints, out_w=440, out_h=140, upscale=1, enhance=True):
        """
        与 pipeline_test.py 对齐：关键点排序 + 透视矫正。
        """
        src_pts = PlateEnhancer._sort_corners(keypoints)
        h, w = img_bgr.shape[:2]
        up_interp = cv2.INTER_LINEAR if upscale <= 1 else cv2.INTER_LANCZOS4
        img_up = cv2.resize(img_bgr, (w * upscale, h * upscale), interpolation=up_interp)
        src_up = src_pts * upscale
        tw, th = out_w * upscale, out_h * upscale
        dst_pts = np.array([
            [0, 0],
            [tw - 1, 0],
            [tw - 1, th - 1],
            [0, th - 1]
        ], dtype=np.float32)
        mat = cv2.getPerspectiveTransform(src_up, dst_pts)
        warp_interp = cv2.INTER_LINEAR if upscale <= 1 else cv2.INTER_LANCZOS4
        warped = cv2.warpPerspective(
            img_up, mat, (tw, th), flags=warp_interp, borderMode=cv2.BORDER_REPLICATE
        )
        if enhance:
            warped = PlateEnhancer.enhance_plate(warped)
        return cv2.resize(warped, (out_w, out_h), interpolation=cv2.INTER_AREA)

    @staticmethod
    def rectify_plate_with_bbox(img_bgr, bbox, out_w=440, out_h=140):
        """
        使用边界框裁剪车牌（当没有关键点时）
        """
        x1, y1, x2, y2 = bbox
        cropped = img_bgr[y1:y2, x1:x2]
        resized = cv2.resize(cropped, (out_w, out_h))
        return resized

