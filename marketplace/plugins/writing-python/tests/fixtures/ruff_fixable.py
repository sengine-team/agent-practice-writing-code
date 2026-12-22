"""Ruff fixture with a single FIXABLE lint violation (F401 unused import).

Authored for ruff semantics (unlike good.py/bad.py which target basedpyright strict): F401 is
fixable and is selected by both bare ruff and the strict-config `select`, so this stays a genuine
read-only-invariant probe (a `--fix` regression WOULD change the bytes) without depending on the
TC/basedpyright rule set.
"""

import os
