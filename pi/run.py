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
from tools import Tools


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("instruction", nargs="?")
    ap.add_argument("--home", action="store_true", help="move the camera to the home position before starting")
    ap.add_argument("--max-steps", type=int, default=config.MAX_STEPS)
    a = ap.parse_args()
    instruction = a.instruction or input("Instruction: ").strip()
    if not instruction:
        sys.exit("no instruction")

    pico = PicoLink(port=config.PICO_PORT)
    cam = Camera()
    log = Logger(instruction)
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
        log.close()
        cam.close()
        pico.close()


if __name__ == "__main__":
    main()
