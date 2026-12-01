"""API test 1: plain tool calling against a SIMULATED pan camera (no hardware).

Passes when the model:
  1. calls find_object before acting,
  2. rotates in the right direction with sensible step sizes,
  3. re-checks after every rotation (CHECK),
  4. calls finish(success=True) only once |x| <= 0.10.

Run from ~/physical-ai with the venv active:
    python pi/api_test.py
    python pi/api_test.py "Find the red object and center it" --start 40
This loop is the skeleton that agent.py will grow from.
"""
import argparse
import json
import os
import time
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI, BadRequestError

load_dotenv(Path(__file__).resolve().parents[1] / ".env")
# The SDK reads OPENAI_API_KEY and (if set) OPENAI_BASE_URL from the environment,
# so a course endpoint only needs OPENAI_BASE_URL=... in .env.
MODEL = os.getenv("AGENT_MODEL", "gpt-5-nano")
EFFORT = os.getenv("REASONING_EFFORT", "low")  # minimal | low | medium
MAX_STEPS = 12

# ---------------- simulated world ----------------
FOV_H = 54.0            # degrees, placeholder until calibrated
PAN_MIN, PAN_MAX = 20, 160


class FakeWorld:
    def __init__(self, obj_az: float, pan: float = 90.0):
        self.obj_az = obj_az  # object bearing in pan-degrees (90 = straight ahead)
        self.pan = pan

    def find_object(self, color: str):
        if color != "red":
            return {"found": False}
        x = (self.obj_az - self.pan) / (FOV_H / 2)  # + = right of centre
        if abs(x) > 1:
            return {"found": False}
        return {"found": True, "x": round(x, 3), "y": 0.02, "area": 0.04}

    def rotate_pan_by(self, delta_deg: int, rationale: str = ""):
        delta = max(-30, min(30, int(delta_deg)))
        self.pan = max(PAN_MIN, min(PAN_MAX, self.pan + delta))
        return {"ok": True, "pan_deg": self.pan, "clamped": delta != delta_deg}


# ---------------- tool schemas ----------------
def fn(name, desc, props, required):
    return {"type": "function", "function": {
        "name": name, "description": desc,
        "parameters": {"type": "object", "properties": props,
                       "required": required, "additionalProperties": False}}}


TOOLS = [
    fn("find_object",
       "SENSE: take a fresh camera frame and locate the largest object of a colour. "
       "x and y are -1..1 (x<0 left of centre, x>0 right; y<0 top). found=false if not visible.",
       {"color": {"type": "string", "enum": ["red", "green", "blue", "yellow"]}}, ["color"]),
    fn("rotate_pan_by",
       "ACT: rotate the camera's pan servo by delta_deg (|delta| <= 30). "
       "Positive turns the view RIGHT, negative turns it LEFT.",
       {"delta_deg": {"type": "integer"},
        "rationale": {"type": "string", "description": "one sentence"}},
       ["delta_deg", "rationale"]),
    fn("finish",
       "End the run. Only call after a fresh observation has verified the outcome.",
       {"success": {"type": "boolean"}, "summary": {"type": "string"}},
       ["success", "summary"]),
]

SYSTEM = f"""You control a camera on a pan servo through tools (pan range {PAN_MIN}-{PAN_MAX} deg,
90 = straight ahead, positive rotate_pan_by turns the view right). The lens covers about {FOV_H:.0f} deg
horizontally, so x=1.0 is about {FOV_H/2:.0f} deg right of centre.
Follow the user's instruction using what you observe, not assumptions.
After EVERY physical action, call find_object again to verify before deciding the next step.
"Centered" means |x| <= 0.10. Use smaller steps when close. If the object is not visible, decide how to search.
Only call finish after a fresh observation verified the outcome, or once you decide it cannot be achieved."""


def run(instruction: str, start_az: float):
    client = OpenAI()
    world = FakeWorld(obj_az=start_az)
    messages = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": instruction}]
    acted_since_check = False
    extra = {"reasoning_effort": EFFORT} if EFFORT else {}

    print(f"model={MODEL} effort={EFFORT or '-'} object at pan {start_az} deg, camera at 90\n")
    for step in range(1, MAX_STEPS + 1):
        t0 = time.time()
        try:
            r = client.chat.completions.create(model=MODEL, messages=messages, tools=TOOLS, **extra)
        except BadRequestError as e:
            if extra:  # endpoint may not accept reasoning_effort: retry once without it
                print(f"! reasoning_effort rejected ({e.message[:80]}); retrying without it")
                extra = {}
                r = client.chat.completions.create(model=MODEL, messages=messages, tools=TOOLS)
            else:
                raise
        msg = r.choices[0].message
        dt = time.time() - t0
        usage = getattr(r, "usage", None)
        tok = f"{usage.prompt_tokens}+{usage.completion_tokens} tok" if usage else ""

        if not msg.tool_calls:
            print(f"[{step}] ({dt:.1f}s {tok}) TEXT, no tool call: {msg.content!r}")
            messages.append({"role": "assistant", "content": msg.content or ""})
            messages.append({"role": "user", "content": "Continue by calling a tool."})
            continue

        messages.append({"role": "assistant", "content": msg.content,
                         "tool_calls": [{"id": tc.id, "type": "function",
                                         "function": {"name": tc.function.name,
                                                      "arguments": tc.function.arguments}}
                                        for tc in msg.tool_calls]})
        for tc in msg.tool_calls:
            name = tc.function.name
            try:
                args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                args = None
            if args is None:
                result = {"error": "arguments were not valid JSON"}
            elif name == "find_object":
                result = world.find_object(**args)
                acted_since_check = False
            elif name == "rotate_pan_by":
                result = world.rotate_pan_by(**args)
                acted_since_check = True
            elif name == "finish":
                if acted_since_check:
                    result = {"error": "Rejected: you acted but did not observe afterwards. Call find_object first."}
                else:
                    print(f"[{step}] ({dt:.1f}s {tok}) finish {args}")
                    final = world.find_object("red")
                    ok = final.get("found") and abs(final["x"]) <= 0.10
                    print(f"\nGround truth: {final}  ->  {'PASS' if ok == args.get('success') else 'MISMATCH'}")
                    return
            else:
                result = {"error": f"unknown tool {name}"}
            print(f"[{step}] ({dt:.1f}s {tok}) {name} {args} -> {result}")
            messages.append({"role": "tool", "tool_call_id": tc.id, "content": json.dumps(result)})
    print("\nFAIL: hit MAX_STEPS without finish")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("instruction", nargs="?",
                   default="Rotate until the red object is at the center of the view, then stop.")
    p.add_argument("--start", type=float, default=112, help="object bearing in pan-degrees (90 = ahead)")
    a = p.parse_args()
    run(a.instruction, a.start)
