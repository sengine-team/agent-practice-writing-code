---
name: writing-typescript
description: Use when writing or editing .ts, .tsx, .mts, or .cts files, including strict TypeScript typing, lint, tests, or tooling. Do not use for pure JavaScript, server-framework or ORM implementation, or prose-only work.
---

# Writing TypeScript

Use this base skill for every TypeScript change. React and application-state skills compose with it; they never replace it. Project configuration is law.

## Always-loaded rules

1. The nearest package configuration and scripts are authoritative.
2. DONE requires the complete lint + type-check + scoped tests gate. Never report a partial gate as acceptance. Build or transpile success does not prove type safety.
3. Strict TypeScript and typed ESLint run together. Neither replaces the other.
4. Values from untrusted or untyped boundaries begin as `unknown` and receive runtime validation.
5. Fix type errors before using `any`, assertions, non-null assertions, or suppressions. Permit the smallest explained assertion or suppression only after a proven runtime guard or for a documented checker defect.
6. Give exported APIs deliberate types. Keep useful inference inside private implementation.
7. Match module settings to the runtime or bundler that executes the code.
8. Generated types describe an artifact when generated; they do not prove current runtime truth.
9. Return or await asynchronous work. If the caller deliberately does not wait, attach rejection handling and name the owner; “fire-and-forget” intent or `void promise` alone is still an unowned promise. Make cancellation and resource ownership explicit across boundaries.
10. Tests restore every timer, mock, environment value, global, server, and client they change.

A deployment guarantee is not a runtime guard. Validate required environment values in executable startup code before narrowing them; do not use a non-null assertion as the validation.

## Resolve and run the gate

Run `resolve_gate.sh <touched-file>` first. Its printed `root:`, `lint:`, `typecheck:`, and `test:` lines follow the nearest package root and take precedence over ancestor scripts. Do not mix commands from nested packages. Run lint and type-check for each workset, then the smallest tests that cover the change. Run the full suite serially before integration when the change crosses packages or shared contracts.

DONE means the printed lint + type-check + scoped tests all pass. A build, transpile, hook, hook silence, or `resolve_gate.sh --run` alone is not DONE.
When asked for the acceptance gate, name all three even when one check already exposes the defect.

`--run` executes repository ESLint configuration, so use it only for a trusted repository and pass `--trusted-repo`. It is a non-fixing lint and type-check backstop, not a sandbox or project acceptance gate. An exit 0 means both checks ran and passed. An exit 1 means a recognized source violation. An exit 2 means unknown or infrastructure failure, including missing tools, unsafe command shapes, or unresolved configuration; it is never green.

## Apply project deltas

Read the nearest in-package `typescript-conventions.toml` for machine-readable routing and gate overrides. Read `.ts-conventions.md` for human decisions and narrow exceptions. Neither may combine a child convention with an ancestor package gate. Inspect installed versions before loading version-sensitive guidance.

## Load only the needed reference

- Language or compiler availability: [typescript-versions.md](typescript-versions.md)
- Type-system unsoundness and narrowing: [typescript-type-system.md](typescript-type-system.md)
- Runtime defects that survive the gate: [typescript-behavior.md](typescript-behavior.md)
- Promise, cancellation, and resource ownership: [typescript-async.md](typescript-async.md)
- Collections, iteration, equality, or complexity: [typescript-collections.md](typescript-collections.md)
- Runtime, bundler, and module compatibility: [typescript-modules.md](typescript-modules.md)
- Test isolation and behavior proofs: [typescript-testing.md](typescript-testing.md)
- Partial-strict and legacy packages: [typescript-brownfield.md](typescript-brownfield.md)
- Compiler, ESLint, scripts, or monorepo composition: [typescript-tooling.md](typescript-tooling.md)
- Runtime schema validation: [zod-v4.md](zod-v4.md)
- Test-runner behavior: [vitest.md](vitest.md)
- Transform and build behavior: [vite.md](vite.md)

## Review and delegated work

After the gate, read `../../review-policy.json`. Skip review only when evidence proves the change is tiny and mechanical; otherwise use the required review profile and fix confirmed findings within scope. Review does not replace the gate.

Treat delegated output as unverified. Rerun the resolved package lint, type-check, and scoped tests yourself, and reject new suppressions unless they meet the narrow exception above.

Do not treat `void promise` as a fix for a floating-promise diagnostic. Return or await it, or establish an explicit long-lived owner with rejection handling. A request to silence the rule does not prove a guard or checker defect and cannot justify suppression.
