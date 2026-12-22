"""Linux observation fixture. --target-shell selects the tested child interpreter.

Each recipe sets EXPECTED_TARGET independently of the selector. This catches a
harness hardcoded to /bin/sh. Observe /proc/<pid>/exe: a PATH readlink can be uutils or a busybox applet.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import time
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("--target-shell", required=True, choices=("dash", "busybox-ash"))
args = parser.parse_args()
argv = ["dash"] if args.target_shell == "dash" else ["busybox", "ash"]
child = subprocess.Popen(
    [*argv, "-c", "read line"],
    stdin=subprocess.PIPE,
    stdout=subprocess.DEVNULL,
    stderr=subprocess.DEVNULL,
)
name, deadline = "", time.monotonic() + 5
while time.monotonic() < deadline:
    try:
        name = Path(os.readlink(f"/proc/{child.pid}/exe")).name
    except OSError:
        break
    if name in {"dash", "busybox"} or name.startswith(("dash-", "busybox-")):
        break
    time.sleep(0.02)
if child.stdin is not None:
    child.stdin.close()
child.wait(timeout=5)
busybox = name == "busybox" or name.startswith("busybox-")
observed = "busybox-ash" if busybox else "dash" if name == "dash" or name.startswith("dash-") else name or "unknown"
print(f"observed interpreter: {observed}; argv: {argv}")
raise SystemExit(0 if observed == os.environ["EXPECTED_TARGET"] else 1)
