# -*- coding: utf-8 -*-
"""引导滤波合成：让 alpha 吸附到真实甲缘

思路：以人工遮罩为 alpha 初值，用原图灰度做引导，跑 guided filter。
原图甲缘有强梯度，alpha 会自动收缩到那条边上，
从而消除"椭圆遮罩比真实甲缘大/小"造成的雾状过渡。

用法: python composite_guided.py <原图> <生成图> <遮罩或洞png> <输出> [radius] [eps]
  - 若传入的是洞图（RGBA，alpha=0 为洞），自动取反
  - 若传入的是遮罩图（灰度，白=甲面），直接使用
"""
import sys
import numpy as np
import cv2


def rd(p, flags=cv2.IMREAD_COLOR):
    return cv2.imdecode(np.fromfile(p, dtype=np.uint8), flags)


def wr(p, im):
    ok, buf = cv2.imencode(".png", im)
    buf.tofile(p)


def load_mask(path, h, w):
    """兼容三种输入：
       1) 洞图 RGBA：alpha 有变化，alpha 低的地方是甲面
       2) 遮罩 PNG（RGBA 但 alpha 全 255，内容黑白）：白=甲面
       3) 灰度遮罩：白=甲面
    """
    im = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
    if im is None:
        raise SystemExit("读不到遮罩: " + path)
    if im.ndim == 3 and im.shape[2] == 4:
        a = im[:, :, 3]
        if int(a.min()) < 128:                       # alpha 真的有透明区 → 洞图
            m = (a < 128).astype(np.uint8) * 255
        else:                                        # alpha 全不透明 → 当遮罩用
            g = cv2.cvtColor(im[:, :, :3], cv2.COLOR_BGR2GRAY)
            m = (g > 127).astype(np.uint8) * 255
    elif im.ndim == 3:
        g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
        m = (g > 127).astype(np.uint8) * 255
    else:
        m = (im > 127).astype(np.uint8) * 255
    if m.shape[:2] != (h, w):
        m = cv2.resize(m, (w, h), interpolation=cv2.INTER_NEAREST)
    return m


def guided_filter(I, p, r=12, eps=1e-4):
    k = (2 * r + 1, 2 * r + 1)
    box = lambda x: cv2.boxFilter(x, -1, k)
    mI, mp = box(I), box(p)
    cI, cIp = box(I * I), box(I * p)
    vI = cI - mI * mI
    cIp = cIp - mI * mp
    a = cIp / (vI + eps)
    b = mp - a * mI
    return box(a) * I + box(b)


def main():
    orig_p, gen_p, mask_p, out_p = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
    radius = int(sys.argv[5]) if len(sys.argv) > 5 else 12
    eps = float(sys.argv[6]) if len(sys.argv) > 6 else 1e-4

    orig = rd(orig_p)
    gen = rd(gen_p)
    h, w = orig.shape[:2]
    if gen.shape[:2] != (h, w):
        gen = cv2.resize(gen, (w, h), interpolation=cv2.INTER_LANCZOS4)

    mask = load_mask(mask_p, h, w)
    if mask.sum() == 0:
        raise SystemExit("遮罩为空")

    # alpha 初值：轻微内收 + 高斯软化
    m0 = cv2.erode(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)), 1)
    p = cv2.GaussianBlur(m0, (0, 0), 3.0).astype(np.float32) / 255.0

    # 引导图：原图灰度
    I = cv2.cvtColor(orig, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0

    alpha = np.clip(guided_filter(I, p, radius, eps), 0, 1)

    # 保底：引导滤波若几乎没收缩（说明原图边缘弱），退回软化遮罩
    if alpha.sum() < 0.5 * p.sum():
        alpha = np.clip(cv2.GaussianBlur(m0, (0, 0), 1.2).astype(np.float32) / 255.0, 0, 1)

    out = (orig.astype(np.float32) * (1 - alpha[..., None]) + gen.astype(np.float32) * alpha[..., None])
    out = np.clip(out, 0, 255).astype(np.uint8)

    diff = np.abs(out.astype(np.int16) - orig.astype(np.int16)).max(axis=2)
    ratio = float((diff > 0).sum()) / (h * w)
    wr(out_p, out)
    print("引导滤波合成 ok  改动像素 %.2f%%  -> %s" % (ratio * 100, out_p))


if __name__ == "__main__":
    main()
