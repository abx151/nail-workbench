# -*- coding: utf-8 -*-
"""从人工遮罩生成挖洞图：长度按「宽度 × 档位系数」重算，不再沿用你点的长度

用法: python mask_to_hole.py <手照> <遮罩png> <输出rgba.png> [外扩px] [系数K]

逻辑：
  1. 遮罩里每片甲：取最小外接矩形 → 得到宽度 W（短边）和朝向
  2. 目标长度 L = W × K   （K 由档位决定：短 1.8 / 中 2.2 / 长 2.6）
  3. 以甲根（远离指尖的那一端）为锚点，沿原朝向重建一个长 L、宽 W 的圆角形
     —— 所以你点的位置和宽度保留，长度由系数决定
  4. K 不传时退回旧行为：完全按你点的形状
"""
import sys
import numpy as np
import cv2


def rd(p, flags=cv2.IMREAD_COLOR):
    return cv2.imdecode(np.fromfile(p, dtype=np.uint8), flags)


img_p, mask_p, out_p = sys.argv[1], sys.argv[2], sys.argv[3]
grow = int(sys.argv[4]) if len(sys.argv) > 4 else 2
K = float(sys.argv[5]) if len(sys.argv) > 5 else 0.0

img = rd(img_p)
mask = rd(mask_p, cv2.IMREAD_GRAYSCALE)
h, w = img.shape[:2]
if mask.shape[:2] != (h, w):
    mask = cv2.resize(mask, (w, h), interpolation=cv2.INTER_NEAREST)

m0 = (mask > 127).astype(np.uint8)

if K > 0:
    n, lab, st, cen = cv2.connectedComponentsWithStats(m0, 8)
    m = np.zeros((h, w), np.uint8)
    info = []
    for i in range(1, n):
        if st[i, 4] < 200:
            continue
        blob = (lab == i).astype(np.uint8)
        cnts, _ = cv2.findContours(blob, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not cnts:
            continue
        c = max(cnts, key=cv2.contourArea)
        (cx, cy), (rw, rh), ang = cv2.minAreaRect(c)
        W = min(rw, rh)          # 甲宽
        L = max(rw, rh)          # 你点出来的长度（只用来判断朝向）
        # 朝向：长边的方向
        if rw >= rh:
            u = np.array([np.cos(np.radians(ang)), np.sin(np.radians(ang))])
        else:
            u = np.array([-np.sin(np.radians(ang)), np.cos(np.radians(ang))])

        # 甲根：把 blob 投影到 u 上，取较小的一端作为根（靠近手掌）
        pts = c.reshape(-1, 2).astype(np.float64)
        proj = pts @ u
        p_min, p_max = proj.min(), proj.max()
        base = pts[np.argmin(proj)]          # 一端
        tip = pts[np.argmax(proj)]           # 另一端

        # 决定哪端是甲根：距离图像中心更近的那端通常是甲根（手指朝外）
        dc_base = np.hypot(*(base - np.array([w / 2, h / 2])))
        dc_tip = np.hypot(*(tip - np.array([w / 2, h / 2])))
        if dc_tip < dc_base:
            base, tip = tip, base
            u = -u

        target_L = W * K
        center = base + u * (target_L / 2.0)
        ang_deg = float(np.degrees(np.arctan2(u[1], u[0])))
        half_l = target_L / 2.0
        half_w = W / 2.0
        cv2.ellipse(m, (int(center[0]), int(center[1])), (int(half_l), int(half_w)),
                    ang_deg, 0, 360, 255, -1)
        info.append(f"W={W:.0f} → L={target_L:.0f}")
    m = (m > 0).astype(np.uint8) * 255
    print("按系数 %.2f 重算长度: %s" % (K, "  ".join(info)))
else:
    m = m0 * 255
    print("沿用你点的形状")

if grow > 0:
    m = cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (grow * 2 + 1, grow * 2 + 1)), 1)

rgba = cv2.cvtColor(img, cv2.COLOR_BGR2BGRA)
rgba[:, :, 3] = 255 - m
ok, buf = cv2.imencode(".png", rgba)
buf.tofile(out_p)
print("洞面积 %d" % int((m > 0).sum()))
