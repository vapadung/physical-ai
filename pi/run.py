"""Type an instruction, run the agent.

    python pi/run.py "Rotate until the red object is at the center of the view, then stop."
    python pi/run.py --home "Find the green object and center it."
    python pi/run.py                      # prompts for the instruction
Ctrl-C stops the run and sends STOP to the Pico.
"""
import argparse
import sys

import config
from agent import run_agent
from camera import Camera
from logger import Logger
from pico_link import PicoLink
from recorder import Recorder, annotated_video
from tools import Tools


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("instruction", nargs="?")
    ap.add_argument("--home", action="store_true", help="move the camera to the home position before starting")
    ap.add_argument("--max-steps", type=int, default=config.MAX_STEPS)
    ap.add_argument("--no-video", action="store_true", help="do not record run.mp4 / annotated.mp4")
    a = ap.parse_args()
    instruction = a.instruction or input("Instruction: ").strip()
    if not instruction:
        sys.exit("no instruction")

    pico = PicoLink(port=config.PICO_PORT)
    pico.cmd("RESUME")                     # clear a STOP latch left by an earlier Ctrl-C
    cam = Camera()
    log = Logger(instruction)
    rec = None if a.no_video else Recorder(cam, log.dir / "run.mp4").start()
    try:
        tools = Tools(pico, cam, log)
        if a.home:
            tools.t_return_home()
        run_agent(instruction, tools, log, a.max_steps)
    except KeyboardInterrupt:
        print("\n^C: STOP")
        pico.stop()
        log.summary(ended_by="interrupt")
    finally:
        if rec:
            rec.stop()
            annotated_video(log.dir)
        log.close()
        cam.close()
        pico.close()


if __name__ == "__main__":
    main()
