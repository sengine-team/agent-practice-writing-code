<!-- agent-practice-docs: ignore -->
<!-- agent-practice-docs: ignore -->
# Package TypeScript conventions

The nearest in-package conventions win. Keep package-specific decisions here, including migration
notes and justified exceptions.

Prose never becomes a command. Define runnable gate commands only in
`typescript-conventions.toml`, `package.json`, a Makefile, justfile, mise task or Taskfile, or the files the TOML names.
