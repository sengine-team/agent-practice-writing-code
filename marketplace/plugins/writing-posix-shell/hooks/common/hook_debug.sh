# GENERATED FILE. Do not edit.
# Rendered from marketplace/shared/hooks/hook_debug.sh.tmpl
# Regenerate with: just hooks
# shellcheck shell=bash
# hook_debug.sh: sourced helper for the writing-posix-shell hooks. It sets no shell options.
# hook_debug MESSAGE...: when WRITING_POSIX_SHELL_HOOK_DEBUG=1, write one line to stderr saying why a
# hook stopped or what it ran. Without the variable it prints nothing, so default hook
# output stays unchanged. It always returns 0 and never blocks the host.
hook_debug() {
  [[ "${WRITING_POSIX_SHELL_HOOK_DEBUG:-}" == "1" ]] || return 0
  # The line is advice only: a closed or full stderr must never fail the hook.
  printf 'writing-posix-shell hook: %s\n' "$*" >&2 || return 0
  return 0
}
