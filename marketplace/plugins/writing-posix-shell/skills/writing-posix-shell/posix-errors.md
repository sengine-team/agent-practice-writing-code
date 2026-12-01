# Check the command whose success matters

`set -eu` catches some mistakes; it does not prove error propagation. A function
called in a conditional can continue after a failed command. Check critical steps
inside the function with `command || return "$?"`, including a failed `cd`.
Do not expect the caller's `if function_name` to restore errexit inside it.

Capture a substitution separately: `if value=$(produce); then ...; else status=$?;
...; fi`. The producer itself must check each critical command. Shells differ in
how errexit propagates into substitutions. A surrounding successful `printf`,
`export`, or `readonly` can hide a substitution's failure. There is no portable
`local`; separate assignment from declaration even in dialect-specific code.

A 2017 pipeline reports the last stage's status. `if producer | consumer` cannot
detect an earlier failure when the consumer succeeds. For critical finite data,
materialize each stage and check it before the next. This complete example stages
beside the destination, checks both stages, and sets publication permissions:

```sh
#!/bin/sh
set -eu
if [ "$#" -ne 2 ] || [ -z "${1-}" ] || [ -z "${2-}" ]; then
	printf '%s\n' 'usage: checked-pipeline INPUT OUTPUT' >&2
	exit 64
fi
input=$1
output=$2
case $input in /* | ./* | ../*) ;; *) input=./$input ;; esac
case $output in /* | ./* | ../*) ;; *) output=./$output ;; esac
work=${output%/*}/.checked-pipeline.$$
umask 077
# mkdir fails if the name already exists. Do not clean a directory we did not create.
if mkdir "$work"; then :; else exit "$?"; fi
cleanup() {
	status=$?
	trap - 0 HUP INT TERM
	if rm -rf "$work"; then
		:
	else
		cleanup_status=$?
		printf '%s\n' 'cleanup failed' >&2
		[ "$status" -ne 0 ] || status=$cleanup_status
	fi
	exit "$status"
}
trap cleanup 0
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
if cat "$input" >"$work/produced"; then :; else exit "$?"; fi
if sed 's/old/new/' "$work/produced" >"$work/filtered"; then :; else exit "$?"; fi
if chmod 644 "$work/filtered"; then :; else exit "$?"; fi
if mv "$work/filtered" "$output"; then :; else exit "$?"; fi
```

This recipe assumes the output parent is trusted against concurrent modification.
Its predictable directory name fails closed on collisions. The mode is an explicit
publication choice; use the project's required mode. Replacement creates a new inode
and does not preserve the old file's ownership or ACLs. Rename atomicity requires the
same filesystem and the deployment's filesystem guarantees.

Handle an expected nonzero result by meaning: `grep` status 1 means no match;
status greater than 1 is an error. Capture `$?` in the `else` branch before running
anything else. `if ! command` loses the original status in its body.

Before reading `$1`, validate `$#` or use `${1-}`. Distinguish missing, empty and valid
input; `set -u` cannot decide the application's policy. Do not conceal errors with
blanket `|| true` or turn incomplete stages into published output.

Source: [POSIX.1-2017 shell language and set](https://pubs.opengroup.org/onlinepubs/9699919799/utilities/V3_chap02.html).

## Decide when a replacement file becomes visible

Suppose another process reads the last successful report while the script above builds its replacement. The destination already contains `previous`. If input is missing, opening the destination for direct output would truncate the only good report before the producer could report failure. Stage the finite input and filtered result beside the destination, then publish after both commands succeed. Budget temporary space for both files while the previous report still exists.

Exercise both paths in a scratch directory. Run the example with a missing input and an existing report containing `previous`. Check the nonzero exit status and read the report back. It should still contain `previous`. Repeat with input containing `old`. This time the command should succeed and the report should contain `new`. If consumers need a live stream, establish how they will recognize and discard an incomplete result before choosing streaming output.
