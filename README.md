# Agent Practice Writing Code

Agent Practice Writing Code is part of Agent Practices.

Install any of the six language plugins on its own. The marketplace includes writing-bash,
writing-posix-shell, writing-cpp, writing-python, writing-rust and writing-typescript.

Run `just build` from this checkout with Python 3.12 or newer. Register the local marketplace
with your host, then install the plugin you want. For example, to install writing-python:

```sh
claude plugin marketplace add "$PWD/dist/claude-local"
claude plugin install writing-python@agent-practice-writing-code-local
```

```sh
codex plugin marketplace add "$PWD/dist/codex-local"
codex plugin add writing-python@agent-practice-writing-code-local
```

Each directory under `marketplace/plugins/` owns its manifests, skills, hooks and tests.
Edit shared hook templates in `marketplace/shared/hooks/` and run `just hooks` to regenerate
their copies. Run `just check` to build and validate the marketplaces. Run `just test` with
mise and uv installed to exercise the six plugin suites.
