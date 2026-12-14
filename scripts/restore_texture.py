# -*- coding: utf-8 -*-
"""皮肤真实感增强：调色 + 高频纹路回填

1) 先用 colormatch 把整体色调拉回原图（亮度/饱和度）
2) 再把原图的高频细节（皱纹、毛孔、皮肤质感）叠加回去
3) 指甲区域权重低一些，避免把素甲的纹理也糊上去
"""
import argparse
import json
import os
import sys

import cv2
import numpy as np


def skin_mask(img):
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    h, s, v = hsv[:, :, 0].astype(int), hsv[:, :, 1].astype(int), hsv[:, :, 2].astype(int)
    m = ((h < 32) & (s > 25) & (s < 210) & (v > 35)).astype(np.uint8) * 255
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((17, 17), np.uint8), 2)
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((7, 7), np.uint8), 1)
    return m


def restore_texture(orig, gen, strength=0.85, sigma=2.2):
    """把 orig 的高频细节加回 gen"""
    o = orig.astype(np.float32)
    g = gen.astype(np.float32)

    # 高频 = 原图 - 低通
    o_low = cv2.GaussianBlur(o, (0, 0), sigma)
    hf = o - o_low

    # 只在皮肤区回填；指甲区（生成图里高亮/高饱和）降低权重
    sm = skin_mask(orig).astype(np.float32) / 255.0
    sm = cv2.GaussianBlur(sm, (0, 0), 6)

    hsv = cv2.cvtColor(gen, cv2.COLOR_BGR2HSV)
    S = hsv[:, :, 1].astype(np.float32)
    V = hsv[:, :, 2].astype(np.float32)
    nailish = ((S > 70) & (V > 150)).astype(np.float32)
    nailish = cv2.GaussianBlur(nailish, (0, 0), 5)
    w = sm * (1.0 - 0.75 * nailish)
    w = np.clip(w * strength, 0, 1)[..., None]

    out = g + hf * w
    return np.clip(out, 0, 255).astype(np.uint8)


def metrics(orig, gen):
    sm = skin_mask(orig) > 0
    if sm.sum() < 100:
        return {}
    lo = cv2.cvtColor(orig, cv2.COLOR_BGR2LAB)
    lg = cv2.cvtColor(gen, cv2.COLOR_BGR2LAB)
    so = cv2.cvtColor(orig, cv2.COLOR_BGR2HSV)
    sg = cv2.cvtColor(gen, cv2.COLOR_BGR2HSV)
    return {
        "dL": round(float(lg[:, :, 0][sm].mean() - lo[:, :, 0][sm].mean()), 2),
        "dS": round(float(sg[:, :, 1][sm].mean() - so[:, :, 1][sm].mean()), 2),
    }


def sharpness(img):
    sm = skin_mask(img) > 0
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    lap = cv2.Laplacian(g, cv2.CV_64F)
    return float(np.abs(lap[sm]).mean()) if sm.sum() > 100 else 0.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--orig", required=True)
    ap.add_argument("--gen", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--strength", type=float, default=0.85)
    a = ap.parse_args()

    orig = cv2.imread(a.orig)
    gen = cv2.imread(a.gen)
    h, w = orig.shape[:2]
    if gen.shape[:2] != (h, w):
        gen = cv2.resize(gen, (w, h), interpolation=cv2.INTER_LANCZOS4)

    out = restore_texture(orig, gen, a.strength)
    cv2.imwrite(a.out, out)

    rep = {
        "before": metrics(orig, gen),
        "after": metrics(orig, out),
        "sharp_orig": round(sharpness(orig), 2),
        "sharp_gen": round(sharpness(gen), 2),
        "sharp_out": round(sharpness(out), 2),
    }
    print(json.dumps(rep, ensure_ascii=False))


if __name__ == "__main__":
    main()
