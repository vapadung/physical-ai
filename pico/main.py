# Pico firmware (MicroPython) for the Physical AI desk agent.
# Board: Cytron Maker Pi Pico (Pico RP2040). Talks to the Pi 5 over USB serial.
# Protocol: one command per line, every command gets exactly one reply line
# starting with OK / ERR / SENS. Button presses are sent asynchronously as "BTN <n>".
#
#   PING                -> OK PONG
#   PAN <deg>           -> OK PAN <deg>      (clamped; reply shows the real angle)
#   TILT <deg>          -> OK TILT <deg>
#   DIAL <deg>          -> OK DIAL <deg>
#   HOME                -> OK HOME <pan> <tilt>
#   BEEP <ms>           -> OK BEEP <ms>
#   LED <0|1> [r g b]   -> OK LED <0|1>      (on-board RGB LED, GP28)
#   READ                -> SENS <temp_c> <hum> <knob_deg> <pir> <pan> <tilt> <dial>   ("nan" if missing)
#   STOP                -> OK STOP           (holds position, ignores moves until "RESUME")
#   RESUME              -> OK RESUME

import sys
import time
import select
from machine import Pin, PWM, ADC

# ---------------- pin map (Maker Pi Pico) ----------------
PAN_PIN, TILT_PIN, DIAL_PIN = 2, 3, 4   # header pins; Grove 2/3 left unused
PIR_PIN = 6                             # header pin; PIR OUT is 3.3 V on most modules (check yours)
KNOB_ADC = 26                           # Grove 6 (GP26 = ADC0), Grove rotary angle sensor
TH_DATA, TH_SCL = 8, 9                  # Grove 5: DHT11/DHT22 data on GP8, or DHT20 I2C0 SDA=GP8 SCL=GP9
BUZZER_PIN = 18                         # on-board piezo (check the mute switch)
BUTTON_PINS = (20, 21, 22)              # on-board buttons, active low
RGB_PIN = 28

TEMP_SENSOR = "DHT11"                   # "DHT11" | "DHT22" | "DHT20" | None   <-- set to your Grove sensor

# ---------------- safety limits (tune during calibration) ----------------
LIMITS = {"PAN": (20, 160), "TILT": (50, 130), "DIAL": (0, 180)}
HOME = {"PAN": 90, "TILT": 90, "DIAL": 90}
PULSE_MIN_US, PULSE_MAX_US = 500, 2500  # 0..180 deg; narrow to 600..2400 if a servo buzzes at the ends
RAMP_STEP_DEG, RAMP_DELAY_MS = 2, 12    # slow moves = lower current spikes on the 700 mA supply


class Servo:
    def __init__(self, pin, name):
        self.name = name
        self.pwm = PWM(Pin(pin))
        self.pwm.freq(50)
        self.angle = HOME[name]
        self._write(self.angle)

    def _write(self, deg):
        us = PULSE_MIN_US + (PULSE_MAX_US - PULSE_MIN_US) * deg / 180
        self.pwm.duty_u16(int(us * 65535 / 20000))

    def move_to(self, deg):
        lo, hi = LIMITS[self.name]
        target = max(lo, min(hi, int(deg)))
        step = RAMP_STEP_DEG if target > self.angle else -RAMP_STEP_DEG
        a = self.angle
        while (step > 0 and a + step < target) or (step < 0 and a + step > target):
            a += step
            self._write(a)
            time.sleep_ms(RAMP_DELAY_MS)
        self._write(target)
        self.angle = target
        time.sleep_ms(150)              # settle before the Pi takes the next photo
        return target


servos = {n: Servo(p, n) for n, p in (("PAN", PAN_PIN), ("TILT", TILT_PIN), ("DIAL", DIAL_PIN))}
pir = Pin(PIR_PIN, Pin.IN, Pin.PULL_DOWN)
knob = ADC(KNOB_ADC)
# NOTE: GP18 shares a PWM slice with GP2/GP3 (the servos). Never use PWM on the buzzer:
# changing its frequency would corrupt the servo pulses. Bit-bang it as a plain pin instead.
buzzer = Pin(BUZZER_PIN, Pin.OUT, value=0)
buttons = [Pin(p, Pin.IN, Pin.PULL_UP) for p in BUTTON_PINS]
btn_prev = [1, 1, 1]

try:
    import neopixel
    rgb = neopixel.NeoPixel(Pin(RGB_PIN), 1)
except Exception:
    rgb = None

# ---------------- temperature / humidity ----------------
th = None
th_cache = (float("nan"), float("nan"))
th_last = None
try:
    if TEMP_SENSOR in ("DHT11", "DHT22"):
        import dht
        th = (dht.DHT11 if TEMP_SENSOR == "DHT11" else dht.DHT22)(Pin(TH_DATA))
    elif TEMP_SENSOR == "DHT20":
        from machine import I2C
        th = I2C(0, sda=Pin(TH_DATA), scl=Pin(TH_SCL), freq=100000)
except Exception:
    th = None


def read_th():
    global th_cache, th_last
    if th is None or (th_last is not None and time.ticks_diff(time.ticks_ms(), th_last) < 2000):  # DHTs need >=1-2 s between reads
        return th_cache
    th_last = time.ticks_ms()
    try:
        if TEMP_SENSOR == "DHT20":
            th.writeto(0x38, b"\xac\x33\x00")
            time.sleep_ms(85)
            b = th.readfrom(0x38, 7)
            if b[0] & 0x80:
                return th_cache          # still busy
            hum = ((b[1] << 12) | (b[2] << 4) | (b[3] >> 4)) * 100 / 1048576
            temp = (((b[3] & 0x0F) << 16) | (b[4] << 8) | b[5]) * 200 / 1048576 - 50
        else:
            th.measure()
            temp, hum = th.temperature(), th.humidity()
        th_cache = (round(temp, 1), round(hum, 1))
    except Exception:
        pass
    return th_cache


# ---------------- commands ----------------
stopped = False


def beep(ms):
    end = time.ticks_add(time.ticks_ms(), ms)
    while time.ticks_diff(end, time.ticks_ms()) > 0:   # ~2 kHz square wave
        buzzer.value(1)
        time.sleep_us(250)
        buzzer.value(0)
        time.sleep_us(250)


def handle(line):
    global stopped
    parts = line.strip().upper().split()
    if not parts:
        return None
    cmd, args = parts[0], parts[1:]
    try:
        if cmd == "PING":
            return "OK PONG"
        if cmd in servos:
            if stopped:
                return "ERR STOPPED"
            return "OK %s %d" % (cmd, servos[cmd].move_to(float(args[0])))
        if cmd == "HOME":
            if stopped:
                return "ERR STOPPED"
            servos["PAN"].move_to(HOME["PAN"])
            servos["TILT"].move_to(HOME["TILT"])
            return "OK HOME %d %d" % (servos["PAN"].angle, servos["TILT"].angle)
        if cmd == "BEEP":
            ms = max(10, min(2000, int(args[0]) if args else 150))
            beep(ms)
            return "OK BEEP %d" % ms
        if cmd == "LED":
            on = bool(int(args[0]))
            if rgb:
                color = tuple(int(v) for v in args[1:4]) if len(args) >= 4 else (0, 40, 0)
                rgb[0] = color if on else (0, 0, 0)
                rgb.write()
            return "OK LED %d" % on
        if cmd == "READ":
            t, h = read_th()
            knob_deg = knob.read_u16() * 300 / 65535   # Grove rotary sensor: 300 deg travel
            return "SENS %s %s %.0f %d %d %d %d" % (
                t, h, knob_deg, pir.value(),
                servos["PAN"].angle, servos["TILT"].angle, servos["DIAL"].angle)
        if cmd == "STOP":
            stopped = True
            return "OK STOP"
        if cmd == "RESUME":
            stopped = False
            return "OK RESUME"
        return "ERR UNKNOWN " + cmd
    except (IndexError, ValueError):
        return "ERR BADARGS " + line.strip()


def poll_buttons():
    for i, b in enumerate(buttons):
        v = b.value()
        if v == 0 and btn_prev[i] == 1:
            print("BTN %d" % (i + 1))
        btn_prev[i] = v


# ---------------- main loop ----------------
poller = select.poll()
poller.register(sys.stdin, select.POLLIN)
buf = ""
beep(60)  # boot chirp: firmware is running
while True:
    if poller.poll(10):
        ch = sys.stdin.read(1)
        if ch in ("\n", "\r"):
            reply = handle(buf)
            buf = ""
            if reply:
                print(reply)
        else:
            buf += ch
            if len(buf) > 64:
                buf = ""
                print("ERR TOOLONG")
    poll_buttons()
