"""Cycles are collected on the UI thread only (pomodoro.ui_gc), so no worker thread frees a Qt object."""
import gc
import threading
import unittest
import weakref
from unittest import mock

import tests
from pomodoro import ui_gc


class CollectDueTests(unittest.TestCase):
    def due(self, counts, thresholds=(2000, 10, 10)):
        with mock.patch.object(ui_gc.gc, "get_count", return_value=counts), \
                mock.patch.object(ui_gc.gc, "get_threshold", return_value=thresholds), \
                mock.patch.object(ui_gc.gc, "collect") as collect:
            generation = ui_gc.collect_due()
        return generation, [c.args for c in collect.call_args_list]

    def test_nothing_until_enough_new_objects(self):
        self.assertEqual(self.due((2000, 9, 9)), (None, []))

    def test_the_youngest_generation_first(self):
        self.assertEqual(self.due((2001, 3, 0)), (0, [(0,)]))

    def test_the_oldest_generation_that_is_due(self):
        self.assertEqual(self.due((2001, 11, 0)), (1, [(1,)]))
        self.assertEqual(self.due((2001, 11, 11)), (2, [(2,)]))

    def test_a_zero_threshold_means_never(self):
        self.assertEqual(self.due((99999, 99, 99), (0, 10, 10)), (None, []))


class OnTheUiThreadTests(unittest.TestCase):
    def test_the_automatic_collector_stays_off(self):
        self.assertIsNotNone(tests._collector)
        self.assertFalse(gc.isenabled())
        gc.enable()  # something switches it back on...
        try:
            tests._collector._tick()
            self.assertFalse(gc.isenabled())  # ...and the next tick switches it off again
        finally:
            gc.disable()

    def test_a_worker_never_frees_a_running_timer(self):
        """The crash this guards against: engines left running in cycles, and a worker thread allocating
        enough that Python would collect on it, freeing them there. Qt can't stop a timer from another
        thread, so the UI thread's next tick went to freed memory."""
        from PySide6.QtCore import QObject, QTimer
        from PySide6.QtTest import QTest

        class Engine(QObject):
            def __init__(self):
                super().__init__()
                self.ticker = QTimer(self)
                self.ticker.timeout.connect(lambda: None)
                self.ticker.start(5)
                self.me = self  # only this cycle holds it once the test lets go

        engines = [weakref.ref(Engine()) for _ in range(20)]
        collected_on = []

        def note(phase, info):
            if phase == "start":
                collected_on.append(threading.current_thread() is threading.main_thread())

        gc.callbacks.append(note)
        self.addCleanup(gc.callbacks.remove, note)
        kept = []

        def allocate():
            kept.extend([i] for i in range(3 * gc.get_threshold()[0]))  # well past due

        worker = threading.Thread(target=allocate, name="test-allocator")
        worker.start()
        worker.join()
        self.assertEqual(collected_on, [])  # the worker didn't collect...
        for _ in range(30):
            QTest.qWait(100)
            if collected_on and all(e() is None for e in engines):
                break
        self.assertTrue(collected_on)
        self.assertTrue(all(collected_on))  # ...the UI thread did, on its tick
        self.assertTrue(all(e() is None for e in engines))  # and the engines were freed there


if __name__ == "__main__":
    unittest.main()
