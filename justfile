# Run just to list the recipes. Run just ci for the full gate.
# .env.just, which Git ignores, may set BUILD_SCRATCH_ROOT for this machine.
set shell := ["sh", "-eu", "-c"]
set dotenv-filename := ".env.just"
set positional-arguments

default:
    @just --list --unsorted

# Install the test tools pinned in mise.toml and the locked Python check tools.
setup: setup-py
    mise install

# Install the locked Python lint, typecheck and test tools into .venv.
setup-py:
    uv sync --locked

# Build the four marketplaces into dist/: Claude and Codex, each in local and repo mode.
build:
    python3 scripts/build_marketplace.py --host claude --mode local
    python3 scripts/build_marketplace.py --host codex --mode local
    python3 scripts/build_marketplace.py --host claude --mode repo
    python3 scripts/build_marketplace.py --host codex --mode repo

# Check Python formatting in scripts/ without writing.
format-check-py:
    uv run --locked ruff format --check scripts

# Rewrite Python files in scripts/ with Ruff.
format-py:
    uv run --locked ruff format scripts

# Check formatting of tracked installer and shell scripts in scripts/ without writing.
format-check-sh:
    #!/bin/sh
    set -euf
    command -v shfmt >/dev/null || { echo "install shfmt" >&2; exit 1; }
    IFS='
    '
    set -- $(git ls-files -z -- install.sh scripts | xargs -0 -r shfmt -f)
    [ "$#" -gt 0 ] || { echo "format-check-sh: no tracked shell scripts" >&2; exit 1; }
    shfmt -d "$@"

# Rewrite tracked installer and shell scripts in scripts/ in place.
format-sh:
    #!/bin/sh
    set -euf
    command -v shfmt >/dev/null || { echo "install shfmt" >&2; exit 1; }
    IFS='
    '
    set -- $(git ls-files -z -- install.sh scripts | xargs -0 -r shfmt -f)
    [ "$#" -gt 0 ] || { echo "format-sh: no tracked shell scripts" >&2; exit 1; }
    shfmt -w "$@"

# Check formatting of Python and shell scripts in scripts/.
format-check: format-check-py format-check-sh

# Lint scripts/ with Ruff without writing.
lint-py:
    uv run --locked ruff check --no-fix scripts

# Apply safe Ruff fixes in scripts/.
lint-fix-py:
    uv run --locked ruff check --fix scripts

# Lint tracked installer and shell scripts in scripts/ with ShellCheck.
lint-sh:
    #!/bin/sh
    set -euf
    for t in shfmt shellcheck; do
        command -v "$t" >/dev/null || { echo "install $t" >&2; exit 1; }
    done
    IFS='
    '
    set -- $(git ls-files -z -- install.sh scripts | xargs -0 -r shfmt -f)
    [ "$#" -gt 0 ] || { echo "lint-sh: no tracked shell scripts" >&2; exit 1; }
    shellcheck "$@"

# Lint Python and shell scripts in scripts/.
lint: lint-py lint-sh

# Typecheck scripts/ with basedpyright in strict mode.
typecheck-py:
    uv run --locked basedpyright

# Typecheck Python scripts.
typecheck: typecheck-py

# Run script checks, build and validate all four marketplaces, then check docs and growth.
check: format-check lint typecheck hooks-check build
    python3 scripts/build_agent_hash_registry.py --check
    python3 scripts/validate_marketplace.py
    @just docs
    @just sprawl

# Full local and CI gate.
ci: check test

# Check indexed documents with Agent Practice Docs.
docs:
    @agent-practice-docs reindex --repo . >/dev/null
    agent-practice-docs check --repo . --strict

# Compare growth with the Sprawl baseline. Forwards options such as --format json.
sprawl *args:
    @agent-practice-sprawl check --root . --no-update "$@"

# Time two full CI runs without a warmup to stay within the 30-minute limit. Keep this out of ci.
sprawl-perf *args:
    @agent-practice-sprawl perf --root . --no-update "$@"

# Run read-only Sprawl audit against per-language base standards and integration-point complexity.
sprawl-audit *args:
    @agent-practice-sprawl audit "$@"

# Run every plugin's tests, then the build scripts' tests, in a private scratch TMPDIR.
test *args:
    scripts/with-build-scratch bash scripts/test_tools.bash 'just test' python3 scripts/components.py --run-tests
    scripts/with-build-scratch uv run --locked pytest scripts/tests -q "$@"

# agent-practice-builds: pytest
[doc("Run pytest on part of the tests with the pinned tools and a private scratch TMPDIR.")]
pytest *args:
    scripts/with-build-scratch bash scripts/test_tools.bash 'just pytest' uv run --locked pytest "$@"

# Audit tests for structural smells and speed hazards.
test-audit *args:
    #!/bin/sh
    set -eu
    command -v audit-tests >/dev/null 2>&1 || {
        printf '%s\n' 'audit-tests not found on PATH; install agent-practice-builds' >&2
        exit 1
    }
    if [ "$#" -eq 0 ]; then set -- scripts/tests marketplace/plugins; fi
    exec audit-tests "$@"

# Remove this checkout's finished test runs from the scratch disk. Runs still going are kept.
clean:
    scripts/clean-build-scratch agent-practice-writing-code

# Render the shared hook templates into every plugin.
hooks:
    python3 scripts/render_hooks.py

# Fail if a rendered hook file differs from a fresh render. Writes nothing.
hooks-check:
    python3 scripts/render_hooks.py --check

# Stage the marketplaces and register selected language plugins.
install *args:
    ./install.sh "$@"

# Select native test suites using Sprawl's JSON interface. Uncertainty runs every suite.
test-changed base="origin/master":
    #!/usr/bin/env bash
    set -euo pipefail
    full() { echo "test-changed: full suite ($1)" >&2; exec just test; }
    untracked=$(git ls-files --others --exclude-standard) || full inventory
    [[ -z "$untracked" ]] || full untracked
    revision=$(git rev-parse --verify --end-of-options "$1^{commit}") || full base
    git diff --quiet "$revision" -- justfile agent-practice-sprawl.toml ':(glob)**/pyproject.toml' ':(glob)**/uv.lock' ':(glob)**/conftest.py' ':(glob)**/justfile' || full configuration
    report=$("${SPRAWL_BIN:-agent-practice-sprawl}" test-select --base "$revision" --format json) || full selector
    selection=$(jq -ers '
        select(length == 1) | .[0] |
        select(.mode == "selected" and (.tests | type == "array" and length > 0)) |
        select(all(.tests[]; type == "string" and test("^[a-zA-Z0-9_./*-]+\\z"))) |
        .tests | unique[]' <<<"$report") || full selection
    git diff --quiet "$revision" -- components.toml mise.toml || full registry
    runners=()
    while IFS= read -r file; do
        if [[ $file =~ ^marketplace/plugins/writing-(bash|cpp|css|html|js|posix-shell|python|rust|typescript)/tests/(run[.]bash|[*][*])$ ]]; then
            runner="${file%/*}/run.bash"
            [[ -f $runner && ! -L $runner ]] || full missing
            if [[ " ${runners[*]-} " != *" $runner "* ]]; then runners+=("$runner"); fi
        else
            full unmapped
        fi
    done <<<"$selection"
    scripts/with-build-scratch bash scripts/test_tools.bash 'just test-changed' \
        bash -euo pipefail -c 'for runner in "$@"; do bash "$runner"; done' _ "${runners[@]}"
    scripts/with-build-scratch uv run --locked pytest scripts/tests -q
