# -*- coding: utf-8 -*-
"""估算每片指甲的位置、朝向与大小，输出 JSON

用法: python estimate_nails.py <手照路径>
输出: {"ok":true,"nails":[{"cx":..,"cy":..,"halfLen":..,"halfWid":..,"ang":..,"name":".."}]}
横向角 ang 为度数，长轴从甲根指向甲尖。
"""
import sys, os, json
import numpy as np
import cv2

# 仓库根目录 = 本文件上一级（scripts/ 的父目录），不依赖任何绝对路径
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _extra in ("pylibs_mp", os.path.join("..", "pylibs_mp")):
    _p = os.path.join(BASE, _extra)
    if os.path.isdir(_p):
        sys.path.insert(0, _p)
        break
os.environ.setdefault("GLOG_minloglevel", "2")

TIPS = [4, 8, 12, 16, 20]
DIPS = [3, 7, 11, 15, 19]
PIPS = [2, 6, 10, 14, 18]
NAMES = ["thumb", "index", "middle", "ring", "pinky"]


def detect(img):
    import mediapipe as mp
    with mp.solutions.hands.Hands(static_image_mode=True, max_num_hands=1,
                                  min_detection_confidence=0.2,
                                  min_tracking_confidence=0.2) as h:
        res = h.process(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
    if not res.multi_hand_landmarks:
        return None
    hh, ww = img.shape[:2]
    return np.array([[p.x * ww, p.y * hh] for p in res.multi_hand_landmarks[0].landmark], np.float64)


def main():
    p = sys.argv[1]
    img = cv2.imdecode(np.fromfile(p, dtype=np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        print(json.dumps({"ok": False, "error": "读不到图片"})); return
    pts = detect(img)
    if pts is None:
        print(json.dumps({"ok": False, "error": "未检测到手"})); return

    nails = []
    for name, tip, dip, pip in zip(NAMES, TIPS, DIPS, PIPS):
        t, d, q = pts[tip], pts[dip], pts[pip]
        v = t - d
        L = float(np.linalg.norm(v))
        if L < 8:
            continue
        u = v / L
        fw = float(np.linalg.norm(d - q)) * 0.46          # 指宽
        if fw < 6:
            fw = L * 0.46
        nailLen = L * 1.15                                 # 略大于甲床长度
        halfLen = nailLen * 0.5
        halfWid = max(fw * 0.55, nailLen * 0.24)
        center = d + u * (nailLen * 0.55)
        ang = float(np.degrees(np.arctan2(u[1], u[0])))   # 长轴方向：+x 为 0°，向上为 -90°
        nails.append({
            "name": name,
            "cx": round(float(center[0]), 1),
            "cy": round(float(center[1]), 1),
            "halfLen": round(halfLen, 1),
            "halfWid": round(halfWid, 1),
            "ang": round(ang, 1),
        })

    print(json.dumps({"ok": True, "w": img.shape[1], "h": img.shape[0], "nails": nails}, ensure_ascii=False))


if __name__ == "__main__":
    main()
