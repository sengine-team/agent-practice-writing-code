# Preserve arguments without arrays

Use positional parameters as the argument list: `set -- one 'two words'`, then
`tool "$@"`. Append with `set -- "$@" "$next"`. A function gets its own positional
parameters; changing them at top level replaces the script's original arguments.
`"$@"` preserves zero arguments and empty arguments. `$*`, unquoted expansions,
and a string containing a command do not preserve boundaries. Use functions and
argument lists instead of `eval`.

Use `case "$value" in pattern) ... ;; esac` for pattern choices. Use `[ ... ]`
with quoted operands, `=` for strings, and `-eq` for numbers. Combine separate
tests with `&&` or `||`; avoid ambiguous `test -a` / `test -o` expressions.
`[[ ... ]]` and regex operators belong to Bash. `printf '%s\n' "$value"`
keeps data out of the format string and avoids `echo` option/escape differences.

Use `IFS= read -r line` for line-oriented input. A loop can preserve an unterminated
last line with `while IFS= read -r line || [ -n "$line" ]; do ...; done < "$file"`.
This is a text-line protocol, not a pathname encoding: a filename can contain a
newline. Do not pipe into a loop whose updated variables the parent needs; pipeline
components can run in subshells. Use a checked file and input redirection instead.

Guard unmatched globs with `[ -e "$path" ] || [ -L "$path" ] || continue` inside
`for path in ./*.txt`. Keep the symlink check if dangling symlinks are valid inputs.
Quotes preserve spaces, tabs, newlines and literal `*` in expansions. They do not
stop a utility from interpreting a leading hyphen as an option. Prefix relative
file operands with `./`, or use an input redirection where appropriate. Blanket
`--` advice is insufficient: some POSIX utilities do not support that separator,
and the special operand `-` may still mean stdin after it.

Use `. ./lib/common.sh` or `. "$absolute_library"` for sourcing. A bare library
name searches PATH. Dot sourcing executes in the caller; preserve caller options
and avoid source-time operational work. There is no portable `local`. Choose
namespaced variables, function positional parameters or a subshell when isolation
is needed; subshell assignments do not update the parent.

Portable parameter expansion includes `${name:-default}`, `${name-default}`,
`${name:?message}`, `${name#pattern}` and `${name%pattern}` with their doubled
pattern variants. Bash substring indexing, replacement and case conversion are
outside the 2017 contract. Quote data after expansion.

For redirection, write `command > "$output" 2>&1` when both streams go to the
file; reversing the order changes the destination of stderr. A redirection can
truncate the file before the command fails. Stage output when that matters.

Sources: [POSIX expansions and redirections](https://pubs.opengroup.org/onlinepubs/9699919799/utilities/V3_chap02.html),
[ShellCheck](https://github.com/koalaman/shellcheck).
