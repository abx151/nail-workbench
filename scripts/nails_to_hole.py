# -*- coding: utf-8 -*-
"""按你点的每个圈生成挖洞图：长度 = 宽度 × 档位系数

用法: python nails_to_hole.py <手照> <nails.json> <输出rgba.png> [系数K] [外扩px]

nails.json: [{"cx":..,"cy":..,"rx":半长,"ry":半宽,"ang":角度}, ...]

关键：宽度用你框出来的窄边（ry×2），长度 = 宽度 × K，
所以你点多大宽度就多宽，长度不用你判断。
"""
import sys
import json
import numpy as np
import cv2


def rd(p, flags=cv2.IMREAD_COLOR):
    return cv2.imdecode(np.fromfile(p, dtype=np.uint8), flags)


img_p, nails_p, out_p = sys.argv[1], sys.argv[2], sys.argv[3]
K = float(sys.argv[4]) if len(sys.argv) > 4 else 2.2
grow = int(sys.argv[5]) if len(sys.argv) > 5 else 2

img = rd(img_p)
h, w = img.shape[:2]
nails = json.load(open(nails_p, encoding="utf-8"))

m = np.zeros((h, w), np.uint8)
info = []
for n in nails:
    cx, cy = float(n["cx"]), float(n["cy"])
    rx, ry = float(n["rx"]), float(n["ry"])
    ang = float(n["ang"])
    half_w = min(rx, ry)              # 窄边 = 甲宽的一半
    W = half_w * 2.0
    L = W * K
    cv2.ellipse(m, (int(cx), int(cy)), (int(L / 2.0), int(half_w)), ang, 0, 360, 255, -1)
    info.append(f"宽{W:.0f}→长{L:.0f}")

if grow > 0:
    m = cv2.dilate(m, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (grow * 2 + 1, grow * 2 + 1)), 1)

rgba = cv2.cvtColor(img, cv2.COLOR_BGR2BGRA)
rgba[:, :, 3] = 255 - m
cv2.imencode(".png", rgba)[1].tofile(out_p)
print("系数 %.2f: %s" % (K, "  ".join(info)))
print("洞面积 %d" % int((m > 0).sum()))
