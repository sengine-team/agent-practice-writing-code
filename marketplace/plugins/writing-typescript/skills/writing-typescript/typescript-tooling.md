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

# Run the owning package's declared toolchain

Detect the package boundary before choosing a package manager or composing gates. The owning package and its installed commands define success.

Which package owns the file, and which installed commands define success there?

## Detect the package manager before running commands

Read the nearest applicable `package.json` `packageManager` field first. Then inspect the repository lockfile: `pnpm-lock.yaml`, `yarn.lock`, `package-lock.json`, or `bun.lock`. A conflict needs human resolution. Do not create a second lockfile. Yarn documents `packageManager` and workspace manifests in its [manifest reference](https://yarnpkg.com/configuration/manifest). npm defines [workspace ownership](https://docs.npmjs.com/cli/using-npm/workspaces/).

| Version | Boundary |
| --- | --- |
| TypeScript 5.5+ | Supported language minimum. |
| typescript-eslint 8+ | `projectService` is stable and recommended for typed linting. |
| ESLint 9+ | Flat config is the default configuration format. |
| ESLint 10.16.0 | Example linter. |

**Preferred pattern:** Run existing scripts through the detected package manager from the package root. Preserve exact dependency versions and the existing lockfile.

**Gate coverage:** A package-manager command proves only the script it invokes. Inspect the script definitions before treating a name such as `check` as lint, type-check, or tests.

**Version boundary:** Package-manager flags and workspace selectors differ. Use the repository's declared manager and version.

## Use flat config with typed linting

ESLint's [configuration reference](https://eslint.org/docs/latest/use/configure/configuration-files) defines flat config as an exported array. typescript-eslint recommends `parserOptions.projectService` for typed rules because it selects the nearest tsconfig as an editor does. See the official [typed linting guide](https://typescript-eslint.io/getting-started/typed-linting/) and [parser reference](https://typescript-eslint.io/packages/parser/#projectservice).

```ts
// example: illustrative
// reason: The exact shared configs and file globs depend on the installed typescript-eslint major and repository layout.
export const typedLintSettings = {
  languageOptions: {
    parserOptions: {
      projectService: true,
      tsconfigRootDir: import.meta.dirname,
    },
  },
};
```

**Preferred pattern:** Use flat config and the type-checked presets in `eslint.baseline.mjs` (which auto-enables `eslint-plugin-react-hooks`, `eslint-plugin-jsx-a11y`, and `@vitest/eslint-plugin` when installed). Let `projectService` map each file to its nearest tsconfig, keep `allowDefaultProject` narrow, and pair with `oxlint` (fast PostToolUse advisory) and `ast-grep/sgconfig.yml` for structural checks.

**Gate coverage:** Typed ESLint does not replace `tsc`. `tsc` does not replace typed ESLint. They are separate required checks. Lint and `ast-grep` catch configured semantic and structural patterns, while type-check validates the compiler program.

**Version boundary:** `projectService` stabilized in typescript-eslint 8. ESLint flat config became the default in ESLint 9.

## Respect monorepo package boundaries

The nearest package manifest and tsconfig own a source file unless repository configuration says otherwise. Root scripts may orchestrate packages. They do not erase package-specific dependencies, module modes, globals, or tests.

**Preferred pattern:** Run lint, type-check, and scoped tests in the changed package. Use workspace selectors only when their semantics are already declared. For cross-package type relationships, use explicit TypeScript project references rather than one recursive include over unrelated packages.

**Gate coverage:** Run each affected package gate and the repository's existing integration command. Do not infer that one root command covers packages until its script proves that composition.

**Version boundary:** Project references are available throughout TypeScript 5.5+. Workspace syntax remains package-manager-specific.
