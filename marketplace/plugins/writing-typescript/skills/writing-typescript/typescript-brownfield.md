---
example_toolchain:
  node: "26.14.0"
  typescript: "6.0.3"
  eslint: "10.16.0"
  typescript_eslint: "8.74.0"
  test_runner: "vitest@5.1.2"
  dependencies:
    "@testing-library/react": "16.3.3"
example_proofs:
---

# Tighten the changed package without hiding new errors

A partial-strict migration should improve changed code without pretending the whole repository is clean. Use the smallest owned boundary that can become stricter and stay green.

What is the smallest owned boundary that can become stricter and stay green?

## Establish the current package boundary

Find the nearest package manifest, tsconfig, lint config, scripts, and tests. Record existing failures before changing policy. TypeScript's [`strict` option](https://www.typescriptlang.org/tsconfig/strict.html) enables a family of checks. Their exact contents can change in future compiler versions.

| Version | Boundary |
| --- | --- |
| TypeScript 5.5+ | Supported minimum for new or migrated code. |
| TypeScript 6.0.3 | Example compiler and the version used to validate examples. |
| Any upgrade | Re-run the package gate because `strict` can add stricter checks. |

**Preferred pattern:** Use one package or project reference as the migration unit. Preserve a reproducible baseline. Then reject new errors in touched files and new modules.

**Gate coverage:** Run the changed package's lint, type-check, and scoped tests. Record a repository-wide failure that predates the change. It is not permission to skip the changed package.

**Version boundary:** Pin the compiler during a migration workset. Review release notes before combining a compiler upgrade with strictness changes.

## Move strictness forward through configuration

Use an extending tsconfig or a project reference to apply stronger options to an owned source set. Do not add broad suppressions or weaken the shared config. Do not exclude changed files merely to make the gate green. TypeScript documents project boundaries in [Project References](https://www.typescriptlang.org/docs/handbook/project-references.html).

```ts
// example: good
export function requireName(value: unknown): string {
  if (typeof value !== "string" || value.length === 0) {
    throw new TypeError("name must be a non-empty string");
  }
  return value;
}
```

**Preferred pattern:** Narrow unknown input at the boundary. Keep the strict region free of new assertions and suppressions. Convert one dependency edge at a time when legacy values enter strict code.

**Gate coverage:** `tsc` checks strict compiler rules. Typed ESLint checks typed behavior rules. Tests prove runtime validation and compatibility.

**Version boundary:** Options such as `noUncheckedIndexedAccess` and `exactOptionalPropertyTypes` change how existing declarations are consumed. Enable them in a scoped workset and fix the resulting boundary types.

## Keep the migration reviewable

Separate mechanical fixes from behavior changes when practical. Do not combine whole-repository formatting, dependency upgrades, module conversion, and strictness in one migration.

**Preferred pattern:** State the old baseline, the new enforced scope, remaining exclusions, and the next boundary. Each exclusion needs an owner and a removal condition.

**Gate coverage:** CI must run the strict subproject so future changes cannot bypass it. A local editor setting is not an enforcement boundary.

**Version boundary:** Remove compatibility layers only after all supported compilers and consumers accept the stricter contract.
