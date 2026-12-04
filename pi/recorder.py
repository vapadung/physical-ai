"""Per-run video. Two products, both best-effort: a recorder failure never stops or breaks a run.

  run.mp4        live camera view for the whole run (what the agent sees, including the pan moving)
  annotated.mp4  slideshow of the saved step*.jpg frames (detection box + centre cross), 1 frame/second

Needs ffmpeg:  sudo apt install -y ffmpeg
The Pi 5 has no hardware H.264 encoder, so picamera2 encodes in software (fine at 640x480).
"""
import shutil
import subprocess
from pathlib import Path


class Recorder:
    def __init__(self, camera, path: Path):
        self.cam, self.path, self.enc, self.ok = camera.cam, Path(path), None, False

    def start(self):
        try:
            from picamera2.encoders import LibavH264Encoder
            from picamera2.outputs import FfmpegOutput
            if not shutil.which("ffmpeg"):
                raise RuntimeError("ffmpeg not installed (sudo apt install -y ffmpeg)")
            self.enc = LibavH264Encoder(bitrate=3_000_000)
            # the camera is already running with an RGB888 main stream, which capture_array() also reads
            self.cam.start_encoder(self.enc, FfmpegOutput(str(self.path)))
            self.ok = True
            print(f"  recording video -> {self.path}")
        except Exception as e:
            print(f"! video recording disabled: {type(e).__name__}: {e}")
        return self

    def stop(self):
        if self.enc is not None:
            try:
                self.cam.stop_encoder(self.enc)      # finalises the mp4
            except Exception as e:
                print(f"! could not finalise run.mp4: {e}")


def annotated_video(run_dir: Path, fps=1):
    """Stitch step*.jpg (already annotated by vision.py) into annotated.mp4. Returns the path or None."""
    run_dir = Path(run_dir)
    frames = sorted(run_dir.glob("step*.jpg"))
    if not frames or not shutil.which("ffmpeg"):
        return None
    out = run_dir / "annotated.mp4"
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(fps), "-pattern_type", "glob",
             "-i", str(run_dir / "step*.jpg"), "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2,format=yuv420p",
             "-c:v", "libx264", "-preset", "veryfast", str(out)],
            check=True, timeout=60)
        return out
    except Exception as e:
        print(f"! could not build annotated.mp4: {e}")
        return None
