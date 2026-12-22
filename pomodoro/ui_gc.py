"""Python's cycle collector, run on the UI thread only.

Left to itself, the collector runs on whichever thread happens to be allocating when it's due: a chat
reply streaming in, the telemetry sampler, the sound maker. Qt objects that only a reference cycle kept
alive (a window whose signal handlers close over it, say) are then deleted on that thread. Qt objects
must be deleted on the thread they belong to: one deleted elsewhere leaves its timers registered with
the UI thread, and the next tick is delivered to freed memory, which crashes Pomo at random.

So the automatic collector is switched off, and the UI thread collects on a timer instead, choosing the
generation the way Python itself would."""
from __future__ import annotations

import gc

from PySide6.QtCore import QObject, QTimer

INTERVAL_MS = 1000


def collect_due() -> int | None:
    """Collect if Python would have by now: once enough new objects have piled up, the oldest generation
    that's due. Returns the generation collected, or None."""
    counts, thresholds = gc.get_count(), gc.get_threshold()
    if not thresholds[0] or counts[0] <= thresholds[0]:
        return None
    for generation in (2, 1):
        if counts[generation] > thresholds[generation]:
            gc.collect(generation)
            return generation
    gc.collect(0)
    return 0


class Collector(QObject):
    """Owns the timer; keep it (and so the collecting) for as long as the app runs."""

    def __init__(self, parent: QObject | None = None, interval_ms: int = INTERVAL_MS):
        super().__init__(parent)
        gc.disable()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(interval_ms)

    def _tick(self) -> None:
        if gc.isenabled():  # something switched it back on: off again, or the threads could collect
            gc.disable()
        collect_due()


def install(app: QObject) -> Collector:
    """From now on, cycles are collected on the UI thread only. Call it on the UI thread, once."""
    return Collector(app)
