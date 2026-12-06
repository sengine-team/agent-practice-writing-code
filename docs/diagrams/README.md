---
kind: architecture
status: built
created: 2026-12-01
last_verified: 2026-12-06
---

# Diagrams of the Writing Code plugins

These pictures show how the plugins, hooks, gate resolvers and build fit together. Each picture
answers one question, named in the table below. Each is a PlantUML source (`.puml`) with a
rendered SVG beside it, and each source lists the code it follows in its opening comments. The
[architecture overview](../architecture/overview.md) explains them in prose.

Three pictures use the C4 model, which draws software at fixed levels of zoom. The context level
shows the system and the people and systems around it. The container level shows the separately
built or run parts. The component level shows the inside of one part. The other pictures are
PlantUML activity, sequence, state, deployment and component diagrams.

## Agent Index

- **Kind:** architecture
- **Status:** built
- **Read when:** looking for a picture of the system, or changing code that one of these pictures
  follows.
- **Search terms:** diagrams, PlantUML, C4 context, C4 container, C4 component, deployment, sequence
  diagram, hooks per host, touch ledger, agent task workflow, contributor loop, build pipeline,
  gate discovery, SVG, module map, Agent Practice Sprawl modules, hook library, hook_lib.sh,
  hook debug switch

## The pictures, the question each answers, and the code it follows

| Picture | Kind | Question it answers | Follows |
| --- | --- | --- | --- |
| [context.svg](context.svg) | C4 context; links to container.svg | Who uses the plugins, which hosts run them, and what outside this repository do they touch? | `README.md`, the plugin manifests, the Codex and Grok installers |
| [container.svg](container.svg) | C4 container; links to context.svg and component-plugin.svg | Which parts of this repository turn source into installed plugins, and who touches each? | `justfile`, `components.toml`, `release/agent-hashes.json`, `scripts/`, `marketplace/shared/hooks/` |
| [component-plugin.svg](component-plugin.svg) | C4 component; links to container.svg | What is inside one plugin, and which part does each host use? | `marketplace/plugins/writing-python/`, including `hooks/common/hook_lib.sh` and `hook_debug.sh` |
| [deployment.svg](deployment.svg) | Deployment | After install, where does each host keep its copy of the plugin, and which project files do the plugins read? | `README.md` install steps, `install_codex_hooks.sh.tmpl`, `install_grok_hooks.sh.tmpl`, `touch_ledger.py.tmpl` |
| [agent-task.svg](agent-task.svg) | Activity with swimlanes | How does one task move from request to done, through the implementer, the gate and the reviewer? | writing-python's `SKILL.md`, `review-policy.json`, `instructions/subagent-dispatch.md`, `agents/` |
| [hooks-claude-code.svg](hooks-claude-code.svg) | Sequence | What runs, in what order, when Claude Code edits a Python file and ends its turn? | `hooks/hooks.json`, `hooks/common/post_edit.sh`, `coarse_typecheck.sh`, `hook_lib.sh.tmpl`, `hook_debug.sh.tmpl`, `opt_in.sh`, `python_touch_ledger.py` |
| [hooks-codex.svg](hooks-codex.svg) | Sequence | The same question for a Codex patch | `hooks/codex/hooks.json`, `codex_post_edit.sh.tmpl`, `codex_coarse.sh.tmpl`, `hook_lib.sh.tmpl` |
| [hooks-grok.svg](hooks-grok.svg) | Sequence | The same question for a Grok edit | `hooks/grok/writing-python-gate.json`, `grok_post_edit.sh.tmpl`, `grok_coarse.sh.tmpl`, `hook_lib.sh.tmpl`, `install_grok_hooks.sh.tmpl` |
| [touch-ledger.svg](touch-ledger.svg) | State | When does an edit record exist, and what removes it? | `marketplace/shared/hooks/touch_ledger.py.tmpl`, its callers in `hook_lib.sh.tmpl` |
| [gate-discovery.svg](gate-discovery.svg) | Activity | Which commands will the resolver print for a project, and why those? | `gate_discovery.py.tmpl` and its rendered modules, including `partial_note` in `gate_runners.py.tmpl`, `resolve_gate.sh` |
| [contributor-loop.svg](contributor-loop.svg) | Activity | What does a contributor run after a change, and where do they go back? | `justfile`, `mise.toml`, `scripts/test_tools.bash`, `scripts/render_hooks.py`, `scripts/build_agent_hash_registry.py` |
| [build-pipeline.svg](build-pipeline.svg) | Activity | What does `just check` run, in what order, and where does it stop? | `justfile`, `scripts/render_hooks.py --check`, `scripts/build_marketplace.py`, `scripts/build_agent_hash_registry.py --check`, `scripts/validate_marketplace.py` |
| [module-map.svg](module-map.svg) | Component map | As Agent Practice Sprawl sees the repo, which module owns which code, and what depends on what? | `agent-practice-sprawl.toml` modules and `[growth] generated`, `marketplace/shared/hooks/manifest.toml`, the `source` and import lines in the hook bodies, `resolve_gate.sh` and `scripts/` |

Two files are included by the others and have no picture of their own. `names.puml` holds the
labels the C4 pictures share. `style.iuml` holds the colours and fonts of the other pictures,
matched to the C4 palette.

## Render the pictures again

Use a locally installed PlantUML, never a web PlantUML server. Run this from the diagrams folder:

```sh
plantuml -failfast2 -tsvg *.puml
```

The C4 pictures use the C4 library bundled with PlantUML, through `!include <C4/...>`. They were
last rendered with PlantUML 1.2026.9.

Write a literal `~` as `<U+007E>`. PlantUML reads `~` as an escape character, so `~/.grok`
renders as `/.grok`. Two option flags in one C4 description, such as `--write ... --check`,
render as struck-through text, and a leading `*` becomes a bullet. Reword or escape them.

When the code a picture follows changes, update the `.puml` file, render it again, open the SVG
to check it, and commit both files.
