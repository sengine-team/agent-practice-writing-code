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

# Match guidance to the installed TypeScript

Which compiler will check this package? Inspect the installed version before relying on newer inference, syntax, library declarations, or configuration defaults.

## Version boundary determines available behavior

This family supports typed TypeScript 5.5 and later. The examples use TypeScript 6.0.3 and Node 24.19.0. They also use ESLint 10.8.1 and typescript-eslint 8.67.0.

TypeScript 5.5 added inferred type predicates and constant indexed-access narrowing. TypeScript 6 may therefore accept code that the minimum supported compiler rejects. See the [TypeScript 5.5 release notes](https://www.typescriptlang.org/docs/handbook/release-notes/typescript-5-5.html) and the [TypeScript 6.0 release notes](https://www.typescriptlang.org/docs/handbook/release-notes/typescript-6-0.html).

**Preferred pattern:** Read the package's installed compiler version and its `tsconfig.json`. Write public code for the declared minimum, even when a newer editor compiler offers more inference.

**Gate coverage:** Run the package's own `tsc` command. ESLint and a build do not establish compatibility with its declared compiler.

```ts
// example: good
export function present<T>(value: T | undefined): value is T {
  return value !== undefined;
}
```

Use an explicit predicate when the package must retain the same narrowing behavior across its supported compiler range. A predicate is still a claim made by its implementation, so test it at runtime.
