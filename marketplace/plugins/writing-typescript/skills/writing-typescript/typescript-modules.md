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

# Match modules to the code that runs them

Choose module settings from the code's execution path: Node loading it directly, a bundler rewriting it, or consumers loading a published package.

Will Node load the code directly, will a bundler rewrite it, or will consumers load a published package?

## Choose Node-aware or bundler resolution deliberately

Use `node16`, `node18`, `node20`, or `nodenext` for code that Node loads. These modes model Node's dual ESM and CommonJS rules. Use `bundler` only when a bundler owns final resolution and output. Bundler resolution permits extensionless imports that native Node ESM rejects. The [TypeScript module reference](https://www.typescriptlang.org/docs/handbook/modules/reference.html) defines both models.

| Version | Boundary |
| --- | --- |
| TypeScript 4.7 | [`node16` and `nodenext` became available](https://www.typescriptlang.org/docs/handbook/release-notes/typescript-4-7.html#ecmascript-module-support-in-nodejs). |
| TypeScript 5.5 | Supported minimum. Use `node16`, the moving `nodenext`, or `bundler`; fixed `node18` and `node20` are not available yet. |
| TypeScript 5.8 | The fixed [`node18` mode became available](https://www.typescriptlang.org/docs/handbook/release-notes/typescript-5-8.html#the---module-node18-flag). |
| TypeScript 5.9 | The fixed [`node20` mode became available](https://www.typescriptlang.org/docs/handbook/release-notes/typescript-5-9.html#support-for---module-node20). |
| TypeScript 6.0.3 | Example compiler. `nodenext` follows current stable Node behavior. |
| Node 22.18+ | Direct type stripping is enabled without an experimental warning. |
| Node 24.12+ | Direct type stripping is stable. |

**Preferred pattern:** Set `module` for the runtime, then use its paired module resolution. A published library must check the files consumers receive, not only its source tree.

**Gate coverage:** `tsc` checks the selected resolution model. Run an import smoke test against built or packed output because a compiler cannot prove that a package contains every exported file.

## Make package format and entry points explicit

For `.ts` and `.js`, Node uses the nearest package.json `"type"` to determine ESM or CommonJS. A published package's `"exports"` declares its public entry points and blocks undeclared subpaths. Node recommends exports for new packages that target supported Node releases. See [Node's package entry-point documentation](https://nodejs.org/api/packages.html#package-entry-points).

**Preferred pattern:** Declare `"type"` and list every supported public subpath in `"exports"`. Map type declarations alongside runtime files, and verify the packed artifact. Do not rely on consumers reaching into an internal directory.

**Gate coverage:** `tsc` validates imports against exports while checking source. A pack-and-import test validates paths and files in the published artifact.

**Version boundary:** Conditional exports differ across Node releases. Test the package's declared minimum Node version.

## Mark erased imports as types

Use `import type` when a binding exists only during checking. With `verbatimModuleSyntax`, TypeScript predictably preserves value imports and erases type imports.

```ts
// example: good
export interface Stats {
  readonly size: number;
}
```

```ts
// example: good
import type { Stats } from "./example-1.js";

export const byteSize = (stats: Stats): number => stats.size;
```

**Preferred pattern:** Separate type-only names from runtime imports. This is required for Node's lightweight type stripping and prevents runtime requests for erased declarations.

**Gate coverage:** `verbatimModuleSyntax` and typed ESLint detect many import-kind errors. A runtime import test catches missing values.

**Version boundary:** `verbatimModuleSyntax` exists from TypeScript 5.0. It is available across this skill's TypeScript 5.5+ range.

## Treat direct Node execution as stripping, not compilation

Node's [TypeScript documentation](https://nodejs.org/api/typescript.html#type-stripping) states that direct execution ignores `tsconfig.json` and does not type-check. It cannot apply `paths` or downlevel syntax. It also cannot transform TypeScript features that emit JavaScript unless the relevant Node transform support applies. Node requires file extensions in relative imports and does not support `.tsx` files.

**Preferred pattern:** Use direct Node execution only for erasable syntax that matches Node's module rules. Write relative specifiers such as `./task.ts`. Then enable TypeScript's `allowImportingTsExtensions` so `tsc` accepts them. Run `tsc --noEmit` separately. Use a full compiler or loader for `.tsx` or code that depends on tsconfig transforms.

**Gate coverage:** Successful `node file.ts` execution proves only that Node ran one path. It is not type-check evidence.

**Version boundary:** Built-in type stripping arrived in Node 22.6, became enabled by default in Node 22.18 and 23.6, and became stable in Node 24.12 and 25.2.
