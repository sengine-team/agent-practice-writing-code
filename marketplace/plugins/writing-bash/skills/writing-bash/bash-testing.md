<!-- agent-practice-docs: ignore -->
<!-- agent-practice-docs: ignore -->
# Test the script's own process contract

Always invoke an executable in a fresh child Bash. A Bats test that sources a script
can accidentally lend it the harness's strict options and hide a missing header.
Sourced libraries need separate tests comparing caller options before and after load,
including disabled as well as enabled options. Mock external commands at the process
boundary; assert their argv so quoting mistakes remain visible.

Use the existing project harness. Unconfigured Bash projects default to Bats; preserve
Python integration tests or ShellSpec when already established. A behavioral case
asserts exit status, stdout, stderr and filesystem effects together. Include success,
expected nonzero and real failure paths. Test unset and explicitly empty input,
spaces/newlines/globs/leading hyphens, failed cd, partial producers, cleanup status,
signals and the final permissions of published artifacts. Run signal children with a
timeout and clean up only their own process tree.

The backstop uses `bash -n`, shfmt and ShellCheck plus the executable header policy.
These are static checks, not a proof of error propagation. Bats source uses shfmt's
`bats` parser and `shellcheck --shell=bats`; never feed it to `bash -n`. The resolver
probes valid Bats syntax rather than assuming a version string implies support.
It runs Bats only under `--full`, checks that actual cases exist, and reports missing
tools or tests as incomplete. Hook silence cannot fill that gap.

Keep faulty/corrected regression pairs when teaching status hazards. Assert the faulty
case's specific failure or unsafe effect, not just any nonzero result. A syntax error
must not stand in for a producer failure. Every configured older Bash needs real
syntax and behavioral runs; missing that exact interpreter fails compatibility
acceptance rather than becoming a skipped-green test.

[Bats-core](https://github.com/bats-core/bats-core) documents command assertions.
[ShellSpec](https://github.com/shellspec/shellspec) supports multi-shell behavioral tests.
[shfmt](https://github.com/mvdan/sh) documents dialect and EditorConfig handling.
