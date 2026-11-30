# Preserve status through cleanup and publication

Capture `status=$?` as the first operation in an exit cleanup function. Use the
portable exit condition `trap cleanup 0`; reset traps before exiting from cleanup.
Check cleanup commands explicitly so errexit cannot replace the primary failure.
If cleanup fails, report it and retain an existing nonzero status. If the primary
work succeeded, choose and test whether cleanup failure changes success to failure.
The [checked pipeline example](posix-errors.md) implements that choice.

Register signal handlers separately from the exit handler. A handler can choose
`exit 130` for INT and `exit 143` for TERM, then let the exit handler clean up.
These are deliberate conventional status mappings, not portable promises about
numeric signal values. POSIX guarantees signal termination reports a status greater
than 128, with the exact encoding implementation-defined. Test INT and TERM in
isolated processes with bounded timeouts. Traps cannot handle KILL or guarantee
cleanup after a machine failure.

An early reader can cause a producer to receive SIGPIPE while the reader succeeds.
Without 2017 `pipefail`, the pipeline status hides the producer. Even with pipefail,
a deliberate early close can look like a failed job. Decide whether the operation
needs the whole producer output. For finite critical output, check a producer writing
to a temporary file before reading the prefix. For streaming workflows, manage and
`wait` for the producer explicitly and interpret its status by the protocol.
Do not assume any status 141 is harmless; the numeric encoding is platform-specific.

Check `cd` before writing, including inside conditional functions. A subshell can
contain a working-directory change, but cannot make failure handling unnecessary.
Resolve paths before changing directories if they were relative to the original cwd.

Create temporary state privately and clean only state this invocation created.
`mktemp` is a common explicit dependency, not a POSIX.1-2017 utility. A portable
alternative is a checked `mkdir` under a trusted parent with umask 077, failing on
collision, as in the example. Do not use predictable plain temporary files in a
shared writable directory. An existing path or failed creation is a stop condition.

Publication keeps the staged inode's permissions. Choose and apply `chmod` before
`mv`; restrictive temporary modes can otherwise leave a shared output unreadable.
Check every critical write, permission change and rename. Stage beside the destination
when atomic replacement is required. Confirm the filesystem assumptions and decide
whether ownership, ACLs and existing symlinks must be preserved.

Sources: [POSIX trap](https://pubs.opengroup.org/onlinepubs/9699919799/utilities/V3_chap02.html#tag_18_28),
[POSIX wait](https://pubs.opengroup.org/onlinepubs/9699919799/utilities/wait.html).
