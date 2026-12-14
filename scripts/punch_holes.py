"""关键实验：挖洞 + 透明背景 inpainting
- 用 MediaPipe 算出指甲椭圆，把该区域挖成透明
- 让模型只填这块，其他像素不动
- 验证：非洞区域是否 100% 保留
"""
import sys, os, json
import numpy as np
import cv2

# 仓库根目录 = scripts/ 的父目录；可选依赖目录 pylibs_mp 放仓库根或上一级
_HERE = os.path.dirname(os.path.abspath(__file__))
for _extra in (os.path.join(_HERE, "..", "pylibs_mp"), os.path.join(_HERE, "..", "..", "pylibs_mp")):
    if os.path.isdir(_extra):
        sys.path.insert(0, _extra)
        break

TIPS = [4, 8, 12, 16, 20]
DIPS = [3, 7, 11, 15, 19]
PIPS = [2, 6, 10, 14, 18]


def detect(img):
    import mediapipe as mp
    with mp.solutions.hands.Hands(static_image_mode=True, max_num_hands=1,
                                  min_detection_confidence=0.2, min_tracking_confidence=0.2) as h:
        res = h.process(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
    if not res.multi_hand_landmarks:
        return None
    hh, ww = img.shape[:2]
    return np.array([[p.x * ww, p.y * hh] for p in res.multi_hand_landmarks[0].landmark], np.float64)


def punch(img, start=0.03, length=1.03, width_ratio=0.50, grow=1.04):
    pts = detect(img)
    if pts is None:
        return None
    h, w = img.shape[:2]
    rgba = cv2.cvtColor(img, cv2.COLOR_BGR2BGRA)
    mask = np.zeros((h, w), np.uint8)
    for tip, dip, pip in zip(TIPS, DIPS, PIPS):
        t, d, p = pts[tip], pts[dip], pts[pip]
        v = t - d
        L = float(np.linalg.norm(v))
        if L < 10:
            continue
        u = v / L
        fw = float(np.linalg.norm(d - p)) * width_ratio
        if fw < 6:
            fw = L * 0.55
        c = d + u * (start * L + length * L * 0.5)
        hl = length * L * 0.5 * grow
        hw = fw * 0.5 * grow
        ang = float(np.degrees(np.arctan2(u[1], u[0])))
        cv2.ellipse(mask, (int(c[0]), int(c[1])), (int(hl), max(3, int(hw))), ang, 0, 360, 255, -1)
    rgba[:, :, 3] = 255 - mask      # 指甲区域透明
    return rgba, int((mask > 0).sum())


if __name__ == "__main__":
    src, out = sys.argv[1], sys.argv[2]
    img = cv2.imread(src)
    rgba, area = punch(img)
    if rgba is None:
        print("未检测到手"); sys.exit(1)
    cv2.imwrite(out, rgba)
    print("洞面积:", area, "->", out)
