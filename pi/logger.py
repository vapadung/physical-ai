"""Agent Execution Log: data/runs/<timestamp>/log.jsonl + annotated frames + summary.json."""
import json
import time
from datetime import datetime
from pathlib import Path

import cv2

import config


class Logger:
    def __init__(self, instruction, root: Path = None):
        self.t0 = time.time()
        self.run_id = datetime.now().strftime("%Y-%m-%dT%H-%M-%S")
        self.dir = (root or config.RUNS_DIR) / self.run_id
        self.dir.mkdir(parents=True, exist_ok=True)
        self.instruction = instruction
        self._f = open(self.dir / "log.jsonl", "a", buffering=1)

    def save_frame(self, name, img):
        cv2.imwrite(str(self.dir / name), img)
        return name

    def write(self, **fields):
        rec = {"run": self.run_id, "t_s": round(time.time() - self.t0, 2),
               "instruction": self.instruction, **fields}
        self._f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    def summary(self, **fields):
        fields = {"run": self.run_id, "instruction": self.instruction,
                  "seconds": round(time.time() - self.t0, 1), **fields}
        (self.dir / "summary.json").write_text(json.dumps(fields, indent=2, ensure_ascii=False))
        return fields

    def close(self):
        self._f.close()
