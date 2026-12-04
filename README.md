# Physical AI: a camera agent that decides where to look

An AI agent that takes a typed instruction such as *"Turn the camera toward the red object"*, looks through a camera and a PIR motion sensor, turns a pan servo through a Raspberry Pi Pico, and **checks the result with a fresh look before it is allowed to stop**.

It was built for the Agentic AI course project *Physical AI in Action*, which asks for a closed **SENSE → THINK → ACT → CHECK** loop where the AI, not a fixed program, decides what to do.

| Stage | What happens |
| --- | --- |
| **SENSE** | `find_object` takes a fresh camera frame and finds a coloured object with OpenCV; `read_sensors` reads the PIR from the Pico |
| **THINK** | The LLM (gpt-5-nano) reads the instruction and the tool results, then picks the next tool, its arguments and a one-line rationale |
| **ACT** | Tool calls become serial commands to the Pico, which moves the servo or beeps |
| **CHECK** | After any action, `finish` is refused until the agent has looked again |

Nothing in the code says "if the object is left, turn right". The code only provides tools; the model decides which to call, how far to turn, and when to stop.

---

## Hardware

| Part | Role | Connection |
| --- | --- | --- |
| Raspberry Pi 5 | Runs the agent, camera, vision and logging | Own USB-C supply |
| Arducam OV5647 camera | SENSE | CSI ribbon to the Pi; mounted on the pan servo |
| Raspberry Pi Pico (RP2040) on a Cytron **Maker Pi Pico** | Moves the hardware; reads the PIR | USB to the Pi (power + serial) |
| 9g servo (pan) | Turns the camera, limited to 20–160° | Signal → **GP2** |
| PIR motion sensor | Detects motion nearby | Grove port 4, signal (D1) → **GP7** |
| On-board buzzer | Beeps | **GP18** (built into the Maker Pi Pico) |
| 5 V servo supply (we used an RC ESC's BEC on a 3S LiPo) | Powers the servo | 5 V and GND to the servo |

**Wiring rules**

- The servo gets its own 5 V supply. Never power it from the Pico's 3V3 pin.
- Connect the servo supply's **GND** to a Pico **GND**. Share only ground, never the 5 V.
- If you use an RC ESC for its BEC, leave its throttle signal wire unconnected.
- GP2 and GP18 share a PWM slice on the RP2040. The firmware drives the buzzer as a plain pin so beeping does not disturb the servo. Do not change it to PWM.

The firmware also supports a tilt servo (GP3), a dial servo (GP4), a knob (GP26) and a DHT temperature sensor (GP8), but the agent does not use them.

---

## Repository layout

```
pico/
  main.py         MicroPython firmware: servo moves with limits, PIR, buzzer, STOP latch
pi/
  run.py          Start here: type an instruction, run the agent
  agent.py        Tool-calling loop, system prompt, CHECK rule, turn limit
  tools.py        Tool definitions given to the model, and what each one does
  vision.py       OpenCV colour detection (+ calibration mode)
  camera.py       picamera2 capture with locked exposure
  pico_link.py    Serial link to the Pico (+ interactive test console)
  logger.py       Execution log, annotated frames, run summary
  recorder.py     Per-run videos (optional, needs ffmpeg)
  config.py       All tunable numbers: limits, colours, model, calibration
  api_test.py     Tool-calling test against a simulated camera (no hardware)
pyproject.toml    Dependencies (uv)
uv.lock           Exact pinned versions (commit this)
.env.example      Template for .env
data/runs/        One folder per run (created automatically)
PLAN.md           Original project plan
```

---

## Setup

Everything runs on the Raspberry Pi 5 (Raspberry Pi OS 64-bit, Python 3.13+). Commands assume the repo is at `~/physical-ai`.

### 1. System packages and camera check

```bash
sudo apt update && sudo apt full-upgrade -y
sudo apt install -y python3-picamera2 ffmpeg
rpicam-hello --list-cameras          # should list the ov5647
```

### 2. Python environment (uv)

Dependencies are declared in `pyproject.toml` and pinned in `uv.lock`. Install [uv](https://docs.astral.sh/uv/) once:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
source ~/.bashrc
```

Then create the environment. It **must** see system packages, because `picamera2` comes from apt and cannot be installed with pip:

```bash
cd ~/physical-ai
uv venv --system-site-packages --python /usr/bin/python3
uv sync
uv run python -c "import picamera2, cv2, openai, serial, dotenv; print('ok')"
```

The project needs Python 3.13 or newer (Raspberry Pi OS based on Debian 13 "Trixie"). `numpy` is pinned to the version Raspberry Pi OS ships, so the apt-installed `picamera2` keeps working; if a camera import fails with `numpy.dtype size changed`, re-pin it to your system version:

```bash
uv add "numpy==$(/usr/bin/python3 -c 'import numpy; print(numpy.__version__)')"
```

`uv run` checks the environment against `uv.lock` before each command, so there is nothing to activate. (`source .venv/bin/activate` also works if you prefer.)

### 3. API key

Copy the example file and put your key in it. `.env` is in `.gitignore`; never commit it.

```bash
cp .env.example .env
nano .env
```

| Variable | Required | Meaning |
| --- | --- | --- |
| `OPENAI_API_KEY` | yes | Your API key |
| `OPENAI_BASE_URL` | no | Only if your course provides its own endpoint |
| `PICO_PORT` | no | Serial port of the Pico, e.g. `/dev/ttyACM1`. Leave unset to use the first `/dev/ttyACM*` found |
| `AGENT_MODEL` | no | Default `gpt-5-nano` |
| `REASONING_EFFORT` | no | `minimal`, `low` (default) or `medium`; empty to disable |

Check the model can call tools (no hardware needed):

```bash
uv run python pi/api_test.py --start 112     # object to the right: should turn right, re-check, then finish
uv run python pi/api_test.py --start 60      # object to the left
```

It prints `PASS` when the model's final claim matches the simulated camera.

### 4. Flash the Pico

The Maker Pi Pico usually ships with **CircuitPython**; this project needs **MicroPython**.

1. Hold **BOOTSEL** on the Pico, plug it into the Pi, release. It mounts as `RPI-RP2`.
2. Copy the Raspberry Pi Pico (RP2040) UF2 from [micropython.org/download/RPI_PICO](https://micropython.org/download/RPI_PICO/) onto it. The Pico reboots.
3. Upload the firmware:

```bash
ls /dev/ttyACM*                                   # note the port, e.g. /dev/ttyACM1
uv run mpremote connect /dev/ttyACM1 fs cp pico/main.py :main.py + reset
```

You should hear a short beep when the firmware starts.

### 5. Test the Pico by hand

```bash
uv run python pi/pico_link.py
> PING          # OK PONG
> BEEP 200      # buzzer sounds, servo does NOT move
> READ          # SENS ... <pir> <pan> ...   (wave a hand: pir goes 1)
> PAN 60        # servo moves; reply OK PAN 60
> PAN 90
```

Ctrl-C to quit.

---

## Calibration (do this before trusting any results)

### Pan direction: `PAN_SIGN` in `pi/config.py`

The model is told that a positive `rotate_pan_by` turns the view **right**. That is only true if `PAN_SIGN` matches how your servo is mounted.

1. In `uv run python pi/pico_link.py`, send `PAN 90`, then `PAN 120`.
2. Watch the camera. If the view turns **right**, keep `PAN_SIGN = +1`. If it turns **left**, set `PAN_SIGN = -1`.

If this is wrong, the agent turns the opposite way to what it intends and rarely converges.

### Colours: `HSV` in `pi/config.py`

Lighting changes colours. Hold the paper in the centre of the view and run:

```bash
uv run python pi/vision.py --calibrate red     # also green, blue, yellow
```

It prints the HSV of the centre pixels and saves `calib_frame.jpg` (detection drawn on) and `calib_mask.jpg` (white = detected). Adjust that colour's range in `config.HSV` until the mask covers the paper and little else. Matte paper, a plain background and no backlight work best. Red needs two ranges because its hue wraps around 0.

### Field of view: `FOV_H_DEG` (optional)

54° is a placeholder. Turn the camera by a known angle (for example 20°) and see how far the object's `x` changes; `FOV_H_DEG ≈ 2 × angle / change in x`. A wrong value only makes step sizes less accurate.

---

## Running the agent

```bash
uv run python pi/run.py --home "Turn the camera toward the red object."
```

| Option | Effect |
| --- | --- |
| `"<instruction>"` | What the agent should do. Omit it to be prompted |
| `--home` | Move the camera to straight ahead (90°) before starting |
| `--max-steps N` | Model turns allowed (default 15) |
| `--no-video` | Skip video recording |

**Ctrl-C** stops the run and sends `STOP` to the Pico. The next `run.py` clears it automatically.

The console shows every step:

```
[2] SENSE find_object {'color': 'red'} -> {'found': True, 'x': 0.31, ...}  [step02_red.jpg]
[3] ACT   rotate_pan_by {'delta_deg': 8, 'rationale': 'red is right of centre'} -> {'ok': True, 'pan_deg': 98, ...}
```

### The four test scenarios

| # | Scenario | Example instruction |
| --- | --- | --- |
| 1 | Perception-based decision | `"Turn the camera toward the red object."` |
| 2 | Multi-step with feedback | `"Rotate until the red object is at the center of the view, then stop."` |
| 3 | Search in a changing scene | `"Find the green object and center it."` (start with it out of view) |
| 4 | Pico sensor + camera | `"If someone is nearby, find the green paper and center it; if nobody is there, return the camera to the home position and beep."` |

Any colour in `config.HSV` works: red, green, blue, yellow. The PIR detects *motion*, so keep a hand moving for "someone is nearby".

### What the agent can call

| Tool | Kind | Does |
| --- | --- | --- |
| `find_object(color)` | SENSE | Fresh frame → `found`, `x` and `y` (−1 to +1; x < 0 is left), `area` |
| `read_sensors()` | SENSE | `pir` (true/false) and current pan angle |
| `rotate_pan_by(delta_deg, rationale)` | ACT | Turn up to ±30°; positive = view right |
| `rotate_pan_to(angle_deg, rationale)` | ACT | Go to an absolute angle, 20–160° |
| `return_home(rationale)` | ACT | Back to 90° |
| `beep(pattern)` | ACT | `short` or `double` |
| `show_text(message)` | ACT | Prints a status line to the console (no display fitted) |
| `finish(success, summary)` | END | Ends the run, if the rules below allow it |

### Safety rules built in

- **CHECK:** `finish` is refused if the agent acted and has not observed since, or if its last action failed and it claims success.
- **Turn limit:** a run stops after 15 model turns.
- **Every turn must be a tool call.** If the endpoint rejects this setting, the agent drops it and carries on.
- **Limits twice:** steps are capped at ±30° in Python; angles are clamped to 20–160° in Python *and* in the firmware.
- **Hardware refusal:** if the Pico answers `ERR STOPPED`, the run ends as `pico_stopped` and never claims success.

---

## Output: evidence for every run

Each run creates `data/runs/<date>T<time>/`:

| File | Contents |
| --- | --- |
| `log.jsonl` | One JSON line per tool call: instruction, tool, arguments, real result, rationale, frame name, pan angle before/after, model latency |
| `stepNN_<colour>.jpg` | The frame behind each `find_object` call, with the detected outline, its centre and the image centre lines drawn on |
| `summary.json` | How the run ended (`finish`, `max_steps`, `pico_stopped`, `interrupt`), success claimed, turns, tool calls, failed calls, final angle, last observation |
| `run.mp4` | The live camera view for the whole run (needs ffmpeg) |
| `annotated.mp4` | The step frames as a 1 frame/second slideshow |

The log records what the hardware actually replied, not just what the model said, so claims can be checked against frames and Pico replies.

---

## Pico serial protocol

One command per line at 115200 baud; every command gets exactly one reply.

| Send | Reply | Effect |
| --- | --- | --- |
| `PING` | `OK PONG` | Link check |
| `PAN <deg>` | `OK PAN <deg>` | Move in 2° steps, clamped to 20–160°; reply is the real angle |
| `HOME` | `OK HOME <pan> <tilt>` | Back to 90° |
| `BEEP <ms>` | `OK BEEP <ms>` | Buzzer, 10–2000 ms |
| `READ` | `SENS <temp> <hum> <knob> <pir> <pan> <tilt> <dial>` | `nan` for sensors not fitted |
| `STOP` / `RESUME` | `OK STOP` / `OK RESUME` | Refuse all moves until resumed |

Bad input gets `ERR ...`. Button presses arrive unprompted as `BTN <n>`.

---

## Troubleshooting

| Problem | Fix |
| --- | --- |
| `failed to access /dev/ttyACM0 (it may be in use)` | Another program has the port (close `pico_link.py`), or the Pico is on `ttyACM1`: run `ls /dev/ttyACM*` and set `PICO_PORT` |
| `No PONG ... Is pico/main.py running?` | Re-upload the firmware; check it is MicroPython, not CircuitPython |
| `Permission denied` on the serial port | `sudo usermod -aG dialout $USER`, then log out and in |
| `No module named picamera2` | Recreate the environment: `rm -rf .venv`, then `uv venv --system-site-packages --python /usr/bin/python3` and `uv sync` |
| `numpy.dtype size changed` | Pin numpy to the system version (see Setup, step 2) |
| Servo twitches or the Pico resets | Check the servo has its own 5 V supply and a shared ground; add a 470–1000 µF capacitor across the servo supply |
| A servo does nothing | Swap it onto GP2: if it moves there, the problem is the wiring, otherwise the servo |
| Object never found | Re-run `vision.py --calibrate <colour>`; avoid glossy paper and backlight |
| Agent turns away from the object | `PAN_SIGN` is wrong (see Calibration) |
| Every move returns `ERR STOPPED` | A STOP from Ctrl-C is latched: send `RESUME` (`run.py` does this at start) |
| `pir` never changes | The PIR signal must be on GP7 (Grove 4's D1 line), not GP6; wait a minute after power-on |
| `reasoning_effort` or `tool_choice` rejected | Harmless: the agent drops the setting and retries |

---

## Known limitations

- Pan only: the vertical position of the object is ignored.
- Colour detection depends on lighting.
- About 1–3 s per model call, so it cannot follow fast motion.
- The PIR senses motion, not presence: a person standing still reads as nobody.
- In our 1 December test runs (34 runs), most runs reached the 15-turn limit before verifying the goal. The main causes found in the logs were an uncalibrated `PAN_SIGN`, turns lost to text replies and a leftover tilt tool; the last two are fixed in this code, and the first is the calibration step above.
