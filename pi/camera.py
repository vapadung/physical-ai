"""picamera2 wrapper. capture() returns a fresh BGR frame (OpenCV order).

    python pi/camera.py        # saves cam_test.jpg
Needs the venv created with --system-site-packages (picamera2 comes from apt).
"""
import time

import config


class Camera:
    def __init__(self):
        from picamera2 import Picamera2
        self.cam = Picamera2()
        cfg = self.cam.create_video_configuration(main={"size": config.FRAME_SIZE, "format": "RGB888"})
        self.cam.configure(cfg)
        self.cam.start()
        time.sleep(1.5)                       # let auto-exposure / white balance settle
        if config.LOCK_EXPOSURE:
            self._lock()

    def _lock(self):
        try:
            md = self.cam.capture_metadata()
            self.cam.set_controls({"AeEnable": False, "AwbEnable": False,
                                   "ExposureTime": md["ExposureTime"],
                                   "AnalogueGain": md["AnalogueGain"],
                                   "ColourGains": md["ColourGains"]})
            time.sleep(0.3)
        except Exception as e:                # not fatal: auto exposure still works
            print("! could not lock exposure:", e)

    def capture(self):
        """Fresh frame as a BGR numpy array. (Picamera2 'RGB888' is already B,G,R byte order.)"""
        self.cam.capture_array("main")        # discard one possibly-stale frame
        return self.cam.capture_array("main")

    def close(self):
        try:
            self.cam.stop()
            self.cam.close()
        except Exception:
            pass


if __name__ == "__main__":
    import cv2
    c = Camera()
    try:
        cv2.imwrite("cam_test.jpg", c.capture())
        print("saved cam_test.jpg")
    finally:
        c.close()
