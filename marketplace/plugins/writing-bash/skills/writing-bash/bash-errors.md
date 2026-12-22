<!-- agent-practice-docs: ignore -->
<!-- agent-practice-docs: ignore -->
# Error propagation under strict options

`set -euo pipefail` catches useful mistakes, but critical steps still need explicit
status handling. Do not disable strict defaults to make a difficult command pass.

A function called as an `if` condition, in an `&&`/`||` list, or under `!` can run
with errexit ignored throughout its body. A failed `cd` can then be followed by a
write in the wrong directory. Check the `cd` or copy directly and return its status.
The conditional caller must also propagate failure rather than print success.

This complete example preserves a copy failure even when its function is conditional:

```bash
#!/usr/bin/env bash
set -euo pipefail
if [[ $# -ne 2 ]]; then
	printf 'usage: snapshot INPUT OUTPUT\n' >&2
	exit 64
fi
copy_snapshot() {
	local input=$1 output=$2
	cp -- "$input" "$output" || return "$?"
}
if copy_snapshot "$@"; then
	printf 'copied\n'
else
	exit "$?"
fi
```

Command substitution normally clears errexit in its subshell. In
`value=$(false; printf partial)`, the last command can succeed and hide the failure.
`inherit_errexit` changes that behavior, but does not remove conditional contexts.
Check producer operations explicitly and check the substitution's assignment status.
Command substitution also removes trailing newlines; use files or NUL records for
content where those bytes matter.

`local value=$(producer)` returns the status of `local`, masking producer failure.
Declare the variable first, then assign in a checked command. The same issue applies
to `export`, `readonly`, and `declare` assignments. Avoid `if ! command; then rc=$?`:
that captures the inverted status. Use an ordinary `if` with `else` and capture `$?`
before any logging command.

`((i++))` returns failure when the expression's old value is zero. Use
`i=$((i + 1))` when the arithmetic is an update, not a predicate. Expected nonzero
results belong in explicit branches: grep 1 means no match; grep 2 means an error.
Do not replace that distinction with `|| true`.

[The Bash set builtin](https://www.gnu.org/software/bash/manual/html_node/The-Set-Builtin.html)
defines errexit exceptions. The
[Shellharden safety guide](https://github.com/anordal/shellharden/blob/master/how_to_do_things_safely_in_bash.md)
explains related quoting and conditional-function hazards.
