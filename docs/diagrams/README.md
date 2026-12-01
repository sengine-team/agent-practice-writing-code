---
kind: architecture
status: built
created: 2026-12-01
last_verified: 2026-12-01
---

# Diagrams of the Writing Code plugins

These pictures show how the plugins, hooks, gate resolvers and build fit together. Each picture
answers one question, named in the table below. Each is a PlantUML source (`.puml`) with a
rendered SVG beside it, and each source lists the code it follows in its opening comments. The
[architecture overview](../architecture/overview.md) explains them in prose.

Three pictures use the C4 model, which draws software at fixed levels of zoom. The context level
shows the system and the people and systems around it. The container level shows the separately
built or run parts. The component level shows the inside of one part. The other pictures are
PlantUML activity, sequence, state and deployment diagrams.

## Agent Index

- **Kind:** architecture
- **Status:** built
- **Read when:** looking for a picture of the system, or changing code that one of these pictures
  follows.
- **Search terms:** diagrams, PlantUML, C4 context, C4 container, C4 component, deployment, sequence
  diagram, hooks per host, touch ledger, agent task workflow, contributor loop, build pipeline,
  gate discovery, SVG

## The pictures, the question each answers, and the code it follows

| Picture | Kind | Question it answers | Follows |
| --- | --- | --- | --- |
| [context.svg](context.svg) | C4 context; links to container.svg | Who uses the plugins, which hosts run them, and what outside this repository do they touch? | `README.md`, the plugin manifests, the Codex and Grok installers |
| [container.svg](container.svg) | C4 container; links to context.svg and component-plugin.svg | Which parts of this repository turn source into installed plugins, and who touches each? | `justfile`, `components.toml`, `scripts/`, `marketplace/shared/hooks/` |
| [component-plugin.svg](component-plugin.svg) | C4 component; links to container.svg | What is inside one plugin, and which part does each host use? | `marketplace/plugins/writing-python/` |
| [deployment.svg](deployment.svg) | Deployment | After install, where does each host keep its copy of the plugin, and which project files do the plugins read? | `README.md` install steps, `install_codex_hooks.sh.tmpl`, `install_grok_hooks.sh.tmpl`, `touch_ledger.py.tmpl` |
| [agent-task.svg](agent-task.svg) | Activity with swimlanes | How does one task move from request to done, through the implementer, the gate and the reviewer? | writing-python's `SKILL.md`, `review-policy.json`, `instructions/subagent-dispatch.md`, `agents/` |
| [hooks-claude-code.svg](hooks-claude-code.svg) | Sequence | What runs, in what order, when Claude Code edits a Python file and ends its turn? | `hooks/hooks.json`, `hooks/common/post_edit.sh`, `coarse_typecheck.sh`, `opt_in.sh`, `python_touch_ledger.py` |
| [hooks-codex.svg](hooks-codex.svg) | Sequence | The same question for a Codex patch | `hooks/codex/hooks.json`, `codex_post_edit.sh.tmpl`, `codex_coarse.sh.tmpl` |
| [hooks-grok.svg](hooks-grok.svg) | Sequence | The same question for a Grok edit | `hooks/grok/writing-python-gate.json`, `grok_post_edit.sh.tmpl`, `grok_coarse.sh.tmpl`, `install_grok_hooks.sh.tmpl` |
| [touch-ledger.svg](touch-ledger.svg) | State | When does an edit record exist, and what removes it? | `marketplace/shared/hooks/touch_ledger.py.tmpl` |
| [gate-discovery.svg](gate-discovery.svg) | Activity | Which commands will the resolver print for a project, and why those? | `gate_discovery.py.tmpl` and its rendered modules, `resolve_gate.sh` |
| [contributor-loop.svg](contributor-loop.svg) | Activity | What does a contributor run after a change, and where do they go back? | `justfile`, `scripts/render_hooks.py` |
| [build-pipeline.svg](build-pipeline.svg) | Activity | What does `just check` run, in what order, and where does it stop? | `justfile`, `scripts/render_hooks.py --check`, `scripts/build_marketplace.py`, `scripts/validate_marketplace.py` |

Two files are included by the others and have no picture of their own. `names.puml` holds the
labels the C4 pictures share. `style.iuml` holds the colours and fonts of the other pictures,
matched to the C4 palette.

## Render the pictures again

Render with a locally installed PlantUML. Do not use a web PlantUML server. Run from this folder:

```sh
plantuml -failfast2 -tsvg *.puml
```

The C4 pictures use the C4 library bundled with PlantUML, through `!include <C4/...>`. They were
last rendered with PlantUML 1.2026.9.

Write a literal `~` as `<U+007E>`. PlantUML reads `~` as an escape character, so `~/.grok`
renders as `/.grok`.

When the code a picture follows changes, update the `.puml` file, render it again, open the SVG
to check it, and commit both files.
