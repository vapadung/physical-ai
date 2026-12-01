"""OpenCV colour finder.

    python pi/vision.py photo.jpg red            # test on a saved image -> writes photo_red.jpg
    python pi/vision.py --calibrate red          # live camera: prints centre-pixel HSV + hit rate, saves calib_*.jpg
"""
import sys

import cv2
import numpy as np

import config


def color_mask(frame_bgr, color):
    hsv = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV)
    mask = None
    for lo, hi in config.HSV[color]:
        m = cv2.inRange(hsv, np.array(lo, np.uint8), np.array(hi, np.uint8))
        mask = m if mask is None else cv2.bitwise_or(mask, m)
    k = np.ones((5, 5), np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, k)    # remove specks
    return cv2.morphologyEx(mask, cv2.MORPH_CLOSE, k)   # fill holes


def find_object(frame_bgr, color):
    """Return (result, annotated_frame). result = {found, x, y, area}; x,y in -1..1 (x<0 left, y<0 top)."""
    h, w = frame_bgr.shape[:2]
    mask = color_mask(frame_bgr, color)
    ann = frame_bgr.copy()
    cv2.line(ann, (w // 2, 0), (w // 2, h), (255, 255, 255), 1)
    cv2.line(ann, (0, h // 2), (w, h // 2), (255, 255, 255), 1)

    cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    best = max(cnts, key=cv2.contourArea) if cnts else None
    if best is None or cv2.contourArea(best) / (w * h) < config.MIN_AREA_FRAC:
        cv2.putText(ann, f"{color}: not found", (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255), 2)
        return {"found": False}, ann

    m = cv2.moments(best)
    if m["m00"] == 0:
        return {"found": False}, ann
    cx, cy = m["m10"] / m["m00"], m["m01"] / m["m00"]
    x, y = (cx - w / 2) / (w / 2), (cy - h / 2) / (h / 2)
    area = cv2.contourArea(best) / (w * h)
    cv2.drawContours(ann, [best], -1, (0, 255, 0), 2)
    cv2.drawMarker(ann, (int(cx), int(cy)), (0, 255, 255), cv2.MARKER_CROSS, 24, 2)
    cv2.putText(ann, f"{color} x={x:+.2f} y={y:+.2f} a={area:.3f}", (8, 22),
                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
    return {"found": True, "x": round(x, 3), "y": round(y, 3), "area": round(area, 4)}, ann


def _calibrate(color):
    from camera import Camera
    cam = Camera()
    try:
        frame = cam.capture()
    finally:
        cam.close()
    h, w = frame.shape[:2]
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    patch = hsv[h // 2 - 10:h // 2 + 10, w // 2 - 10:w // 2 + 10].reshape(-1, 3)
    print("Centre 20x20 patch HSV  median:", np.median(patch, axis=0).astype(int).tolist(),
          " min:", patch.min(0).tolist(), " max:", patch.max(0).tolist())
    print(f"Put the {color} paper in the centre of the view, then compare with config.HSV['{color}'].")
    res, ann = find_object(frame, color)
    print("find_object ->", res)
    cv2.imwrite("calib_frame.jpg", ann)
    cv2.imwrite("calib_mask.jpg", color_mask(frame, color))
    print("Saved calib_frame.jpg (annotated) and calib_mask.jpg (white = detected).")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--calibrate":
        _calibrate(sys.argv[2])
    elif len(sys.argv) == 3:
        img = cv2.imread(sys.argv[1])
        res, ann = find_object(img, sys.argv[2])
        out = sys.argv[1].rsplit(".", 1)[0] + f"_{sys.argv[2]}.jpg"
        cv2.imwrite(out, ann)
        print(res, "->", out)
    else:
        print(__doc__)
