"""Bounded autonomous call service lifecycle. No playback or public listener."""
from threading import Event, Thread
from time import monotonic
import math


class CallWorker:
    def __init__(self,manager,*,interval=.25,timeout=90,clock=monotonic):
        if (not math.isfinite(interval) or not math.isfinite(timeout)
                or not .01<=interval<=5 or not interval<timeout<=300):
            raise ValueError("Invalid worker timing")
        self.manager=manager
        self.interval=interval
        self.timeout=timeout
        self.clock=clock
        self.stop=Event()
        self.thread=None
        self.last_tick=None
        self.fault=None

    def start(self):
        if self.thread is not None:
            raise RuntimeError("Worker already started")
        with self.manager.room.lock:
            self.last_tick=self.clock()
            self.manager.review.set_enabled(True)
        self.thread=Thread(target=self.run,name="caller-screening",daemon=True)
        self.thread.start()

    def run(self):
        while not self.stop.is_set():
            try:
                self.manager.tick()
            except Exception:
                self.trip("worker_error")
                break
            with self.manager.room.lock:
                self.last_tick=self.clock()
            if self.stop.wait(self.interval):
                break

    def trip(self,reason):
        with self.manager.room.lock:
            self.fault=reason
            self.stop.set()
            self.manager.review.set_enabled(False)
            self.manager.discard()

    def check(self):
        with self.manager.room.lock:
            if (self.last_tick is not None and not self.stop.is_set()
                    and self.clock()-self.last_tick>=self.timeout):
                self.trip("worker_timeout")
            return {"running":self.thread is not None and not self.stop.is_set(),
                    "fault":self.fault}

    def close(self):
        self.trip(self.fault or "stopped")
        if self.thread is not None:
            self.thread.join(timeout=1)
