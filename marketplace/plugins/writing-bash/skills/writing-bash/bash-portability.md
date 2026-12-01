<!-- agent-practice-docs: ignore -->
<!-- agent-practice-docs: ignore -->
# Verify the deployed interpreter and utilities

Bash 5.2+ is the default floor, not a promise that every machine runs it. Read
`[bash] minimum_version` before choosing version-sensitive features. Record the actual
version output. The resolver selects `bash` on PATH and compares its version with the
configured floor; it does not select an older binary automatically. For an actual
Bash 4.4 requirement, place that tested interpreter first on PATH and run syntax plus
behavioral tests there. A current-version `bash -n` run cannot accept a 4.4 target.
A missing required interpreter leaves acceptance incomplete. Syntax introduced above
the declared floor requires a floor change or an alternative implementation.

Bash language compatibility and utility compatibility are separate. GNU and BSD sed
have different `-i` argument conventions; GNU `stat -c` differs from BSD `stat -f`.
GNU `readlink -f`, `date -d`, `find -printf`, and `sort -z` cannot be assumed on every
Bash host. Prefer a verified common operation, a temporary-file rewrite, or a small
explicit platform adapter. Test adapters with recorded argv; a modeled BSD interface
on Linux does not establish acceptance on an actual BSD system. Check `mktemp`
template rules and rename semantics for the target too.

POSIX code belongs to writing-posix-shell. Bash arrays, `[[ ... ]]`, `source`,
process substitution and `${value^^}` are not POSIX. A `.sh` suffix does not prove
portability, and invoking Bash in POSIX mode does not replace tests under the named
independent `/bin/sh` implementations. Keep the file's declared dialect and the
resolver's static classification consistent; do not silently migrate the language.

The conservative sibling contract uses
[POSIX.1-2017 set](https://pubs.opengroup.org/onlinepubs/9699919799/utilities/V3_chap02.html#tag_18_25).
[POSIX.1-2024 set](https://pubs.opengroup.org/onlinepubs/9799919799/utilities/set.html)
adds options whose deployed support still needs verification.
