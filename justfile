default:
    @just --list

build:
    python3 scripts/build_marketplace.py --host claude --mode local
    python3 scripts/build_marketplace.py --host codex --mode local
    python3 scripts/build_marketplace.py --host claude --mode repo
    python3 scripts/build_marketplace.py --host codex --mode repo

# Build all four marketplaces, validate them, then check docs and growth.
check: hooks-check build
    python3 scripts/build_agent_hash_registry.py --check
    python3 scripts/validate_marketplace.py
    @just docs
    @just agent-practice-sprawl

# Full local and CI gate.
ci: check test

# Check indexed documents with Agent Practice Docs.
docs:
    @agent-practice-docs reindex --repo . >/dev/null
    agent-practice-docs check --repo . --strict

# Compare growth with the Sprawl baseline. Forwards options such as --format json.
agent-practice-sprawl *ARGS:
    @agent-practice-sprawl check --root . --no-update {{ARGS}}

test:
    bash scripts/test_tools.bash 'just test' python3 scripts/components.py --run-tests
    uvx --with pytest-timeout pytest scripts/tests -q

hooks:
    python3 scripts/render_hooks.py

# Fail if a rendered hook file differs from a fresh render. Writes nothing.
hooks-check:
    python3 scripts/render_hooks.py --check
