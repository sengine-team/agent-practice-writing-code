<!-- docgraph: ignore -->
<!-- agent-practice-docs: ignore -->
# Observe producers and preserve cleanup status

A successful reader does not prove its producer succeeded. Process substitution
and background jobs need their own status handling. For a critical producer, write
to a temporary file, check its status, then consume the file; or retain the PID and
`wait` explicitly. Never publish partial producer output as a successful artifact.

`pipefail` reports the rightmost failed pipeline element. When individual statuses
matter, snapshot `PIPESTATUS` immediately: the next command overwrites it. `yes |
head -n 1` commonly produces SIGPIPE in the writer and status 141 under pipefail.
Either let the consumer drain a finite input, or explicitly accept only the exact
expected writer/reader status combination. Do not silence every pipeline failure.

Install cleanup as soon as the temporary path exists. Capture the incoming status
before any cleanup or logging command. Disable the EXIT trap before exiting from
cleanup to avoid recursion. This fragment keeps a failure while attempting removal:

```bash-fragment
cleanup() {
    local rc=$?
    trap - EXIT
    if ! rm -f -- "$tmp"; then
        printf 'cleanup failed: %s\n' "$tmp" >&2
        if [[ $rc -eq 0 ]]; then rc=1; fi
    fi
    exit "$rc"
}
trap 'cleanup' EXIT
trap 'exit 143' TERM
trap 'exit 130' INT
```

A trap cannot handle SIGKILL or power loss. Signal handling while waiting on children
also differs from handling a signal between builtins; test the relevant process tree
with a bounded timeout. Do not kill a shared process group in tests.

`mktemp` creates files at 0600 and directories at 0700 regardless of umask. Rename
preserves those modes. For a file intended for other users or containers, choose its
required mode explicitly with `chmod` before the rename. For directories, set search
and read permissions too. Stage on the destination filesystem for atomic rename,
check generation and chmod/move failures, and keep cleanup active on every failure.
A successful rename does not by itself prove durability after power loss.
