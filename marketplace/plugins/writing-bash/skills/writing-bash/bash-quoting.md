<!-- agent-practice-docs: ignore -->
<!-- agent-practice-docs: ignore -->
# Preserve arguments and path bytes

An argument list is an array, not a space-separated string. Build it with
`args=(tool --flag "$value")`, append with `args+=("$path")`, and invoke
`"${args[@]}"`. Forward caller arguments with `"$@"`. Unquoted expansions split and
glob; `"$*"` combines distinct arguments into one. An empty array represents zero
arguments; test that behavior on the project's actual minimum Bash.

Keep command construction as data. Do not use `eval`, a shell command string, or
`bash -c "$user_value"` to invoke an assembled argv. If the task actually requires
a trusted shell recipe, preserve that trust boundary and never interpolate paths
into its source. The resolver uses this distinction: only explicit `--full` runs
trusted configured recipes.

Use `IFS= read -r` for lines. Paths can contain newlines, so path enumeration needs
NUL delimiters, such as `find ... -print0` or `git ls-files -z`, consumed with
`while IFS= read -r -d '' path; do ...; done`. Do not pass the stream through command
substitution: Bash variables cannot hold NUL bytes. Check producer status separately;
process substitution does not make the producer's failure the reader's status.

A nonmatching glob remains literal by default. Choose deliberately: `nullglob` for
zero matches, `failglob` for an error, or a validated literal. Option changes belong
in executable scope or a subshell, not at sourced-library load time. Quote paths
even when they came from a glob. Keep leading-hyphen paths safe with `--` where the
utility supports it, or an unambiguous `./`/absolute path under the target's contract.
Prefer `printf '%s\n' "$value"` over treating a value as a format string or using echo.

[Google's Shell Style Guide](https://google.github.io/styleguide/shellguide.html)
provides broader conventions. [ShellCheck](https://github.com/koalaman/shellcheck)
finds many unquoted expansions, but its success does not prove byte preservation.
