# Run just to list the recipes. Run just ci for the full gate.
# .env.just, which Git ignores, may set BUILD_SCRATCH_ROOT for this machine.
set dotenv-filename := ".env.just"
set positional-arguments

default:
    @just --list

# Install the test tools pinned in mise.toml: shell tools, Node, pnpm, ruff and Rust.
setup:
    mise install

# Build the four marketplaces into dist/: Claude and Codex, each in local and repo mode.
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
    @agent-practice-sprawl check --root . --no-update "$@"

# Run every plugin's tests, then the build scripts' tests, in a private scratch TMPDIR.
test:
    scripts/with-build-scratch bash scripts/test_tools.bash 'just test' python3 scripts/components.py --run-tests
    scripts/with-build-scratch uvx --with pytest-timeout pytest scripts/tests -q

# agent-practice-builds: pytest
[doc("Run pytest on part of the tests with the pinned tools and a private scratch TMPDIR.")]
pytest *args:
    scripts/with-build-scratch bash scripts/test_tools.bash 'just pytest' uvx --with pytest-timeout pytest "$@"

# Remove this checkout's finished test runs from the scratch disk. Runs still going are kept.
clean:
    scripts/clean-build-scratch agent-practice-writing-code

# Render the shared hook templates into every plugin.
hooks:
    python3 scripts/render_hooks.py

# Fail if a rendered hook file differs from a fresh render. Writes nothing.
hooks-check:
    python3 scripts/render_hooks.py --check
