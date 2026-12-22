"""Runs the tests one module at a time, each in a Python of its own.

With everything in one process, hundreds of windows from earlier tests are still around when a later one
runs Qt's event loop, and now and then that ends in a crash that has nothing to do with the test it lands in
(and a crash takes the whole run down without saying where). One process per module keeps each module's
windows to itself, and if one does crash, it says which.

Usage: python tools/run_tests.py [module ...]   (e.g. test_mindmap; all of tests/ by default)
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def modules(names: list[str]) -> list[str]:
    if names:
        return [n.removeprefix("tests.").removesuffix(".py") for n in names]
    return sorted(p.stem for p in (ROOT / "tests").glob("test_*.py"))


def main(argv: list[str]) -> int:
    env = dict(os.environ, PYTHONFAULTHANDLER="1")  # a crash prints where it happened
    failed: list[str] = []
    started = time.monotonic()
    for name in modules(argv):
        print(f"== {name}", flush=True)
        code = subprocess.run([sys.executable, "-m", "unittest", f"tests.{name}"], cwd=ROOT, env=env).returncode
        if code != 0:
            failed.append(f"{name} (failed)" if code == 1 else f"{name} (crashed, exit code {code})")
    took = time.monotonic() - started
    if failed:
        print(f"\n{len(failed)} module(s) didn't pass, in {took:.0f} s: " + ", ".join(failed), flush=True)
        return 1
    print(f"\nEvery module passed, in {took:.0f} s.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
