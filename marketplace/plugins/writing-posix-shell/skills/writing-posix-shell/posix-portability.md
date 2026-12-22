# State the shell and utility contracts separately

POSIX.1-2017 is the default for both shell language and utilities. POSIX.1-2024
adds features including `pipefail` and dollar-single-quotes. Require an explicit
project target and actual deployed-shell support before using them. The resolver
also probes current checking tools; incompatible tools leave checks incomplete,
exit 2. ShellCheck 0.11 does not accept all required 2024 features in `sh` mode.
Do not promise a working 2024 gate from runtime capability alone.

Run dash and BusyBox ash as independent required implementations. Bash `--posix`
is useful supplementary evidence; it still accepts extensions and cannot be the
only portability oracle. Record exact executable argv and package/build versions.
dash does not expose a reliable `--version`; record the installed package or build
provenance instead of guessing. Include additional project deployment platforms
when required; passing on Linux says nothing about unrun macOS/BSD utilities.

Use POSIX forms of `printf`, `case`, `[ ... ]`, `.`, `find`, `sed` and `awk`.
Arrays, `[[ ... ]]`, process substitution, `source`, `local`, here strings and
Bash-only parameter expansion are outside this contract. Syntax checks cannot
detect every utility extension. Examples such as GNU `sed -i`, `readlink -f`,
`stat -c`, `date -d`, `grep -P` and long GNU options need explicit dependencies
or portable replacements. BSD `sed -i` takes a suffix differently; avoiding
in-place editing with checked staged output is often clearer.

For pathname enumeration, use quoted glob arguments or POSIX
`find ... -exec command {} +`. A portable batching pattern is:

```sh
find . -type f -exec sh -c '
	for path do printf "<%s>\n" "$path"; done
' enumeration {} +
```

The dummy `enumeration` occupies `$0`; filenames start at `$1`. `find` passes
pathnames as argv, preserving embedded newlines. For tests, replace `sh` with the
selected interpreter adapter so helpers do not silently use the host `/bin/sh`.
Do not parse `ls`, `for file in $(find ...)`, or newline-separated filenames.
`read -d`, `find -print0` and `xargs -0` are not POSIX.1-2017. If a project needs
NUL-delimited tools, declare and test those dependencies rather than calling them
portable. Shell variables cannot contain NUL.

Option portability is independent of quoting. Use `./` for relative pathname
operands, redirections, or a utility's documented separator. Do not mechanically
add `--` to utilities that lack it. Consider locale for sorting, regex and messages;
tests can set `LC_ALL=C` when their expected output requires that locale.

Controlled stubs can reject a representative GNU-only option or inject a cleanup
failure. They prove the code handles that model; they do not establish actual BSD
acceptance. Use actual macOS/BSD runners for a named deployment target, and mark
that target incomplete while its runner is unavailable. Some BusyBox builds resolve
applets internally; use explicit stub paths when testing utility option models.

Sources: [POSIX.1-2017 shell](https://pubs.opengroup.org/onlinepubs/9699919799/utilities/V3_chap02.html),
[POSIX.1-2024 set](https://pubs.opengroup.org/onlinepubs/9799919799/utilities/set.html),
[shfmt](https://github.com/mvdan/sh), [BusyBox](https://busybox.net/).
