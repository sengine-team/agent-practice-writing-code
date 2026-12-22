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
  falsy-default:
    file: "falsy-default.test.ts"
    test: "preserves an explicit zero"
  mutation-alias:
    file: "mutation-alias.test.ts"
    test: "does not mutate caller-owned input"
---

# Prove runtime behavior that types cannot express

Which user-visible result could still be wrong after lint and type-check pass? A runtime defect can remain in valid, strictly typed code.

## Truthiness can erase valid data

`||` selects its right operand when the left operand converts to false, including `0`, `false`, and an empty string. The [ECMAScript logical OR algorithm](https://tc39.es/ecma262/multipage/ecmascript-language-expressions.html#sec-binary-logical-operators-runtime-semantics-evaluation) defines that conversion and selection.

**Preferred pattern:** Use `??` when only `null` and `undefined` mean “missing.” Use an explicit comparison when the domain has a different sentinel.

**Gate coverage:** `strict-boolean-expressions` can identify some ambiguous conditions, but neither `tsc` nor lint knows the product meaning of zero. A behavior test proves it.

**Version boundary:** Nullish coalescing is available in TypeScript 3.7 and all supported TypeScript 5.5+ runtimes.

```ts
// example: bad-behavior
// example-id: falsy-default
// expect-proof: falsy-default
export const limit = (requested: number | undefined): number => requested || 25;
```

## Aliases can expose unintended mutation

Types describe allowed operations, not ownership. Mutating an array received from a caller can change the caller's state even when every type is correct.

**Preferred pattern:** Accept `readonly` inputs when mutation is not part of the contract. Copy before sorting, reversing, or splicing.

**Gate coverage:** `readonly` lets `tsc` reject direct mutation. No gate can infer an unstated ownership contract, so tests should check the caller-owned value.

**Version boundary:** Readonly array syntax predates the supported TypeScript 5.5+ range. Modern copying methods are standardized in [ECMAScript's Array definition](https://tc39.es/ecma262/multipage/indexed-collections.html#sec-array-objects); confirm the runtime target before using them.

```ts
// example: bad-behavior
// example-id: mutation-alias
// expect-proof: mutation-alias
export const firstSorted = (values: number[]): number | undefined => values.sort()[0];
```
