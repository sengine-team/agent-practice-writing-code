<!-- agent-practice-docs: ignore -->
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

## Who may remove a build's scratch directory?

A Bash recipe in Agent Practice Sprawl and a shell recipe in Agent Practice Builds can use the
same scratch root. Each wrapper gives its child a private `TMPDIR`. An exit trap suits a
temporary file owned by one shell. Here a separate clean command must reclaim finished runs
while another build is still using its directory.

On Linux, the wrapper can hold an exclusive directory lock for the command's lifetime and
write the run marker under that lock. The cleaner checks that the run belongs to its project,
tries the same lock without waiting, and checks the directory identity and marker again after
acquiring it. A busy run stays on disk until a later cleanup. This choice costs an extra cleanup
pass and depends on both processes using compatible locks on the scratch filesystem. If project
names can share a prefix, record the exact project name in the marker and compare it before removal.

The two cleaners differ on project identity. Builds records the exact project name in its
marker. Sprawl recognizes a filename prefix and a marker file. The two names in this exercise
are distinct even under prefix matching. If another project starts with `agent-practice-sprawl.`,
Sprawl's check cannot distinguish its marked directories by name alone.

Run this block in Bash from a writable checkout with `agent-practice-builds` and
`agent-practice-sprawl` as siblings. It uses their executable scripts directly. On Linux it
needs util-linux `flock`, GNU coreutils (including `timeout` and external `test`), `cmp`,
`sh`, and `/dev/fd`. Use a filesystem that supports directory locks. The block creates a
private scratch root under the current directory and overrides any existing scratch setting
inside the subshell.

```bash
(
    set -euo pipefail
    builds=../agent-practice-builds/scripts
    sprawl=../agent-practice-sprawl/scripts
    for project in "$builds" "$sprawl"; do
        for script in with-build-scratch clean-build-scratch; do
            if [[ ! -x $project/$script ]]; then
                printf 'Missing executable: %s/%s\n' "$project" "$script" >&2
                exit 1
            fi
        done
    done

    BUILD_SCRATCH_ROOT=$(mktemp -d "$PWD/.scratch case.XXXXXXXX")
    export BUILD_SCRATCH_ROOT
    trap 'rm -rf -- "$BUILD_SCRATCH_ROOT"' EXIT

    # Capture the intentional child failure before another command changes its status.
    finished_run() {
        local run status
        if run=$("$1/with-build-scratch" sh <<'CHILD'
printf '%s\n' "$TMPDIR"
exit 23
CHILD
        ); then
            return 1
        else
            status=$?
        fi
        [[ $status == 23 && $run == "$BUILD_SCRATCH_ROOT/"* && -d $run ]] || return 1
        printf '%s\n' "$run"
    }

    foreign=$(finished_run "$builds")
    finished=$(finished_run "$sprawl")
    [[ $foreign != "$finished" ]]
    active=$("$sprawl/with-build-scratch" sh -es -- "$sprawl" "$finished" "$foreign" <<'CHILD'
        timeout 5 "$1/clean-build-scratch" agent-practice-sprawl
        test -d "$TMPDIR"
        test ! -e "$2"
        test -d "$3"
        printf "%s\n" "$TMPDIR"
CHILD
    )
    [[ -d $active && $active != "$foreign" ]]

    "$sprawl/clean-build-scratch" agent-practice-sprawl
    [[ ! -e $active && -d $foreign ]]
    "$builds/clean-build-scratch" agent-practice-builds
    [[ ! -e $foreign ]]
    printf '%s\n' 'Active and foreign runs survived. Each cleaner reclaimed its finished runs.'
)
```

The final message appears only after all checks pass. Running the cleaner inside the live child
makes the overlap deterministic. The five-second timeout exposes a cleaner that waits on the
child's own lock.
