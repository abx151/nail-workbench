# -*- coding: utf-8 -*-
"""挖洞（按参考图甲型）：洞沿指尖方向延长，让模型能画出长甲

与 punch_holes.py 的区别：
  - 洞可以伸出指尖之外（长甲需要的空间）
  - 长度由 aspect 参数控制（1.0=贴合原甲，1.45=明显超出指尖）

用法: python punch_holes_ext.py <手照> <输出png> [aspect] [width_ratio]
"""
import sys, os
import numpy as np
import cv2

# 仓库根目录 = scripts/ 的父目录；可选依赖目录 pylibs_mp 放仓库根或上一级
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _extra in (os.path.join(BASE, "pylibs_mp"), os.path.join(BASE, "..", "pylibs_mp")):
    if os.path.isdir(_extra):
        sys.path.insert(0, _extra)
        break

TIPS = [4, 8, 12, 16, 20]
DIPS = [3, 7, 11, 15, 19]
PIPS = [2, 6, 10, 14, 18]
NAMES = ["thumb", "index", "middle", "ring", "pinky"]


def detect(img):
    import mediapipe as mp
    with mp.solutions.hands.Hands(static_image_mode=True, max_num_hands=1,
                                  min_detection_confidence=0.2, min_tracking_confidence=0.2) as h:
        res = h.process(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
    if not res.multi_hand_landmarks:
        return None
    hh, ww = img.shape[:2]
    return np.array([[p.x * ww, p.y * hh] for p in res.multi_hand_landmarks[0].landmark], np.float64)


def main():
    imgP, outP = sys.argv[1], sys.argv[2]
    aspect = float(sys.argv[3]) if len(sys.argv) > 3 else 1.45
    width_ratio = float(sys.argv[4]) if len(sys.argv) > 4 else 1.15

    img = cv2.imread(imgP)
    h, w = img.shape[:2]
    pts = detect(img)
    if pts is None:
        print("未检测到手"); sys.exit(1)

    holes = np.zeros((h, w), np.uint8)
    rows = []
    for name, tip, dip, pip in zip(NAMES, TIPS, DIPS, PIPS):
        t, d, p = pts[tip], pts[dip], pts[pip]
        v = t - d
        L = float(np.linalg.norm(v))
        if L < 10:
            continue
        u = v / L
        fw = float(np.linalg.norm(d - p)) * 0.46
        if fw < 6:
            fw = L * 0.46
        # 直接按 DIP→TIP 段长定洞：aspect=1.0 贴合原甲，>1 则为长甲
        nail_len = L * aspect
        half_l = nail_len * 0.5
        half_w = max(fw * 0.5 * width_ratio, nail_len * 0.26)
        center = d + u * (nail_len * 0.55)
        ang = float(np.degrees(np.arctan2(u[1], u[0])))
        cv2.ellipse(holes, (int(center[0]), int(center[1])), (int(half_l), int(half_w)), ang, 0, 360, 255, -1)
        over = (np.dot(center - t, u) + half_l) / max(1.0, L)
        rows.append("%s(超出指尖%.0f%%)" % (name, over * 100))

    rgba = cv2.cvtColor(img, cv2.COLOR_BGR2BGRA)
    rgba[:, :, 3] = 255 - holes
    cv2.imwrite(outP, rgba)
    cv2.imwrite(outP.rsplit(".", 1)[0] + "_mask.png", holes)
    print("  ".join(rows))
    print("洞面积:", int((holes > 0).sum()))


if __name__ == "__main__":
    main()
