"""Serial link to the Pico firmware (pico/main.py).

Library use:
    from pico_link import PicoLink
    pico = PicoLink()
    pico.cmd("PAN 60")      -> "OK PAN 60"
    pico.read_sensors()     -> {"temp_c": 28.0, "humidity": 60.0, "knob_deg": 151, "pir": True, ...}

Interactive test from ~/physical-ai (venv active):
    python pi/pico_link.py           # then type PING, PAN 60, READ, BEEP 200 ...
"""
import glob
import math
import time

import serial


class PicoError(RuntimeError):
    pass


class PicoLink:
    def __init__(self, port=None, timeout=5.0):
        port = port or (sorted(glob.glob("/dev/ttyACM*")) or ["/dev/ttyACM0"])[0]
        self.ser = serial.Serial(port, 115200, timeout=0.1)
        self.timeout = timeout
        self.events = []            # async lines such as "BTN 1"
        time.sleep(0.2)
        self.ser.reset_input_buffer()
        self.ser.write(b"\n")       # flush any half-typed line on the Pico
        time.sleep(0.1)
        self.ser.reset_input_buffer()
        if self.cmd("PING") != "OK PONG":
            raise PicoError(f"No PONG on {port}. Is pico/main.py running?")
        self.port = port

    def _readline(self, deadline):
        while time.time() < deadline:
            raw = self.ser.readline()
            if raw:
                return raw.decode(errors="replace").strip()
        return None

    def cmd(self, line: str) -> str:
        """Send one command and return its reply line (OK/ERR/SENS). Raises PicoError on timeout."""
        self.ser.write((line.strip() + "\n").encode())
        deadline = time.time() + self.timeout
        while True:
            reply = self._readline(deadline)
            if reply is None:
                raise PicoError(f"timeout waiting for reply to {line!r}")
            if reply.startswith(("OK", "ERR", "SENS")):
                return reply
            if reply:
                self.events.append(reply)   # BTN n, stray prints, tracebacks

    def move(self, axis: str, deg: float) -> dict:
        reply = self.cmd(f"{axis.upper()} {int(round(deg))}")
        parts = reply.split()
        if parts[0] != "OK":
            return {"ok": False, "error": reply}
        return {"ok": True, f"{axis.lower()}_deg": int(parts[2])}

    def read_sensors(self) -> dict:
        p = self.cmd("READ").split()
        if p[0] != "SENS":
            raise PicoError(" ".join(p))

        def num(s):
            v = float(s)
            return None if math.isnan(v) else v

        return {"temp_c": num(p[1]), "humidity": num(p[2]), "knob_deg": int(float(p[3])),
                "pir": p[4] == "1", "pan_deg": int(p[5]), "tilt_deg": int(p[6]), "dial_deg": int(p[7])}

    def pop_events(self):
        # pick up anything that arrived while idle
        while self.ser.in_waiting:
            line = self.ser.readline().decode(errors="replace").strip()
            if line:
                self.events.append(line)
        ev, self.events = self.events, []
        return ev

    def stop(self):
        try:
            return self.cmd("STOP")
        except Exception:
            pass

    def close(self):
        self.ser.close()


if __name__ == "__main__":
    pico = PicoLink()
    print(f"Connected to {pico.port}. Commands: PING, PAN/TILT/DIAL <deg>, HOME, READ, "
          f"BEEP <ms>, LED 1, STOP, RESUME. Ctrl-C to quit.")
    try:
        while True:
            line = input("> ").strip()
            if not line:
                for e in pico.pop_events():
                    print("  event:", e)
                continue
            t0 = time.time()
            print(pico.cmd(line), f"({(time.time() - t0) * 1000:.0f} ms)")
            if line.upper() == "READ":
                print(" ", pico.read_sensors())
            for e in pico.pop_events():
                print("  event:", e)
    except (KeyboardInterrupt, EOFError):
        print()
    finally:
        pico.close()
