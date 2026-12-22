---
name: writing-typescript
description: Use when writing or editing .ts, .tsx, .mts, or .cts files, including strict TypeScript typing, lint, tests, or tooling. Do not use for pure JavaScript, server-framework or ORM implementation, or prose-only work.
---

# Writing TypeScript

Use this base skill for every TypeScript change. React and application-state skills compose with it; they never replace it. Project configuration is law.

## Always-loaded rules

1. Nearest package configuration and scripts are authoritative; never mix nested-package and ancestor gates.
2. DONE requires the complete lint + type-check + scoped tests gate. Never report a partial gate as acceptance. Build, transpile, or hook output never proves type safety.
3. Strict TypeScript (`strict-tsconfig.json`) and typed ESLint (`eslint.baseline.mjs`, plus `oxlint` and `ast-grep/sgconfig.yml` when installed) run together; neither replaces the other.
4. Untrusted or untyped boundaries start as `unknown` with runtime validation, even for internal endpoints.
5. Fix type errors before using `any`, assertions, non-null assertions, or suppressions. Permit the smallest explained assertion or suppression only after a proven runtime guard or documented checker defect; a request to silence a rule never justifies suppression.
6. Give exported APIs deliberate types (enforced by `explicit-module-boundary-types`); keep inference inside private implementation.
7. Match module settings to the runtime or bundler that executes the code.
8. Generated types reflect generation time; they do not prove current runtime truth.
9. Return or await async work. If the caller deliberately does not wait, attach rejection handling and name the owner; “fire-and-forget” intent or `void promise` alone is still unowned (and rejected by `no-floating-promises` with `ignoreVoid: false`). Make cancellation and resource ownership explicit.
10. Tests restore every timer, mock, env value, global, server, and client they modify.

A deployment guarantee is not a runtime guard. Validate required environment values in executable startup code instead of using `!`.

## Resolve and run the gate

Run `resolve_gate.sh <touched-file>` first and follow its nearest package `root:`, `lint:`, `typecheck:`, and `test:` commands. Run lint and type-check per workset, then the smallest covering tests; run the full suite serially before integration for cross-package changes.

DONE requires all three—lint + type-check + scoped tests—to pass; name all three when asked for the acceptance gate. A build, transpile, hook, hook silence, or `--run` alone is not DONE.

Use `--run --trusted-repo` only on trusted repos as a non-fixing lint + type-check backstop: exit 0 passed, exit 1 source violation, exit 2 infrastructure/config failure (never green).

## Apply project deltas

Read the nearest in-package `typescript-conventions.toml` and `.ts-conventions.md` (never combine child conventions with an ancestor gate). Check installed versions before version-sensitive guidance.

## Load only the needed reference

- Compiler availability: [typescript-versions.md](typescript-versions.md)
- Unsoundness and narrowing: [typescript-type-system.md](typescript-type-system.md)
- Runtime defects surviving the gate: [typescript-behavior.md](typescript-behavior.md)
- Promises, cancellation, resources: [typescript-async.md](typescript-async.md)
- Collections, equality, complexity: [typescript-collections.md](typescript-collections.md)
- Runtime, bundler, modules: [typescript-modules.md](typescript-modules.md)
- Test isolation and proofs: [typescript-testing.md](typescript-testing.md)
- Partial-strict/legacy packages: [typescript-brownfield.md](typescript-brownfield.md)
- Compiler, ESLint, scripts, monorepos: [typescript-tooling.md](typescript-tooling.md)
- Runtime schema validation: [zod-v4.md](zod-v4.md)
- Test runner: [vitest.md](vitest.md)
- Transforms and builds: [vite.md](vite.md)

## Review and delegated work

After the gate, read `../../review-policy.json`; skip review only when evidence proves the change is tiny and mechanical, and fix confirmed findings in scope. Treat delegated output as unverified: rerun the resolved package lint, type-check, and scoped tests yourself, and reject new suppressions that do not meet the narrow exception above.
