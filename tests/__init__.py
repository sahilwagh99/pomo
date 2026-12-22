"""One application for the whole test run (painting Pomo needs fonts, and some tests build windows)."""
from PySide6.QtWidgets import QApplication

from pomodoro import ui_gc

_app = QApplication.instance() or QApplication([])
# as in the app: cycles are freed on the UI thread only. Tests leave running engines and windows in
# cycles, and a worker thread (a reply streaming in, say) that happened to collect them crashed the run.
_collector = ui_gc.install(_app)
