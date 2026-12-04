"""SENSE -> THINK -> ACT -> CHECK tool-calling loop. The model decides everything; this file only
executes tool calls, enforces safety (MAX_STEPS, no `finish` without a fresh observation) and logs."""
import json
import time

from openai import BadRequestError, OpenAI

import config
from tools import ACT, END, KIND, SCHEMAS, SENSE

SYSTEM = f"""You control a camera mounted on a pan servo, through tools. The Raspberry Pi Pico moves the servo.
Geometry: pan {config.PAN_LIMITS[0]}-{config.PAN_LIMITS[1]} deg, home = {config.HOME[0]} (straight ahead). \
rotate_pan_by with a positive delta turns the camera view to the RIGHT, so objects in the image move LEFT (x decreases); \
a negative delta turns the view LEFT, so objects move RIGHT (x increases). The lens covers about {config.FOV_H_DEG:.0f} deg \
horizontally, so x=+-1.0 is about {config.FOV_H_DEG/2:.0f} deg from the centre of the view: to centre an object at x, turn by \
roughly x * {config.FOV_H_DEG/2:.0f} deg towards it.
Colours available: {', '.join(config.COLORS)}. "Centered" means |x| <= {config.CENTER_TOL}. Only horizontal position (x) matters.

Rules:
- Follow the user's instruction using what you OBSERVE, not assumptions. The scene may change while you work.
- Observe first (find_object / read_sensors) before choosing an action.
- After EVERY physical action, observe again to verify the result before deciding whether to continue.
- If an observation shows the object moved the opposite way to what you expected, trust the observation and reverse.
- If the object is not visible, decide how to search.
- Include a one-sentence rationale with each action. Never claim a result you have not observed.
- As soon as a NEW observation shows the goal is met, call finish(success=true). Do not keep adjusting.
- Call finish(success=false) once you decide the goal cannot be achieved. You have at most {config.MAX_STEPS} turns.
- Every turn must be a tool call."""


def _chat(client, messages, extra):
    """extra holds optional keys (tool_choice, reasoning_effort). If the endpoint rejects one, drop it and retry."""
    while True:
        try:
            return client.chat.completions.create(model=config.MODEL, messages=messages, tools=SCHEMAS, **extra), extra
        except BadRequestError as e:
            if not extra:
                raise
            drop = next((k for k in extra if k in str(e)), next(iter(extra)))
            print(f"! endpoint rejected '{drop}' ({str(e)[:80]}) -> retrying without it")
            extra = {k: v for k, v in extra.items() if k != drop}


def run_agent(instruction, tools, logger, max_steps=None):
    max_steps = max_steps or config.MAX_STEPS
    client = OpenAI()
    extra = {"tool_choice": "required"}                       # no turns wasted on text replies
    if config.REASONING_EFFORT:
        extra["reasoning_effort"] = config.REASONING_EFFORT
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": instruction}]
    acted_since_obs, n_calls, n_invalid, ended = False, 0, 0, "max_steps"
    last_act_failed = False
    finish_args = None

    print(f"\n> {instruction}\n  run dir: {logger.dir}\n")
    for step in range(1, max_steps + 1):
        tools.step = step
        t0 = time.time()
        r, extra = _chat(client, messages, extra)
        latency = round(time.time() - t0, 2)
        msg = r.choices[0].message
        if msg.content:
            print(f"[{step}] model: {msg.content[:200]}")

        if not msg.tool_calls:
            logger.write(step=step, kind="NOTE", decision={"summary": msg.content}, latency_s=latency)
            messages += [{"role": "assistant", "content": msg.content or ""},
                         {"role": "user", "content": "Continue by calling a tool."}]
            continue

        messages.append({"role": "assistant", "content": msg.content, "tool_calls": [
            {"id": tc.id, "type": "function",
             "function": {"name": tc.function.name, "arguments": tc.function.arguments}}
            for tc in msg.tool_calls]})

        for tc in msg.tool_calls:
            name = tc.function.name
            n_calls += 1
            try:
                args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                args = None
            kind = KIND.get(name, "UNKNOWN")
            sensors_before = tools.snapshot()

            if args is None or kind == "UNKNOWN":
                result = {"ok": False, "error": "invalid tool call (unknown tool or bad JSON arguments)"}
                n_invalid += 1
            elif name == "finish":
                if last_act_failed and (args or {}).get("success"):
                    result = {"ok": False, "error": "Rejected: your last action failed, so the camera did not move as "
                                                    "intended. Fix that or call finish with success=false."}
                    n_invalid += 1
                elif acted_since_obs:
                    result = {"ok": False, "error": "Rejected: you acted but have not observed since. "
                                                    "Call find_object or read_sensors to verify first."}
                    n_invalid += 1
                else:
                    result = {"ok": True}
                    finish_args = args
                    ended = "finish"
            else:
                result = tools.execute(name, args)
                if kind == ACT:
                    last_act_failed = not result.get("ok")
                if "STOPPED" in str(result.get("error", "")):
                    ended = "pico_stopped"                         # hardware refused: end honestly, never claim success
                if kind == ACT and result.get("ok"):
                    acted_since_obs = True
                elif kind == SENSE and "error" not in result:
                    acted_since_obs = False
                if "error" in result or result.get("ok") is False:
                    n_invalid += 1

            frame = result.pop("_frame", None)
            summary = (args or {}).get("rationale") or (msg.content or "")[:200] or None
            logger.write(step=step, kind=kind, tool=name, args=args, result=result, frame=frame,
                         sensors_before=sensors_before, sensors_after=tools.snapshot(),
                         decision={"summary": summary}, latency_s=latency,
                         awaiting_check=acted_since_obs)
            print(f"[{step}] {kind:5} {name} {args} -> {result}" + (f"  [{frame}]" if frame else ""))
            messages.append({"role": "tool", "tool_call_id": tc.id, "content": json.dumps(result)})
            if ended in ("finish", "pico_stopped"):
                break
        if ended in ("finish", "pico_stopped"):
            break

    last = tools.last_find or {}
    out = logger.summary(
        ended_by=ended, success_claimed=(finish_args or {}).get("success"),
        agent_summary=(finish_args or {}).get("summary"), model_turns=step, tool_calls=n_calls,
        invalid_or_failed_calls=n_invalid, final_pan_deg=tools.pan,
        last_observation={k: last.get(k) for k in ("found", "x", "y", "area")},
        centered_by_last_observation=bool(last.get("found") and abs(last["x"]) <= config.CENTER_TOL))
    print(f"\n== {ended}: {out['agent_summary']}\n== last observation: {out['last_observation']}  "
          f"({out['seconds']} s, {n_calls} tool calls)")
    return out
