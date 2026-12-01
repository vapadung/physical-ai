# Physical AI Desk Agent ("Mood Dial"): Project Plan v2

> **Context for a new chat:** I'm Keng, an engineering student, working **solo** on the Agentic AI course project "Group_Project: Physical AI in Action". The brief requires a **SENSE → THINK → ACT → CHECK** closed loop: an AI agent takes a **natural-language instruction**, perceives with a camera and Pico sensors, decides which **tools** to call, acts through a **Raspberry Pi Pico** (servo), then **checks the result and corrects itself**. I must demonstrate **four test scenarios** with an **Agent Execution Log** as evidence. Live demo is **Tue 1 Dec 2026, 10:00–12:00**; report and slides are due **Fri 4 Dec 2026, 23:59**. Please help me build it step by step, starting at "Build order".

## 0. What changed in v2 (read this first)

I read the real brief (`Group_Project.docx`). The original "mood dial" idea (camera guesses your mood, servo points at it) **would not satisfy it**, because it had no natural-language instruction, no CHECK step, and no test scenarios. v2 keeps the same hardware and keeps the mood dial as **one** of the four scenarios, and rebuilds the agent around the brief:

- The user types an **instruction**; the agent chooses tools. No fixed if-else sequence.
- **Camera is mounted on a pan-tilt bracket** (two 9g servos), so the agent can turn it left/right and up/down and see the result (needed for "rotate until the object is centered").
- **Every ACT is followed by a CHECK** (new camera reading), and the agent decides whether to continue or stop.
- **All actuators are driven via the Pico** over serial tool calls. No direct Pi-to-servo shortcuts.
- Every run writes an **Agent Execution Log** plus saved camera frames as verifiable evidence.
- Embedding memory (RAG) is **not required by the brief**, so it moved to optional.
- **v2.1: face/mood analysis is dropped from tonight's build.** All scenarios use **colored paper** and the **Pico sensors**; the mood dial, `look_at_person`, the dial servo and gpt-5-nano vision are optional (Tier 3).

---

## 1. Brief summary (from Group_Project.docx)

**Framework:** SENSE (camera/sensors) → THINK (agent interprets instruction + sensor data, plans, selects tools) → ACT (tool calls to the Pico, which moves actuators) → CHECK (new reading, evaluate success, correct if needed) → repeat.

**Objectives:** perceive with Pico sensors + camera; interpret natural-language instructions; decide autonomously in a changing environment; control hardware through the Pico via tool calling; evaluate outcomes and correct (**propose 2 metrics**); provide verifiable evidence of decisions, tool calls and physical actions.

**Hard rules**
- **Not acceptable:** a fixed program, e.g. "detect red → run fixed motor command". The agent must decide **what** to do, **when**, and **whether more action is needed**.
- **Allowed predefined code:** reading camera/sensors, talking to the Pico, low-level motor control, safety limits, reusable tools the agent can call.
- Frameworks: LangChain or **another suitable agent framework** (so a plain OpenAI-SDK tool loop is fine).
- The instructor **may change the object, its position or the conditions** during the demo, so responses must follow what is actually observed.

**Four test scenarios** (brief gives two examples; I propose all four, see section 4):
1. Perception-based decision (example: red object left → rotate right; right → rotate left).
2. Multi-step decision and feedback (example: rotate until the red object is centered, then stop).

**Evidence per scenario:** SENSE (images/readings and what the agent was given), THINK (interpretation, plan, chosen tools, brief rationale), ACT (tool-call records, motor commands, real movement), CHECK (new readings, success evaluation, corrective actions). Simply displaying AI explanations is **not enough**: logs must match real sensor inputs, tool calls and observed movement. Private chain-of-thought need not be exposed; a decision summary plus traceable tool records is expected.

**Execution log must include:** user instruction; sensor info available to the agent; interpretation and action decision; selected tool and arguments; tool result; observed outcome and next decision.

**Deliverables**
1. Presentation slides (concept, architecture, agent design, experimental results)
2. System architecture and technical diagram (computer, camera, agent, Pico, actuators, information and command flow)
3. Working prototype that demonstrates all four scenarios
4. Demonstration video (SENSE, THINK, ACT, CHECK examples)
5. Final report (design, implementation, scenarios, results, limitations, evidence of AI-driven decisions, **representative execution logs and outcomes of all four scenarios**)

**Grading (30 points):** AI Agent Programming 10 · Live Demonstration and Oral Presentation 10 · Report 10. Working alone is allowed.

---

## 2. Current status and dev setup (updated 2026-11-30)

**Deadlines (course syllabus is outdated; these are correct)**
- **Live presentation and demonstration: Tue 1 Dec 2026, 10:00–12:00.**
- **Report and slides due: Fri 4 Dec 2026, 23:59.**
- Demonstration video: **due date not confirmed** (old syllabus said 2 days before presentation). Record a rough one tonight regardless.

**Where I am**
- [x] Plan written; brief read and plan rebuilt around it (this file).
- [x] Connected to the Raspberry Pi 5 from my Windows laptop with VS Code Remote-SSH (host entry in my laptop's `~/.ssh/config`).
- [x] Step 0 in progress: `apt update/upgrade`, enable SPI, camera test, project folder + venv, packages, `.env`.
- [ ] Next: API test (gpt-5-nano **tool calling**; vision as a second test).

**Dev workflow (decided)**
- **Edit and run directly on the Pi** through VS Code Remote-SSH (open `~/physical-ai` on the Pi). Hardware code can only be tested there.
- SSH is what VS Code needs. Raspberry Pi Connect is a separate browser tool; optional backup only.
- Pico code (MicroPython): upload with Thonny or `mpremote` (from the laptop, or from the Pi once the Pico is plugged in).
- Python env on the Pi: `python3 -m venv --system-site-packages venv` (lets the venv use the system `picamera2`). Packages: `openai python-dotenv pyserial numpy pillow opencv-python-headless gpiozero lgpio luma.oled`.
- Secrets: API key in `~/physical-ai/.env`. Never commit it; `.gitignore` has `.env` and `venv/`.
- If SSH by address fails on university WiFi: Ethernet cable between laptop and Pi, or a phone hotspot for both.

**Step 0 commands**
```bash
sudo apt update && sudo apt full-upgrade -y
sudo raspi-config nonint do_spi 0 && sudo reboot
# after reconnecting:
rpicam-hello --list-cameras
rpicam-still -o test.jpg --width 640 --height 480
mkdir -p ~/physical-ai/{pi,pico,assets,data/runs} && cd ~/physical-ai
python3 -m venv --system-site-packages venv && source venv/bin/activate
pip install openai python-dotenv pyserial numpy pillow opencv-python-headless gpiozero lgpio luma.oled
```
If no camera is listed: check the CSI ribbon (the Pi 5 uses the smaller connector, so it needs the right cable), its orientation, and that it is fully seated with the Pi powered off.

---

## 3. Hardware

| Part | Role |
|---|---|
| Raspberry Pi 5 | "Computer": runs the agent, camera, OLED, logging |
| Arducam OV5647 (CSI) | SENSE. **Mounted on the pan servo** (light mount, leave ribbon slack) |
| **Pico RP2040 + breakout board** | All actuator control and Pico sensors; talks to the Pi over USB serial |
| **Servos A+B, "pan" and "tilt"** (9g servos in the **pan-tilt bracket**) | Carry the camera: pan turns left/right, tilt looks up/down. Used in scenarios 1–3 (and 4 to face the person) |
| **Servo C, "dial"** (9g) | **Optional (Tier 3):** mood hand over a printed half-circle label. Not needed for the four scenarios |
| Spare 9g servos | I have 9 in total, so spares are available if one burns out or jitters |
| PIR motion sensor | Presence, **wired to the Pico** (brief wants "Pico board sensors") |
| Grove rotary angle sensor | User feedback knob, on the Pico ADC |
| Grove temperature and humidity sensor | Extra Pico sensor readings given to the agent |
| Buzzer, LED, buttons (on breakout) | Feedback and confirm button |
| Waveshare 1.5" OLED, **SSD1327** 128×128, 16-gray | Status display on the Pi, **SPI**; PH2.0 7-pin to Dupont cable |
| ESP-01 | Not used |

### Key decisions
- **Pico = actuator + sensor hub.** The agent only moves anything by calling a tool that sends a serial command to the Pico.
- **Servo power from a separate 5 V supply**, ground shared with the Pico. Never from the Pico's 3V3 pin, and not from the Pi's USB ports. Three 9g servos can draw several hundred mA each when moving or stalled, so use a supply rated **2 A or more**, and add a 470–1000 µF capacitor across the servo rail if the Pico resets. Don't move all three at once (the agent's tools move one servo per call anyway).
  - **Power options (my parts):** (a) **MB102 breadboard supply (5 V, 700 mA)**: OK for first tests with one servo moving at a time, but marginal for three; watch for Pico resets, jitter, or a hot regulator, and prefer feeding it from USB 5 V rather than a high-voltage barrel input (check the board's switch/jumper settings). (b) **3S LiPo + 15 A ESC's 5 V BEC**: plenty for three 9g servos *if the BEC is rated about 2 A or more* (read the ESC label; check with a multimeter that it outputs 5 V when the battery is connected, before attaching anything). Use only the BEC's red/black wires on the **servo rail** (leave the ESC signal wire unconnected), and never join the BEC 5 V to the Pico's VBUS/5 V pin while the Pico is on USB. A LiPo is optional for a desk demo; use proper connectors, never charge it unattended, and keep it from shorting. (c) A **5 V ≥2 A USB adapter or power bank** is the simplest safe option. **I have a USB-A power bank**, so: take a spare USB-A cable and cut the far end (or use a USB-A plug-to-screw-terminal adapter), strip the **red (+5 V)** and **black (GND)** wires, and trim/insulate the data wires (green/white). **Confirm red/black with a multimeter** (cheap cables can differ) before connecting. Connect red to the servo V+ rail, black to the servo GND rail, and join that GND to the Pico GND. Add the capacitor across the rail. Alternatively feed the MB102's USB input from the bank and use its breadboard rails (measure the rail under load). Power-bank caveat: some banks **switch off when the current is very low** (idle servos draw little); use a bank with an "always on / low-current" mode, or press its button again, and test by leaving it powered for several minutes.
  - **Rule:** only the **grounds** are shared between the servo supply and the Pico; the 5 V of the servo supply goes only to the servo V+ wires.
- **Safety in firmware:** clamp pan to about 20–160° and tilt to about 50–130° (tune so the camera and its ribbon never hit the bracket), clamp dial to 0–180°, limit step size, `STOP` command, and a max-step limit in the agent loop.
- **Calibrate once before the agent runs** (15 min): which direction each servo turns the view (set `PAN_SIGN`/`TILT_SIGN` in `config.py`), the camera's real field of view (`FOV_H_DEG`, `FOV_V_DEG`: rotate by a known angle and see how far a marker shifts; the OV5647 is roughly 50–65° wide depending on the lens, so measure it), and the pan/tilt limits. The agent gets these numbers in its system prompt.
- **Pi 5 GPIO:** `RPi.GPIO` doesn't work; use `gpiozero`/`lgpio` (only the OLED needs the Pi's pins now).
- **Voice and AirPods:** dropped from the core plan. Typed instructions are fine for the brief; speech is optional later.

---

## 4. The four test scenarios (proposed; confirm with the instructor whether the group chooses them)

All four use the **same agent and the same tools**. Only the typed instruction changes. Objects: have **red, green, blue and yellow** items ready, since the instructor may change them.

| # | Scenario | Example instruction | What the agent must do | CHECK |
|---|---|---|---|---|
| **1** | Perception-based decision | "If the red object is on the left of the view, rotate right; if it's on the right, rotate left." | Look, interpret position, choose direction and amount, call `rotate_pan_by` | Look again; confirm the object moved toward the center or the action matched the rule |
| **2** | Multi-step with feedback | "Rotate until the red object is at the center of the view, then stop." | Look → rotate → look → rotate … until centered | Stops only when verified centered (within tolerance), otherwise corrects |
| **3** | Search in a changing scene | "Find the green object and center it." (object starts out of view, or is moved mid-run) | If not found, plan a sweep; once seen, center it; recover if it is lost | Verifies it is centered; re-searches if the object disappeared |
| **4** | Pico sensor + camera conditional | "If someone is nearby, find the green paper and center it; if nobody is there, return the camera to the home position and beep." | Read the Pico PIR (and temperature), choose the branch, then run the camera loop or return home and beep; optionally show status on the OLED | Re-read the PIR and verify the outcome (paper centered, or camera back at home and beep done); handle the case where the sensor state changes mid-run |

**Pan-tilt note:** scenarios 1–2 can be run **pan-only** (horizontal) first, since the brief's examples are left/right. Tilt is then switched on for scenario 3 and for any "center it" instruction, where the object must be centered on both axes. Start with pan only if time is short; tilt uses the same tools and logs.

**Metrics (2 required; I add extras)**
1. **Centering accuracy:** final horizontal offset of the target at stop (normalized, target |x| ≤ 0.10) and **task success rate**.
2. **Efficiency:** number of agent steps and seconds to converge.
- Extras: tool-call validity rate, decision consistency (action matches the observed position), per-step latency, and, for scenario 4, whether the chosen branch matched the sensor state.

---

## 5. Software architecture

```
 Typed instruction ─▶ ┌──────────────── Raspberry Pi 5 ───────────────────┐
                      │ agent.py  (gpt-5-nano, tool-calling loop)         │
                      │   │  THINK                                        │
                      │   ├─ SENSE tools: find_object, look_at_person,    │
                      │   │               read_sensors, wait_for_feedback │
                      │   ├─ ACT tools:   rotate pan/tilt, set_dial,      │
                      │   │               show_text, beep, finish         │
                      │   └─ logger.py → data/runs/<ts>/log.jsonl + jpgs  │
                      │ camera.py (picamera2)   vision.py (OpenCV)        │
                      │ oled.py (SSD1327, SPI)  pico_link.py (serial) ────┼──▶ Pico
                      └───────────────────────────────────────────────────┘      │
                                   ▲ camera on pan servo                          ├─ pan+tilt servos (cam)
                                   └──────────────────────────────────────────────├─ dial servo
                                                                                  ├─ PIR, temp/humidity, knob, buttons
                                                                                  └─ buzzer / LED
```

### How the four stages are implemented

| Stage | Implementation | Evidence it leaves |
|---|---|---|
| **SENSE** | Predefined, read-only tools return **numbers or short text**: `find_object` (a fresh `picamera2` frame → OpenCV color mask → centroid `x`,`y` and size), `read_sensors` (Pico: PIR, temp/humidity, knob, current pan/tilt/dial angles), `look_at_person` (optional, Tier 3: one gpt-5-nano vision call), `wait_for_feedback` (knob/button). | Annotated frame saved per observation; sensor snapshot in the log |
| **THINK** | The agent (gpt-5-nano) receives the typed instruction, the calibration facts, and the history of observations and results. It chooses **which tool, what step size, and when to stop**. Nothing in the code encodes "if left then rotate right". It emits tool calls with a one-sentence `rationale`. | Decision summary and the tool call with arguments in the log |
| **ACT** | A tool call becomes a serial command (`PAN`, `TILT`, `DIAL`, …) via `pico_link.py`. The Pico firmware clamps the value, moves the servo, and replies `OK`/`ERR`; that reply is returned to the agent as the tool result. | Command sent, Pico reply, and the real movement (visible in the next frame and in `read_sensors`) |
| **CHECK** | After any ACT the agent must observe again (`find_object` / `read_sensors` / `wait_for_feedback`), compare the new reading with the goal (for example |x| ≤ 0.10), and either correct (another step), search, or `finish`. The harness **rejects `finish` if no observation followed the last action** and returns an error the agent must handle, so the agent cannot declare success blindly. `MAX_STEPS` ends runaway loops (logged as a failure). | New observation and outcome in the next log line; final `finish(success, summary)` |

**Color-detection notes (`vision.py`)**
- Use **HSV**, not RGB. **Red wraps around the hue axis**, so it needs two ranges (about 0–10 and 170–180 in OpenCV units); green, blue and yellow need one each. Store the ranges per color in `config.py`.
- Pick the **largest contour** above a minimum area (ignores specks and other small objects); return `found: false` if none.
- Capture a **fresh frame** for every call (don't reuse a stale buffered one), and lock exposure/white balance if the camera controls allow it, so brightness doesn't change the colors mid-run.
- Matte paper works better than glossy (glare turns paper white). Avoid backlighting and keep a plain background.
- Add a `vision.py --calibrate` mode that shows the HSV of the center pixel and the mask, so the thresholds can be re-tuned in a minute under the venue's lighting, or for a new color from the instructor.

Why the loop is closed: each run is `SENSE → THINK → ACT → CHECK → SENSE → …`, driven by the model's own decisions, until it verifies the goal or gives up.

### Tools exposed to the agent
**SENSE (predefined, read-only; allowed by the brief)**
```python
find_object(color: "red"|"green"|"blue"|"yellow")
  -> {found: bool, x: -1..1 (left..right), y: -1..1, area: 0..1}   # OpenCV HSV threshold on a fresh frame
look_at_person(question: str)
  -> text of visible cues (eyes open/closed, yawning, smiling, posture)   # OPTIONAL (Tier 3): separate gpt-5-nano vision call; face/mood analysis dropped for now
read_sensors()
  -> {pir: bool, temp_c, humidity, knob_deg, pan_deg, tilt_deg, dial_deg} # from the Pico
wait_for_feedback(timeout_s: int)
  -> {knob_deg, button: bool}                                             # human feedback for scenario 4
```
**ACT (all go through the Pico)**
```python
rotate_pan_by(delta_deg: int, rationale: str)    # clamped, e.g. |delta| <= 30; + = view turns right
rotate_tilt_by(delta_deg: int, rationale: str)   # clamped, e.g. |delta| <= 20; + = view turns up
rotate_pan_to(angle_deg: int, rationale: str)    # absolute, used for sweeps and returning to 90°
set_dial(state: "sleepy"|"calm"|"focused"|"energetic"|"stressed", rationale: str)   # OPTIONAL (Tier 3)
show_text(message: str)                          # OLED, <= 40 chars
beep(pattern: "short"|"double")
finish(success: bool, summary: str)              # ends the run; must follow a CHECK
```
`x` is a position-based, signed value with negative on the left, so the agent has to reason about direction (including the sign flip when the camera rotates). **Do not hard-code the direction rule in the tools.** Only the instruction and the agent decide. `y` is also signed (negative = top of the image), so with tilt the agent can center an object on **both** axes; "center" means |x| and |y| both within tolerance (about 0.10) unless the instruction says otherwise.

### Agent loop (`agent.py`)
1. Read the typed instruction. Create `data/runs/<timestamp>/`.
2. Loop up to `MAX_STEPS` (about 10): call gpt-5-nano with the instruction, history and tools (`reasoning_effort="minimal"` or `"low"`).
3. Execute each requested tool; append the tool result; **log** instruction, sensor snapshot, decision, tool + args, result, saved frame path.
4. After any ACT, the system prompt requires a **CHECK** (call `find_object` or `read_sensors` again) before concluding.
5. End when the agent calls `finish(...)`, or on `MAX_STEPS` / timeout / `STOP` (logged as a failure).

### System prompt (draft)
> You control a camera mounted on a pan-tilt bracket (pan 20–160°, tilt 50–130°, 90 = straight ahead; increasing pan turns the view right and increasing tilt turns it up [confirm after calibration]; the lens covers about FOV_H° horizontally and FOV_V° vertically) and a dial servo, through tools. Follow the user's instruction using the observed scene, not assumptions. Plan, call tools one or a few at a time, and **after every physical action, verify the result with a new observation** before deciding whether to continue. Include a one-sentence `rationale` with each action. Use small steps when close to the target. Only call `finish` when you have verified the outcome (or after you have decided it cannot be achieved). Never claim a result you have not observed.

### Execution log format (`log.jsonl`, one JSON object per step)
```json
{"run":"2026-12-01T09:41:12","step":3,"instruction":"Rotate until the red object is at the center, then stop.",
 "sensors":{"pan_deg":105,"temp_c":29.4,"humidity":61,"pir":true},
 "observation":{"tool":"find_object","args":{"color":"red"},"result":{"found":true,"x":0.34,"y":0.02,"area":0.04},"frame":"step3.jpg"},
 "decision":{"summary":"Object is right of center; rotate right a small amount","tool":"rotate_pan_by","args":{"delta_deg":-10,"rationale":"x=0.34 right of center"}},
 "tool_result":{"ok":true,"pan_deg":95},
 "outcome":"awaiting CHECK","latency_s":1.8}
```
Save annotated frames (a marker at the detected centroid and the image center line) so the log and the pictures can be matched. **Keep logs consistent with the real tool results**, since the rubric specifically says explanation alone is not enough.

### Serial protocol (Pi ⇄ Pico, newline-terminated; every command returns `OK ...` or `ERR ...`)
| Pi → Pico | Meaning | Pico reply |
|---|---|---|
| `PAN <deg>` | Move pan servo (clamped) | `OK PAN <deg>` |
| `TILT <deg>` | Move tilt servo (clamped) | `OK TILT <deg>` |
| `DIAL <deg>` | Move dial servo | `OK DIAL <deg>` |
| `BEEP <ms>` / `LED <0/1>` | Buzzer / LED | `OK` |
| `READ` | Sensors | `SENS <temp> <hum> <knob_deg> <pir> <pan> <tilt> <dial>` |
| `STOP` | Halt and hold position | `OK STOP` |
| (async) | Button | `BTN <n>` |

---

## 6. Models (course-provided API)

| Model | Use |
|---|---|
| **gpt-5-nano** | The agent (tool calling). Vision (`look_at_person`) is optional, Tier 3. Use `reasoning_effort` minimal/low and `detail: "low"`, about 512 px frames. |
| **text-embedding-3-small** | **Optional (Tier 3):** episode memory of scenario-4 corrections. Not needed by the brief. |
| **gpt-image-2** | **Optional (Tier 3), offline only:** dial-face art and OLED icons. |

Colors are found with **OpenCV**, not the LLM, because pixel centroids are far more reliable than a vision model's guess at position. That is allowed ("reading camera data" and "reusable tools"). The LLM decides what to do with the numbers.

**First tests**
1. **Plain tool calling** (no image): give the model fake `find_object` / `rotate_pan_by` tools and a typed instruction; confirm it returns tool calls and continues after tool results. **This is what Tier 1 depends on.**
2. **Vision** (optional, only if the mood dial is added later), snippet below. If gpt-5-nano rejects images, send MediaPipe face features as text instead.

```python
import base64
from openai import OpenAI

client = OpenAI()  # or OpenAI(base_url="...", api_key="...") for the course endpoint
img = base64.b64encode(open("test.jpg", "rb").read()).decode()
tools = [{"type": "function", "function": {
    "name": "set_dial", "description": "Point the dial at the user's perceived state",
    "parameters": {"type": "object", "properties": {
        "state": {"type": "string", "enum": ["sleepy", "calm", "focused", "energetic", "stressed"]},
        "rationale": {"type": "string"}}, "required": ["state", "rationale"]}}}]
r = client.chat.completions.create(
    model="gpt-5-nano", reasoning_effort="minimal", tools=tools,
    messages=[{"role": "user", "content": [
        {"type": "text", "text": "Look at this person and call set_dial."},
        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{img}", "detail": "low"}}]}])
print(r.choices[0].message.tool_calls)
```
Parameter names can differ by SDK version; adjust if it errors.

---

## 7. Wiring

**OLED (SSD1327, SPI) to Pi 5** (enable SPI first)

| OLED | Pi 5 pin |
|---|---|
| VCC | 3.3V (pin 1) |
| GND | GND (pin 6) |
| DIN (MOSI) | GPIO10 (pin 19) |
| CLK (SCK) | GPIO11 (pin 23) |
| CS | GPIO8 / CE0 (pin 24) |
| DC | GPIO25 (pin 22) |
| RST | GPIO27 (pin 13) |

Check the PH2.0 cable's wire colors against the module's silkscreen before powering on.

**Pico side (confirm exact pins against the breakout board's labels)**
- Pan servo signal: PWM pin (e.g. GP14). Tilt servo: PWM pin (e.g. GP13). Dial servo: PWM pin (e.g. GP15). All three servo V+ wires to the external 5 V rail (with a bulk capacitor), grounds common with the Pico.
- PIR: VCC to 5 V (VBUS), GND, OUT to a GPIO (e.g. GP22; most PIR outputs are 3.3 V, verify yours).
- Rotary sensor: Grove port on an ADC pin (GP26/27/28). Temp/humidity: Grove digital or I2C port depending on the sensor (DHT11/DHT20; check the label).
- Buzzer and buttons: on the breakout board. Pico to Pi 5: USB (serial `/dev/ttyACM0`).

**Camera mount:** camera board fixed to the tilt platform of the pan-tilt bracket (screws, zip ties, or a small dab of hot glue), the bracket on a stable, weighted or clamped base, the ribbon with slack and strain relief so the pan/tilt motion never pulls it. Keep the load light (just the board) to avoid jitter, and test the full travel by hand before powering the servos. Mount the dial servo separately on the front panel.

---

## 8. Build order (for the 1 Dec 10:00 demo)

### Scope tiers
| Tier | What | Scenarios | When |
|---|---|---|---|
| **1. Core (must work)** | Pico pan/tilt servos + serial; camera + OpenCV `find_object`; agent loop with tools, CHECK and execution log | **1 and 2** | Tonight |
| **2. Needed for all four** | Search/recovery behaviour; PIR + temperature + buzzer on the Pico; OLED status display (optional) | **3 and 4** | Tonight if Tier 1 is solid |
| **3. After the demo** | Accuracy experiments, mood dial + face analysis (dial servo, `look_at_person`, knob feedback), embedding memory, gpt-image-2 art, voice/TTS, polish | report | 2–3 Dec |

Rule: **do not start a higher tier until the lower one works end to end. Freeze new features at about 22:30.**

### Schedule (Bangkok time, Mon 30 Nov → Tue 1 Dec)
| Time | Goal | Done when |
|---|---|---|
| now–16:45 | Step 0: finish Pi setup | `rpicam-still` saves a photo |
| 16:45–17:15 | **API test 1:** plain tool calling with fake tools and an instruction | Model calls tools and continues after results |
| 17:15–18:30 | **Pico firmware:** pan, tilt and dial servos, `PAN/TILT/DIAL/READ/STOP/BEEP`, clamps, OK/ERR replies; `pico_link.py` | `PAN 60` moves the servo from the Pi terminal; `READ` returns values |
| 18:30–19:00 | Break | — |
| 19:00–20:30 | **Pi core:** `camera.py`, `vision.py` (`find_object`), `agent.py` loop, `logger.py`; test scenarios 1 and 2 on a desk | Agent centers a red object using real tool calls; log and frames saved |
| 20:30–21:30 | **Mount the camera on the pan-tilt bracket**, calibrate directions, limits and field of view, tune color thresholds and step sizes; repeat scenarios 1, 2, 3 | Reliable on repeated runs, including a different color |
| 21:30–22:30 | **Tier 2:** PIR + temperature in `read_sensors`, buzzer, scenario 4 (sensor-conditioned branch); OLED status if time allows | Scenario 4 runs end to end |
| 22:30–23:30 | **Freeze.** Record a backup demo video, back up code and logs, write a README | Video exists; demo script written |
| 23:30 | Sleep | — |
| 07:30–09:00 | Re-test all four scenarios twice, check power/WiFi (phone hotspot), pack objects and printed dial face | Two clean runs in a row |
| 10:00 | **Demo** | — |

### Demo-day fallbacks
- **WiFi or API fails:** switch to the phone hotspot; if that fails, show the recorded video and saved logs and say so honestly.
- **Color detection unreliable under venue lighting:** use saturated objects and add a quick threshold-calibration script (`vision.py --calibrate`); avoid backlighting.
- **Servo jitter or brown-out:** check the external 5 V supply and the common ground; lower the step size.
- **Agent loops forever:** `MAX_STEPS`, `STOP` command and a keyboard interrupt that sends `STOP`.
- **Instructor changes the object:** the tools take a color argument; keep four colors ready and a calibration script handy.

### 2–3 Dec (before the 4 Dec 23:59 deadline)
- Run the trials (about 10 each for scenarios 1 and 2, 5 for 3, 10 for 4), compute the two metrics and the extras, and build the result tables.
- Write the report: concept, architecture diagram, hardware, agent/tool design, four scenarios with **representative execution logs**, results, limitations, ethics.
- Finish the slides and the final video if a better one is wanted.

### Suggested repo layout
```
physical-ai/
├── pico/main.py            # MicroPython firmware (servos, sensors, serial, clamps)
├── pi/
│   ├── agent.py            # tool-calling loop, system prompt, MAX_STEPS
│   ├── tools.py            # tool schemas + implementations (SENSE and ACT)
│   ├── vision.py           # OpenCV find_object, calibrate
│   ├── camera.py           # picamera2 capture
│   ├── pico_link.py        # serial protocol, OK/ERR parsing
│   ├── oled.py             # SSD1327 status display
│   ├── logger.py           # JSONL log + annotated frames
│   ├── run.py              # CLI: type an instruction, run the agent
│   └── config.py           # angles, limits, colors (HSV), pins
├── data/runs/<timestamp>/  # log.jsonl + step*.jpg for each run
├── assets/                 # dial face, optional icons
├── README.md
├── requirements.txt        # openai, python-dotenv, pyserial, numpy, pillow, opencv-python-headless, gpiozero, lgpio, luma.oled
└── .env                    # API key (do NOT commit)
```

---

## 9. How the rubric is earned

| Criterion | Points | Evidence in this plan |
|---|---|---|
| **AI Agent Programming** | 10 | A real tool-calling agent (not a fixed script); SENSE/ACT tool separation; closed-loop CHECK; safety limits and `MAX_STEPS`; modular code with README; secrets kept out of code; execution logs that match actual tool results |
| **Live demo and oral presentation** | 10 | All four scenarios run live with the instruction typed on the spot; show the log and annotated frames as the agent runs; handle a changed object or position from the instructor; explain SENSE/THINK/ACT/CHECK and architecture; state limitations; stay within the time |
| **Report** | 10 | The deliverables in section 1: architecture diagram, design, four scenarios with logs and outcomes, two metrics with numbers, limitations, evidence of AI-driven decisions |

## 10. Evaluation plan (for the report)
- **Metrics:** (1) centering accuracy + success rate; (2) steps and time to converge. Extras: tool-call validity, decision consistency, latency, physical-ai/knob agreement.
- **Trials:** about 10 for scenario 1, 10 for scenario 2 (varied start positions), 5 for scenario 3 (including moving the object mid-run), 10 for scenario 4.
- **Reporting:** a results table per scenario, one representative successful log and one failure/recovery log each, with annotated frames.
- **Limitations to discuss:** lighting sensitivity, color thresholds, single camera, servo backlash, latency of API calls, face cues not equal to feelings.

## 11. Safety and ethics
- Servo limits and step caps in firmware; `STOP` command; max steps; separate servo supply with common ground; keep the camera mount light and clear of fingers.
- If the optional mood dial is added later, it reports how someone **seems**, not a diagnosis, and the user can always override with the knob.
- Frames are saved locally as evidence for the tests; the tests use colored paper, and any face frames (optional mood dial) are used only with the person's agreement and not shared. The API key stays in `.env`.

## 12. Open items
- [x] **Ask the instructor:** are the four scenarios fixed or chosen by me? Will they change the object or color? Is typed input acceptable for the natural-language instruction? Is the video required, and by when?
- [ ] Course API base URL / key format; does gpt-5-nano accept images and tool calling (run the two tests)?
- [ ] Pico breakout pin labels (servo PWM pins, Grove ADC port, PIR pin, buzzer, buttons).
- [ ] Temp/humidity sensor model (DHT11 / DHT20 / other).
- [x] Servos: 9× 9g servos and a pan-tilt bracket for 9g servos are available.
- [x] Servo power candidates: MB102 module (5 V, 700 mA) available; 3S LiPo + 15 A ESC (BEC) obtainable.
- [x] Servo supply decided: start with the **MB102 powered through its USB input from the power bank** (measure the 5 V rail under load; one servo moving at a time). If the Pico resets or servos jitter, switch to the cut-USB-cable feed from the power bank or the ESC BEC (confirm its amp rating on the label).
- [x] How to fix the camera to the bracket (screws, zip ties, hot glue)?
- [x] Camera detected? (`rpicam-hello --list-cameras`)
- [x] Objects: red, green, blue and yellow items; a printed half-circle dial face.
- [x] Demo logistics: power outlet, display/HDMI for the Pi, venue WiFi (phone hotspot as backup).
- [x] Pi reachable over SSH from VS Code.
- [x] Deadlines: demo Tue 1 Dec 10:00–12:00; report and slides Fri 4 Dec 23:59.
- [x] `Group_Project.docx` read; plan rebuilt around it.