# GENERATED FILE. Do not edit.
# Rendered from marketplace/shared/hooks/gate_discover.sh.tmpl
# Regenerate with: just hooks
# shellcheck shell=bash
# gate_discover.sh: sourced by resolve_gate.sh to run gate_discovery.py and read its answer.

# gate_discover SKILL_DIR ARGS...: sets discovery (the output), discovery_rc (its exit status, or
# 127 when it cannot run) and discovery_source (the gate it found, empty or "none" without one).
# A malformed conventions file, status 2, stops the resolver.
gate_discover() {
  local helper="$1/gate_discovery.py"
  shift
  discovery='' discovery_rc=0 discovery_source=''
  if [ -f "$helper" ] && command -v python3 >/dev/null 2>&1; then
    discovery="$(python3 -I "$helper" "$@" 2>&1)" || discovery_rc=$?
  else
    discovery_rc=127
  fi
  if [ "$discovery_rc" -eq 2 ]; then
    echo "resolve_gate.sh: $discovery" >&2
    exit 2
  fi
  if [ "$discovery_rc" -eq 0 ]; then
    discovery_source="$(printf '%s\n' "$discovery" | sed -n 's/^source:[[:space:]]*//p' | head -n 1)"
  fi
}

# gate_found: status 0 when discovery named a gate of the project's own.
gate_found() {
  [ -n "$discovery_source" ] && [ "$discovery_source" != none ]
}

# gate_lines KEY: print the discovery lines that start with "KEY:", if there are any.
gate_lines() {
  printf '%s\n' "$discovery" | sed -n "/^$1:/p"
}
