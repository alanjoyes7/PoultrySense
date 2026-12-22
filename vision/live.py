"""One camera per local server. Hold the latest annotated frame only in RAM."""

import logging
import threading
import time
import uuid

from fastapi import Depends, HTTPException, Response


class Camera:
    def __init__(self, record, weights=None):
        from .selection import selected_weights

        weights = weights or selected_weights()
        self.model_name = weights.name if weights else "yolo11n.pt + poultry.pt"
        self.model_args = ["--weights", str(weights.resolve())] if weights else []
        self.lock = threading.Lock()
        self.record = record
        self.thread = None
        self.stop = threading.Event()
        self.recheck = threading.Event()
        self.latest = None
        self.error = None
        self.viewer = 0
        self.region = None

    def start(self):
        with self.lock:
            if self.thread and self.thread.is_alive():
                if self.stop.is_set():
                    raise HTTPException(409, "Camera is closing. Try again shortly.")
                self.viewer = time.monotonic()
                return
            self.latest = self.error = None
            self.stop.clear()
            self.viewer = time.monotonic()
            self.thread = threading.Thread(target=self.capture, daemon=True)
            self.thread.start()

    def close(self):
        with self.lock:
            self.stop.set()
            self.latest = self.error = None

    def expired(self):
        return self.stop.is_set() or time.monotonic() - self.viewer > 12

    def capture(self):
        try:
            from . import monitor

            last_record = None
            last_count = candidate = since = None

            def frame_ready(frame, birds, eggs, stable):
                nonlocal last_record, last_count, candidate, since
                ok, jpg = monitor.cv2.imencode(
                    ".jpg", frame, [monitor.cv2.IMWRITE_JPEG_QUALITY, 83]
                )
                if not ok or self.expired():
                    return
                now = time.monotonic()
                with self.lock:
                    if self.stop.is_set():
                        return
                    self.latest = (now, jpg.tobytes(), birds, eggs)
                if self.recheck.is_set():
                    self.recheck.clear()
                    last_record = candidate = None
                if stable != candidate:
                    candidate, since = stable, now
                if (
                    stable is not None
                    and now - since >= 1.5
                    and (
                        last_record is None
                        or now - last_record >= 15
                        or last_count != stable
                    )
                ):
                    with self.lock:
                        if self.stop.is_set():
                            return
                        self.record("birds_visible", birds)
                        self.record("eggs_visible", stable)
                    last_record = now
                    last_count = stable

            monitor.run(
                monitor.arguments(["--headless", *self.model_args]),
                frame_ready,
                self.expired,
                lambda: self.region,
            )
        except Exception:
            logging.getLogger(__name__).exception("Local preview failed")
            self.error = "Check camera access, close other preview windows and verify both model files."
        finally:
            with self.lock:
                self.latest = None
                self.stop.set()

    def snapshot(self):
        with self.lock:
            if self.error:
                raise HTTPException(503, self.error)
            if not self.thread or not self.thread.is_alive() or self.stop.is_set():
                raise HTTPException(409, "Camera stopped. Start the camera again.")
            self.viewer = time.monotonic()
            if not self.latest or self.viewer - self.latest[0] > 4:
                return Response(status_code=204)
            _, jpg, birds, eggs = self.latest
            return Response(
                jpg,
                media_type="image/jpeg",
                headers={"X-Birds": str(birds), "X-Eggs": str(eggs)},
            )


def install(app, admin, event, add_event, weights=None):
    def record(kind, count):
        add_event(event(id=uuid.uuid4().hex, kind=kind, value=count))

    camera = Camera(record, weights)
    app.state.camera = camera
    auth = [Depends(admin)]

    @app.post("/api/camera/start", dependencies=auth)
    def start():
        camera.start()
        return {"ok": True}

    @app.post("/api/camera/stop", dependencies=auth)
    def stop():
        camera.close()
        return {"ok": True}

    @app.post("/api/camera/region", dependencies=auth)
    def region(bounds: list[float]):
        if bounds and (
            len(bounds) != 4
            or not all(0 <= v <= 1 for v in bounds)
            or min(bounds[2] - bounds[0], bounds[3] - bounds[1]) < 0.04
        ):
            raise HTTPException(422, "Draw a larger counting area")
        camera.region = tuple(bounds) if bounds else None
        camera.recheck.set()
        return {"ok": True}

    @app.get("/api/camera/frame", dependencies=auth)
    def frame():
        return camera.snapshot()
