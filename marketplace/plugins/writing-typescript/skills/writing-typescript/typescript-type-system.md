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
  structural-options:
    file: "structural-options.test.ts"
    test: "rejects extra properties hidden by a variable"
  unchecked-predicate:
    file: "unchecked-predicate.test.ts"
    test: "rejects an unchecked type predicate"
---

# Make type claims match runtime evidence

What evidence makes the narrower type true? TypeScript is structurally typed, and several accepted constructs can still make false runtime claims.

## Assertions do not validate values

An unsafe assertion silences uncertainty without runtime effect ([TypeScript handbook](https://www.typescriptlang.org/docs/handbook/2/everyday-types.html#type-assertions)).

**Preferred pattern:** Accept untrusted data as `unknown`, check every required property, and return a narrowed value only after those checks.

**Gate coverage:** `eslint.baseline.mjs` enforces `@typescript-eslint/no-unsafe-type-assertion`, `@typescript-eslint/explicit-module-boundary-types`, and `@typescript-eslint/method-signature-style` (`property`). Behavior tests must still verify custom type guards and runtime schemas.

**Version boundary:** Applies across TypeScript 5.5+.

```ts
// example: bad-gate
// expect-diagnostic: eslint:@typescript-eslint/no-unsafe-type-assertion
export interface User {
  readonly name: string;
}
export const readName = (value: unknown): string => (value as User).name;
```

## Structural assignment can bypass an excess property check

Excess-property checks apply more strongly to fresh object literals than to values first stored in variables. The [TypeScript object-types guide](https://www.typescriptlang.org/docs/handbook/2/objects.html#excess-property-checks) documents this distinction.

**Preferred pattern:** Validate external configuration and use `satisfies` on authored literals when extra keys are mistakes. Do not treat an interface assignment as runtime validation.

**Gate coverage:** `tsc` catches a fresh literal with a misspelled property. It does not reject every structurally compatible variable, so a boundary test is required.

**Version boundary:** `satisfies` requires TypeScript 4.9 and is available throughout the supported TypeScript 5.5+ range.

```ts
// example: bad-behavior
// example-id: structural-options
// expect-proof: structural-options
export interface Options {
  readonly retries: number;
}
const supplied = { retries: 2, retrise: 20 };
export const options: Options = supplied;
```

## Variance changes which callbacks are safe

Under `strictFunctionTypes`, function-property parameters are contravariant while method parameters remain bivariant ([TypeScript 2.6 release notes](https://www.typescriptlang.org/docs/handbook/release-notes/typescript-2-6.html#strict-function-types)).

**Preferred pattern:** Declare callbacks as function properties (`handle: (value: T) => void`). Test runtime dispatch when third-party method types expose bivariance.

**Gate coverage:** `@typescript-eslint/method-signature-style` (`property`) enforces function-property signatures in project code; tests cover external method types.

**Version boundary:** Applies across TypeScript 5.5+.

```ts
// example: illustrative
// reason: The method exception needs a shared event hierarchy and runtime dispatcher that this focused reference does not define.
interface Listener<T> {
  handle(value: T): void;
}
```

## Narrow with checks tied to the value

Narrowing must preserve valid falsy values and discriminants. The [narrowing handbook](https://www.typescriptlang.org/docs/handbook/2/narrowing.html) describes built-in guards and discriminated unions. TypeScript 5.5 can infer some predicates, but an explicit predicate remains an unchecked claim.

**Preferred pattern:** Compare nullish values directly, use discriminated unions, and make user-defined guards inspect all required runtime facts.

**Gate coverage:** `strictNullChecks` and typed lint catch many unsafe truthiness checks. Tests must establish that a custom guard accepts and rejects the right values.

**Version boundary:** Inferred predicates begin in TypeScript 5.5; explicit guards work across the supported range.

```ts
// example: bad-behavior
// example-id: unchecked-predicate
// expect-proof: unchecked-predicate
export interface Named {
  readonly name: string;
}
export const isNamedWeak = (value: unknown): value is Named =>
  typeof value === "object" && value !== null;
```

```ts
// example: illustrative
// reason: This guard is shown in isolation because runtime validation requirements depend on the application's full User schema.
export function isNamed(value: unknown): value is { name: string } {
  return typeof value === "object" && value !== null &&
    "name" in value && typeof value.name === "string";
}
```
