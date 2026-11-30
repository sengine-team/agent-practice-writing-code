default:
    @just --list

build:
    python3 scripts/build_marketplace.py --host claude --mode local
    python3 scripts/build_marketplace.py --host codex --mode local
    python3 scripts/build_marketplace.py --host claude --mode repo
    python3 scripts/build_marketplace.py --host codex --mode repo

check: build
    python3 scripts/validate_marketplace.py

test:
    bash scripts/test_tools.bash 'just test' python3 scripts/components.py --run-tests

hooks:
    python3 scripts/render_hooks.py
