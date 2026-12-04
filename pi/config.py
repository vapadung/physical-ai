"""All tunable numbers in one place. Edit this file after calibration, not the other modules."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
RUNS_DIR = ROOT / "data" / "runs"

# ---- model ----
MODEL = os.getenv("AGENT_MODEL", "gpt-5-nano")
REASONING_EFFORT = os.getenv("REASONING_EFFORT", "low")   # minimal | low | medium | "" to disable
MAX_STEPS = 15                                            # model turns per run (runaway guard)

# ---- Pico ----
PICO_PORT = os.getenv("PICO_PORT")                        # None = auto (first /dev/ttyACM*); set e.g. /dev/ttyACM1

# ---- geometry / calibration (see "calibration" in README) ----
PAN_LIMITS = (20, 160)       # must match pico/main.py LIMITS
TILT_LIMITS = (50, 130)
HOME = (90, 90)              # (pan, tilt) straight ahead
PAN_SIGN = +1                # CHECK FIRST: in pico_link.py send PAN 90 then PAN 120. View turns RIGHT -> +1, LEFT -> -1.
TILT_SIGN = +1               # +1 if INCREASING the tilt servo angle turns the camera view UP, else -1
FOV_H_DEG = 54.0             # placeholder: measure it (rotate by a known angle, see how far a marker shifts)
FOV_V_DEG = 41.0
MAX_PAN_STEP = 30            # per tool call, degrees
MAX_TILT_STEP = 20
SETTLE_S = 0.35              # wait after a move before the next photo (blur / servo settling)

# ---- vision ----
FRAME_SIZE = (640, 480)
MIN_AREA_FRAC = 0.002        # ignore blobs smaller than 0.2 % of the frame
CENTER_TOL = 0.10            # |x| and |y| <= this counts as "centered"
LOCK_EXPOSURE = True         # freeze exposure + white balance after warm-up so colours stay stable mid-run

# OpenCV HSV: H 0-179, S 0-255, V 0-255. Each colour is a list of (low, high) ranges.
# Starting values only: re-tune under the venue lighting with:  python pi/vision.py --calibrate red
HSV = {
    "red":    [((0, 120, 70), (10, 255, 255)), ((170, 120, 70), (179, 255, 255))],  # red wraps around hue 0
    "green":  [((40, 80, 50), (85, 255, 255))],
    "blue":   [((95, 120, 50), (130, 255, 255))],
    "yellow": [((20, 100, 100), (35, 255, 255))],
}
COLORS = list(HSV)
