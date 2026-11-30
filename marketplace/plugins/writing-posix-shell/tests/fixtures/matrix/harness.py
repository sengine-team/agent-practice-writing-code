"""Linux observation fixture. --target-shell selects the tested child interpreter.

Each recipe sets EXPECTED_TARGET independently of the selector. This catches a
harness accidentally hardcoded to /bin/sh and adapters selecting the wrong shell.
"""

from __future__ import annotations

import argparse
import os
import subprocess
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("--target-shell", required=True, choices=("dash", "busybox-ash"))
args = parser.parse_args()
argv = ["dash"] if args.target_shell == "dash" else ["busybox", "ash"]
result = subprocess.run(
    [*argv, "-c", 'readlink "/proc/$$/exe"'], text=True, capture_output=True, check=True
)
observed = "busybox-ash" if Path(result.stdout.strip()).name == "busybox" else "dash"
print(f"observed interpreter: {observed}; argv: {argv}")
raise SystemExit(0 if observed == os.environ["EXPECTED_TARGET"] else 1)
