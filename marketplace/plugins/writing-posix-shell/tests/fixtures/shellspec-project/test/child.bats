#!/usr/bin/env bats
# Bash-owned harness. Arrays here do not become POSIX source.
@test "observed ${TARGET_SHELL}: Bats launches the selected POSIX child" {
	case "$TARGET_SHELL" in
	dash) child=(dash) ;;
	busybox-ash) child=(busybox ash) ;;
	*) return 1 ;;
	esac
	run "${child[@]}" "$BATS_TEST_DIRNAME/../observe.sh"
	[ "$status" -eq 0 ]
	[ "$output" = "$EXPECTED_TARGET" ]
	run "${child[@]}" "$BATS_TEST_DIRNAME/../hello.sh" "two words"
	[ "$status" -eq 0 ]
	[ "$output" = "hello <two words>" ]
}
