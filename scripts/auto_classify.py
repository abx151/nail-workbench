# -*- coding: utf-8 -*-
"""参考图自动分类：判断类型 + 材质

策略：
  1) 尽量定位甲面（MediaPipe 关键点；失败则用"手部区域内的高亮候选块"）
  2) 在甲面上算特征：
       spec   高光面积占比（磨砂/亮面）
       hf     高频能量（闪粉/亮片）
       hue_span 色相跨度（渐变/晕染/多色）
       lrange 亮度跨度（渐变）
       blob   高对比小块数量（装饰）
  3) 规则打分给出 type / finish / 置信度

用法: python auto_classify.py <图片>
输出: JSON
"""
import sys
import os
import json
import numpy as np
import cv2

# 仓库根目录 = 本文件上一级（scripts/ 的父目录），不依赖任何绝对路径
WS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _extra in ("pylibs_mp", os.path.join("..", "pylibs_mp")):
    _p = os.path.join(WS, _extra)
    if os.path.isdir(_p):
        sys.path.insert(0, _p)
        break
os.environ.setdefault("GLOG_minloglevel", "2")


def rd(p):
    return cv2.imdecode(np.fromfile(p, dtype=np.uint8), cv2.IMREAD_COLOR)


def hand_landmarks(img):
    try:
        import mediapipe as mp
        with mp.solutions.hands.Hands(static_image_mode=True, max_num_hands=1,
                                      min_detection_confidence=0.25,
                                      min_tracking_confidence=0.25) as h:
            res = h.process(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
        if not res.multi_hand_landmarks:
            return None
        hh, ww = img.shape[:2]
        return np.array([[p.x * ww, p.y * hh] for p in res.multi_hand_landmarks[0].landmark], np.float64)
    except Exception:
        return None


def nail_regions(img, pts):
    """返回甲面掩码列表（每片一个）"""
    TIPS = [4, 8, 12, 16, 20]
    DIPS = [3, 7, 11, 15, 19]
    PIPS = [2, 6, 10, 14, 18]
    h, w = img.shape[:2]
    masks = []
    mask_all = np.zeros((h, w), np.uint8)
    for tip, dip, pip in zip(TIPS, DIPS, PIPS):
        t, d, q = pts[tip], pts[dip], pts[pip]
        v = t - d
        L = float(np.linalg.norm(v))
        if L < 8:
            continue
        u = v / L
        fw = float(np.linalg.norm(d - q)) * 0.46
        if fw < 6:
            fw = L * 0.46
        nailLen = L * 1.15
        hl, hw = nailLen * 0.45, max(fw * 0.5, nailLen * 0.24)
        center = d + u * (nailLen * 0.55)
        ang = float(np.degrees(np.arctan2(u[1], u[0])))
        cv2.ellipse(mask_all, (int(center[0]), int(center[1])), (int(hl), int(hw)), ang, 0, 360, 255, -1)
    if mask_all.sum() > 1000:
        masks.append(mask_all)
    return masks


def fallback_regions(img):
    """MediaPipe 失败时：在手部肤色区域内找"比周围皮肤明显更亮/更粉"的小块"""
    h, w = img.shape[:2]
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    hch, s, v = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
    skin = (((hch < 25) | (hch > 160)) & (s > 20) & (s < 190) & (v > 50)).astype(np.uint8) * 255
    skin = cv2.morphologyEx(skin, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8), 2)
    skin = cv2.morphologyEx(skin, cv2.MORPH_OPEN, np.ones((7, 7), np.uint8), 1)
    n, lab, st, _ = cv2.connectedComponentsWithStats(skin, 8)
    if n <= 1:
        return []
    i = 1 + int(np.argmax(st[1:, 4]))
    hand = (lab == i).astype(np.uint8) * 255
    if hand.sum() < (h * w) * 0.03:
        return []

    # 甲面候选：亮度高于局部中位数，且饱和度不太高
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    blur = cv2.GaussianBlur(gray, (0, 0), 25)
    bright = ((gray - blur) > 12).astype(np.uint8) * 255
    cand = cv2.bitwise_and(bright, hand)
    cand = cv2.morphologyEx(cand, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    cand = cv2.morphologyEx(cand, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    if cand.sum() < 300:
        return []
    return [cand]


def features(img, region):
    sel = region > 0
    if sel.sum() < 300:
        return None
    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB).astype(np.float32)
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV).astype(np.float32)
    L = lab[:, :, 0][sel]
    hue = hsv[:, :, 0][sel]
    sat = hsv[:, :, 1][sel]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    lap = np.abs(cv2.Laplacian(gray, cv2.CV_32F, ksize=3))[sel]

    med = float(np.median(L))
    spec = float((L > med + 25).mean() * 100)
    # 色相跨度（对暖色系取环绕）
    hs = np.sort(hue)
    hue_span = float(np.percentile(hs, 95) - np.percentile(hs, 5))
    lrange = float((np.percentile(L, 95) - np.percentile(L, 5)))
    hf = float(lap.mean())
    sat_mean = float(sat.mean())

    # 高对比小块（装饰）
    small = cv2.morphologyEx(gray, cv2.MORPH_TOPHAT, np.ones((9, 9), np.uint8))
    sm = ((small > 45) & sel).astype(np.uint8)
    n, _, st, _ = cv2.connectedComponentsWithStats(sm, 8)
    blobs = int(sum(1 for i in range(1, n) if 6 <= st[i, 4] <= 600))

    return dict(spec=spec, hue_span=hue_span, lrange=lrange, hf=hf,
                sat=sat_mean, blobs=blobs, px=int(sel.sum()))


def decide(f):
    """规则 -> type / finish"""
    if f is None:
        return "auto", "gloss", 0.0, "无甲面"

    finish = "matte" if f["spec"] < 4.0 else "gloss"

    t, conf, why = "solid", 0.35, "默认纯色"
    if f["blobs"] >= 5 and f["hf"] > 14:
        t, conf, why = "decor3d", 0.55, "高对比小块多"
    elif f["spec"] > 9 and f["sat"] < 60 and f["hf"] > 10:
        t, conf, why = "chrome", 0.5, "强高光+低饱和"
    elif f["hf"] > 20:
        t, conf, why = "glitter", 0.5, "高频颗粒强"
    elif f["lrange"] > 95 or f["hue_span"] > 22:
        t, conf, why = "gradient", 0.5, "沿甲面有明显色彩变化"
    elif f["spec"] < 4.0 and f["sat"] < 60:
        t, conf, why = "solid", 0.45, "哑光低饱和"
    return t, finish, conf, why


def main():
    p = sys.argv[1]
    img = rd(p)
    if img is None:
        print(json.dumps({"ok": False, "error": "读不到图片"})); return
    pts = hand_landmarks(img)
    regions = nail_regions(img, pts) if pts is not None else []
    src = "mediapipe"
    if not regions:
        regions = fallback_regions(img)
        src = "fallback"
    f = features(img, regions[0]) if regions else None
    t, fin, conf, why = decide(f)
    out = {
        "ok": True, "type": t, "finish": fin, "confidence": round(conf, 2),
        "reason": why, "source": src,
        "features": {k: round(v, 1) if isinstance(v, float) else v for k, v in (f or {}).items()},
    }
    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
