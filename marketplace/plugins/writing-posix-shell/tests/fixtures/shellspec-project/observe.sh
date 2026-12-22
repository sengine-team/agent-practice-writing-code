#!/bin/sh
# Linux-only test instrumentation. readlink and /proc are explicit test dependencies.
# This probe observes the child executable, not the interpreter's reported name.
set -eu
executable=$(/usr/bin/readlink "/proc/$$/exe")
case $executable in
*/dash | */dash-*) target=dash ;;
*/busybox | */busybox-*) target=busybox-ash ;;
*)
	printf 'unexpected executable: %s\n' "$executable" >&2
	exit 1
	;;
esac
printf '%s\n' "$target" >>./observed
printf '%s\n' "$target"
