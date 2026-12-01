"""Tool schemas + implementations. SENSE tools are read-only; every ACT tool goes through the Pico.
No decision logic lives here: the model decides which tool, how far, and when to stop."""
import time

import config
import vision

SENSE, ACT, END = "SENSE", "ACT", "END"


def _fn(name, desc, props, required):
    return {"type": "function", "function": {
        "name": name, "description": desc,
        "parameters": {"type": "object", "properties": props,
                       "required": required, "additionalProperties": False}}}


_RAT = {"type": "string", "description": "one short sentence: why this action"}
SCHEMAS = [
    _fn("find_object",
        "SENSE: take a fresh camera frame and locate the largest object of the given colour. "
        "Returns found, x, y (each -1..1: x<0 left of image centre, x>0 right; y<0 top, y>0 bottom), "
        "area (fraction of frame), and the current pan_deg/tilt_deg.",
        {"color": {"type": "string", "enum": config.COLORS}}, ["color"]),
    _fn("read_sensors",
        "SENSE: read the Pico sensors: pir (true = someone/something moving nearby), temp_c, humidity, "
        "knob_deg, and the current pan_deg / tilt_deg / dial_deg.", {}, []),
    _fn("rotate_pan_by",
        f"ACT: rotate the camera left/right by delta_deg (|delta| <= {config.MAX_PAN_STEP}). "
        "Positive turns the camera view to the RIGHT, negative to the LEFT.",
        {"delta_deg": {"type": "integer"}, "rationale": _RAT}, ["delta_deg", "rationale"]),
    _fn("rotate_tilt_by",
        f"ACT: tilt the camera by delta_deg (|delta| <= {config.MAX_TILT_STEP}). "
        "Positive turns the view UP, negative DOWN.",
        {"delta_deg": {"type": "integer"}, "rationale": _RAT}, ["delta_deg", "rationale"]),
    _fn("rotate_pan_to",
        f"ACT: move the pan servo to an absolute angle, {config.PAN_LIMITS[0]}-{config.PAN_LIMITS[1]} "
        f"({config.HOME[0]} = straight ahead). Useful for sweeps.",
        {"angle_deg": {"type": "integer"}, "rationale": _RAT}, ["angle_deg", "rationale"]),
    _fn("return_home",
        "ACT: return the camera to the home position (straight ahead, pan and tilt).",
        {"rationale": _RAT}, ["rationale"]),
    _fn("beep", "ACT: sound the buzzer. 'short' = one beep, 'double' = two.",
        {"pattern": {"type": "string", "enum": ["short", "double"]}}, ["pattern"]),
    _fn("show_text", "ACT: show a short status message (max 40 chars) on the status display.",
        {"message": {"type": "string"}}, ["message"]),
    _fn("finish",
        "End the run. Only call after a NEW observation has verified the outcome (or after you decided "
        "the goal cannot be achieved). success must reflect what you actually observed.",
        {"success": {"type": "boolean"}, "summary": {"type": "string"}}, ["success", "summary"]),
]
KIND = {"find_object": SENSE, "read_sensors": SENSE, "rotate_pan_by": ACT, "rotate_tilt_by": ACT,
        "rotate_pan_to": ACT, "return_home": ACT, "beep": ACT, "show_text": ACT, "finish": END}


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


class Tools:
    def __init__(self, pico, camera, logger):
        self.pico, self.camera, self.logger = pico, camera, logger
        self.step = 0
        self.pan, self.tilt = config.HOME
        self.last_sensors = None
        self.last_find = None
        self._sync()

    def _sync(self):
        s = self.pico.read_sensors()
        self.pan, self.tilt, self.last_sensors = s["pan_deg"], s["tilt_deg"], s

    def snapshot(self):
        return {"pan_deg": self.pan, "tilt_deg": self.tilt}

    # ---------- dispatcher ----------
    def execute(self, name, args):
        """Return the result dict. A '_frame' key (if any) is for the log only; the agent strips it."""
        try:
            return getattr(self, "t_" + name)(**args)
        except TypeError as e:
            return {"ok": False, "error": f"bad arguments for {name}: {e}"}
        except Exception as e:                       # serial timeout etc.: report to the agent, don't crash
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    # ---------- SENSE ----------
    def t_find_object(self, color):
        if color not in config.HSV:
            return {"ok": False, "error": f"unknown colour {color}; use one of {config.COLORS}"}
        frame = self.camera.capture()
        res, ann = vision.find_object(frame, color)
        name = self.logger.save_frame(f"step{self.step:02d}_{color}.jpg", ann)
        res = {**res, "pan_deg": self.pan, "tilt_deg": self.tilt, "_frame": name}
        self.last_find = res
        return res

    def t_read_sensors(self):
        self._sync()
        return dict(self.last_sensors)

    # ---------- ACT ----------
    def _move(self, axis, servo_deg, limits):
        target = _clamp(int(round(servo_deg)), *limits)
        r = self.pico.move(axis, target)
        if not r["ok"]:
            return {"ok": False, "error": r["error"]}
        actual = r[f"{axis.lower()}_deg"]
        time.sleep(config.SETTLE_S)
        return {"ok": True, "actual": actual, "hit_limit": actual != int(round(servo_deg))}

    def t_rotate_pan_by(self, delta_deg, rationale=""):
        d = _clamp(int(delta_deg), -config.MAX_PAN_STEP, config.MAX_PAN_STEP)
        r = self._move("PAN", self.pan + config.PAN_SIGN * d, config.PAN_LIMITS)
        if not r["ok"]:
            return r
        moved_view = (r["actual"] - self.pan) * config.PAN_SIGN
        self.pan = r["actual"]
        return {"ok": True, "pan_deg": self.pan, "view_turned_deg": moved_view,
                "clamped_request": d != delta_deg, "hit_limit": r["hit_limit"]}

    def t_rotate_tilt_by(self, delta_deg, rationale=""):
        d = _clamp(int(delta_deg), -config.MAX_TILT_STEP, config.MAX_TILT_STEP)
        r = self._move("TILT", self.tilt + config.TILT_SIGN * d, config.TILT_LIMITS)
        if not r["ok"]:
            return r
        moved_view = (r["actual"] - self.tilt) * config.TILT_SIGN
        self.tilt = r["actual"]
        return {"ok": True, "tilt_deg": self.tilt, "view_turned_deg": moved_view,
                "clamped_request": d != delta_deg, "hit_limit": r["hit_limit"]}

    def t_rotate_pan_to(self, angle_deg, rationale=""):
        r = self._move("PAN", angle_deg, config.PAN_LIMITS)
        if not r["ok"]:
            return r
        self.pan = r["actual"]
        return {"ok": True, "pan_deg": self.pan, "hit_limit": r["hit_limit"]}

    def t_return_home(self, rationale=""):
        a = self._move("PAN", config.HOME[0], config.PAN_LIMITS)
        b = self._move("TILT", config.HOME[1], config.TILT_LIMITS)
        if not (a["ok"] and b["ok"]):
            return {"ok": False, "error": str(a if not a["ok"] else b)}
        self.pan, self.tilt = a["actual"], b["actual"]
        return {"ok": True, "pan_deg": self.pan, "tilt_deg": self.tilt}

    def t_beep(self, pattern):
        n = 2 if pattern == "double" else 1
        for i in range(n):
            self.pico.cmd("BEEP 150")
            if i + 1 < n:
                time.sleep(0.12)
        return {"ok": True, "pattern": pattern}

    def t_show_text(self, message):
        msg = str(message)[:40]
        print(f"   [display] {msg}")                # OLED hook (optional tier): replace with oled.show(msg)
        return {"ok": True, "shown": msg}
