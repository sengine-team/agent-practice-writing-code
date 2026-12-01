---
kind: architecture
status: built
created: 2026-12-01
last_verified: 2026-12-01
---

# Diagrams of the Writing Code plugins

These pictures show how the plugins, hooks, gate resolvers and build fit together. Each picture
is a PlantUML source (`.puml`) with a rendered SVG beside it. The
[architecture overview](../architecture/overview.md) explains them in prose.

Three pictures use the C4 model, which draws software at fixed levels of zoom. The context level
shows the system and the people and systems around it. The container level shows the separately
built or run parts. The component level shows the inside of one part.

## Agent Index

- **Kind:** architecture
- **Status:** built
- **Read when:** looking for a picture of the system, or changing code that one of these pictures
  follows.
- **Search terms:** diagrams, PlantUML, C4 context, C4 container, C4 component, sequence diagram,
  build pipeline, gate discovery, SVG

## The pictures and the code they follow

| Picture | Zoom | Follows | Links to |
| --- | --- | --- | --- |
| [context.svg](context.svg) | C4 system context: people, agent hosts, the project | `README.md`, the plugin manifests | container.svg |
| [container.svg](container.svg) | C4 containers: the parts of this repository | `justfile`, `components.toml`, `scripts/`, `marketplace/shared/hooks/` | context.svg, component-plugin.svg |
| [component-plugin.svg](component-plugin.svg) | C4 components inside one plugin | `marketplace/plugins/writing-python/` | container.svg |
| [edit-sequence.svg](edit-sequence.svg) | Sequence of one Python edit in Claude Code | writing-python's `hooks/hooks.json`, `hooks/common/post_edit.sh`, `hooks/common/coarse_typecheck.sh`, `opt_in.sh`, the touch ledger | none |
| [gate-discovery.svg](gate-discovery.svg) | Activity: the order the resolver checks | `marketplace/shared/hooks/gate_discovery.py.tmpl` and its rendered modules, `resolve_gate.sh` | none |
| [build-pipeline.svg](build-pipeline.svg) | Activity: templates to plugins to the four marketplaces | `scripts/render_hooks.py`, `scripts/build_marketplace.py`, `scripts/validate_marketplace.py`, `justfile` | none |

`names.puml` holds the labels the C4 pictures share. It is included by the other files and has no
picture of its own.

## Render the pictures again

Render with a locally installed PlantUML. Do not use a web PlantUML server. Run from this folder:

```sh
plantuml -tsvg context.puml container.puml component-plugin.puml edit-sequence.puml gate-discovery.puml build-pipeline.puml
```

The C4 pictures use the C4 library bundled with PlantUML, through `!include <C4/...>`. They were
last rendered with PlantUML 1.2026.9.

When the code a picture follows changes, update the `.puml` file, render it again, and commit both
files.
