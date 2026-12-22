# Prove which interpreter runs the behavior

Keep the project's existing harness. For a new unconfigured project, use ShellSpec
with an explicit `--shell` selector for each target and `--fail-no-examples`.
The resolver's default adapter is an executable wrapper using `exec` plus the
selected interpreter argv. It preserves `["busybox", "ash"]` as two arguments;
passing the string `"busybox ash"` as an executable path does not work. Require a
positive example count and record each target's recipe, argv and status.

Use this exact schema for an existing interpreter-selecting Python harness:

```toml
[files]
"lib/common.sh" = "posix"
"spec/example_spec.sh" = "ignore"

[posix]
standard = "2017"
shells = ["dash", "busybox-ash"]
libraries = ["lib/common.sh"]

[posix.gate]
test = "python3 -m pytest tests/project"

[posix.tests]
dash = "python3 tests/harness.py --target-shell=dash"
busybox-ash = "python3 tests/harness.py --target-shell=busybox-ash"

[strict_overrides."scripts/legacy.sh"]
required_options = ["u"]
reason = "Expected failures retain explicit status handling."
```

`[files]` accepts exact root-relative paths mapped to `bash`, `posix`, `bats` or
`ignore`. `[posix.gate]` accepts trusted string recipes for `syntax`, `format`,
`lint`, `test`; they run only in `--full`. `[posix.tests]` maps configured target
names to nonempty trusted recipes. The harness must implement the shown selector.
Verify its adapter by observing a different actual interpreter per target.
The nearest config up to the Git root wins without merging ancestor gate tables.
Library entries must agree with classification. Unknown keys are rejected.
Strict overrides need a nonempty reason and a duplicate-free subset of `e` and `u`;
an empty set is an explicit exact-path exemption. They cannot apply to libraries.

An opaque `gate.test` runs once as project validation and earns no matrix coverage.
Repeating it with unused environment variables does not select another shell.
Without interpreter-selecting recipes for every required target, `--full` is
incomplete, exit 2. A configured recipe is a project assertion; observe the adapter
and inspect tests before claiming every test uses it. Bats is valid when it launches
each selected POSIX child explicitly. Its Bash harness interpreter supplies no POSIX
evidence. The fixture `test/child.bats` uses `run busybox ash "$script"` or
`run dash "$script"` selected by the requested target; Bats source belongs to the
Bash plugin, not the POSIX syntax checker. ShellSpec DSL files are harness input too.

Run syntax, strict-header policy, shfmt and ShellCheck plus relevant child behavioral
tests. Test missing/empty inputs, unusual filenames, expected failures, early pipeline
failures, failed `cd`, signal cleanup, preserved status, filesystem effects and
publication modes. Use bounded child timeouts. Assert stdout, stderr and exit status;
test output contents and permission bits where relevant. Preserve both enabled and
disabled caller options when sourcing a library. Run actual named platform jobs
when required; utility stubs alone never establish BSD/macOS support.

POSIX.1-2024 needs runtime and tool support. With ShellCheck 0.11, the bundled probe
currently leaves that target incomplete, exit 2. Report the precise missing check;
do not suppress it or report 2024 acceptance. Record ShellSpec, Bats, ShellCheck,
shfmt, BusyBox and dash package/build versions with results.

Prior art: [ShellSpec](https://github.com/shellspec/shellspec),
[Bats-core](https://github.com/bats-core/bats-core),
[ShellCheck](https://github.com/koalaman/shellcheck),
[shfmt](https://github.com/mvdan/sh).
The [Google shell guide](https://google.github.io/styleguide/shellguide.html) and
[Shellharden safety guide](https://github.com/anordal/shellharden/blob/master/how_to_do_things_safely_in_bash.md)
discuss useful error and quoting pitfalls; their Bash-specific forms need translation
before use in the 2017 contract.
