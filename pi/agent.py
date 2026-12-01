"""SENSE -> THINK -> ACT -> CHECK tool-calling loop. The model decides everything; this file only
executes tool calls, enforces safety (MAX_STEPS, no `finish` without a fresh observation) and logs."""
import json
import time

from openai import BadRequestError, OpenAI

import config
from tools import ACT, END, KIND, SCHEMAS, SENSE

SYSTEM = f"""You control a camera mounted on a pan-tilt bracket, through tools. The Raspberry Pi Pico moves the servos.
Geometry: pan {config.PAN_LIMITS[0]}-{config.PAN_LIMITS[1]} deg and tilt {config.TILT_LIMITS[0]}-{config.TILT_LIMITS[1]} deg, \
home = pan {config.HOME[0]} / tilt {config.HOME[1]}. rotate_pan_by with a positive delta turns the camera view to the RIGHT; \
rotate_tilt_by positive turns it UP. The lens covers about {config.FOV_H_DEG:.0f} deg horizontally and {config.FOV_V_DEG:.0f} deg \
vertically, so x=+-1.0 is about {config.FOV_H_DEG/2:.0f} deg from the centre of the view (y=+-1.0 about {config.FOV_V_DEG/2:.0f} deg).
Think about what a camera rotation does to where the object appears in the image.
Colours available: {', '.join(config.COLORS)}. "Centered" means |x| <= {config.CENTER_TOL} (and |y| <= {config.CENTER_TOL} when tilt is relevant).

Rules:
- Follow the user's instruction using what you OBSERVE, not assumptions. The scene may change while you work.
- Observe first (find_object / read_sensors) before choosing an action.
- After EVERY physical action, observe again to verify the result before deciding whether to continue.
- Use proportionally smaller steps as the object gets closer to the centre. If the object is not visible, decide how to search.
- Include a one-sentence rationale with each action. Never claim a result you have not observed.
- Only call finish after a NEW observation verified the outcome, or after you decided the goal cannot be achieved \
(then success=false). You have at most {config.MAX_STEPS} turns."""


def _chat(client, messages, extra):
    try:
        return client.chat.completions.create(model=config.MODEL, messages=messages, tools=SCHEMAS, **extra), extra
    except BadRequestError as e:
        if extra:                                   # endpoint rejected reasoning_effort: retry without it
            print(f"! {str(e)[:100]} -> retrying without reasoning_effort")
            return client.chat.completions.create(model=config.MODEL, messages=messages, tools=SCHEMAS), {}
        raise


def run_agent(instruction, tools, logger, max_steps=None):
    max_steps = max_steps or config.MAX_STEPS
    client = OpenAI()
    extra = {"reasoning_effort": config.REASONING_EFFORT} if config.REASONING_EFFORT else {}
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": instruction}]
    acted_since_obs, n_calls, n_invalid, ended = False, 0, 0, "max_steps"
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
                if acted_since_obs:
                    result = {"ok": False, "error": "Rejected: you acted but have not observed since. "
                                                    "Call find_object or read_sensors to verify first."}
                    n_invalid += 1
                else:
                    result = {"ok": True}
                    finish_args = args
                    ended = "finish"
            else:
                result = tools.execute(name, args)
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
            if ended == "finish":
                break
        if ended == "finish":
            break

    last = tools.last_find or {}
    out = logger.summary(
        ended_by=ended, success_claimed=(finish_args or {}).get("success"),
        agent_summary=(finish_args or {}).get("summary"), model_turns=step, tool_calls=n_calls,
        invalid_or_failed_calls=n_invalid, final_pan_deg=tools.pan, final_tilt_deg=tools.tilt,
        last_observation={k: last.get(k) for k in ("found", "x", "y", "area")},
        centered_by_last_observation=bool(last.get("found") and abs(last["x"]) <= config.CENTER_TOL))
    print(f"\n== {ended}: {out['agent_summary']}\n== last observation: {out['last_observation']}  "
          f"({out['seconds']} s, {n_calls} tool calls)")
    return out
