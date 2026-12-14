# -*- coding: utf-8 -*-
"""可复用的「生成图皮肤调色」模块

用法：
    python colormatch.py --orig 原图.jpg --gen 生成图.png --out 输出.png [--report]

原理：
1. 用「生成图 - 原图」的差异定位被改动区域（指甲）
2. 反选 + 肤色筛选 = 皮肤区
3. 皮肤区做 Lab 统计匹配（均值/标准差）
4. 再做 HSV 饱和度匹配（迭代）
5. 只在皮肤区施加，指甲区权重 0，边界羽化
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
    m = ((h < 30) & (s > 30) & (s < 200) & (v > 40)).astype(np.uint8) * 255
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8), 2)
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((9, 9), np.uint8), 1)
    return m


def match_skin_tone(orig, gen, diff_thr=40, verbose=True):
    """orig / gen: BGR ndarray（尺寸可不同，会按 orig 对齐）"""
    h, w = orig.shape[:2]
    if gen.shape[:2] != (h, w):
        gen = cv2.resize(gen, (w, h), interpolation=cv2.INTER_LANCZOS4)

    diff = np.abs(gen.astype(np.int16) - orig.astype(np.int16)).max(axis=2).astype(np.uint8)
    nail = (diff > diff_thr).astype(np.uint8) * 255
    nail = cv2.dilate(nail, np.ones((15, 15), np.uint8), 2)
    nail = cv2.morphologyEx(nail, cv2.MORPH_CLOSE, np.ones((21, 21), np.uint8), 2)

    sm = skin_mask(gen)
    skin_only = cv2.bitwise_and(sm, cv2.bitwise_not(nail))
    skin_only = cv2.erode(skin_only, np.ones((11, 11), np.uint8), 1)
    if int((skin_only > 0).sum()) < 3000:
        if verbose:
            print("[warn] 皮肤区太小，跳过调色")
        return gen, {"skipped": True}

    wgt = cv2.GaussianBlur(skin_only, (0, 0), 9).astype(np.float32) / 255.0
    sel = skin_only > 0

    lab_o = cv2.cvtColor(orig, cv2.COLOR_BGR2LAB).astype(np.float32)
    lab_g = cv2.cvtColor(gen, cv2.COLOR_BGR2LAB).astype(np.float32)
    matched = lab_g.copy()
    for c in range(3):
        mo, so = lab_o[:, :, c][sel].mean(), lab_o[:, :, c][sel].std() + 1e-6
        mg, sg = lab_g[:, :, c][sel].mean(), lab_g[:, :, c][sel].std() + 1e-6
        ratio = float(np.clip(so / sg, 0.75, 1.33))
        matched[:, :, c] = (lab_g[:, :, c] - mg) * ratio + mo
        if verbose:
            print("  Lab[%d] 原图 μ=%.1f σ=%.1f | 生成 μ=%.1f σ=%.1f | 比例 %.2f" % (c, mo, so, mg, sg, ratio))
    matched = np.clip(matched, 0, 255)
    out_lab = lab_g * (1 - wgt[..., None]) + matched * wgt[..., None]
    result = cv2.cvtColor(np.clip(out_lab, 0, 255).astype(np.uint8), cv2.COLOR_LAB2BGR)

    # HSV 饱和度匹配
    hsv_o = cv2.cvtColor(orig, cv2.COLOR_BGR2HSV).astype(np.float32)
    hsv_r = cv2.cvtColor(result, cv2.COLOR_BGR2HSV).astype(np.float32)
    So = hsv_o[:, :, 1][sel].mean()
    for _ in range(2):
        Sr = hsv_r[:, :, 1][sel].mean()
        ratio_s = float(np.clip(So / max(Sr, 1e-3), 0.7, 1.4))
        hsv_r[:, :, 1] = hsv_r[:, :, 1] * (1 - wgt) + np.clip(hsv_r[:, :, 1] * ratio_s, 0, 255) * wgt
    result = cv2.cvtColor(np.clip(hsv_r, 0, 255).astype(np.uint8), cv2.COLOR_HSV2BGR)

    # 第三步：亮度直方图匹配（修「阴影被提亮」）
    result = hist_match_l(result, orig, wgt)

    rep = {"skipped": False, "skin_ratio": round(float((skin_only > 0).sum()) / (h * w), 4)}
    return result, rep


def hist_match_l(src_bgr, ref_bgr, wgt):
    """把 src 的 L 通道直方图对齐到 ref（只在权重区生效）"""
    lab_s = cv2.cvtColor(src_bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    lab_r = cv2.cvtColor(ref_bgr, cv2.COLOR_BGR2LAB)
    Ls = lab_s[:, :, 0]
    Lr = lab_r[:, :, 0]
    m = wgt > 0.35
    if m.sum() < 2000:
        return src_bgr
    hs = np.bincount(np.clip(Ls[m], 0, 255).astype(np.uint8), minlength=256).astype(np.float64)
    hr = np.bincount(Lr[m], minlength=256).astype(np.float64)
    cs = np.cumsum(hs) / hs.sum()
    cr = np.cumsum(hr) / hr.sum()
    lut = np.interp(cs, cr, np.arange(256)).astype(np.float32)
    Lm = lut[np.clip(Ls, 0, 255).astype(np.uint8)]
    lab_s[:, :, 0] = Ls * (1 - wgt) + Lm * wgt
    return cv2.cvtColor(np.clip(lab_s, 0, 255).astype(np.uint8), cv2.COLOR_LAB2BGR)


def metrics(orig, gen):
    def st(im):
        lab = cv2.cvtColor(im, cv2.COLOR_BGR2LAB)
        hsv = cv2.cvtColor(im, cv2.COLOR_BGR2HSV)
        sm = skin_mask(im) > 0
        if sm.sum() < 100:
            return 0.0, 0.0
        return float(lab[:, :, 0][sm].mean()), float(hsv[:, :, 1][sm].mean())

    Lo, So = st(orig)
    Lg, Sg = st(gen)
    return {"orig_L": round(Lo, 2), "orig_S": round(So, 2),
            "gen_L": round(Lg, 2), "gen_S": round(Sg, 2),
            "dL": round(Lg - Lo, 2), "dS": round(Sg - So, 2)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--orig", required=True)
    ap.add_argument("--gen", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--diff", type=int, default=40)
    ap.add_argument("--report", action="store_true")
    a = ap.parse_args()

    orig = cv2.imread(a.orig)
    gen = cv2.imread(a.gen)
    if orig is None or gen is None:
        print(json.dumps({"ok": False, "error": "读图失败"}))
        sys.exit(1)

    before = metrics(orig, gen)
    out, rep = match_skin_tone(orig, gen, diff_thr=a.diff)
    after = metrics(orig, out)

    os.makedirs(os.path.dirname(os.path.abspath(a.out)) or ".", exist_ok=True)
    cv2.imwrite(a.out, out)

    result = {"ok": True, "out": a.out, "before": before, "after": after, **rep}
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
