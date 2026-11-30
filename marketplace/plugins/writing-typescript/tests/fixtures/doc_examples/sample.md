---
example_toolchain:
  node: "24.19.0"
  typescript: "6.0.3"
  eslint: "10.8.1"
  typescript_eslint: "8.67.0"
  test_runner: "vitest@3.2.4"
  dependencies:
    "@testing-library/react": "16.3.0"
example_proofs:
  incorrect-answer:
    file: "incorrect-answer.test.ts"
    test: "rejects the documented answer"
---

# Executable TypeScript examples

```ts
// example: good
export const answer = 42;
```

```ts
// example: bad-gate
// expect-diagnostic: eslint:@typescript-eslint/no-floating-promises
Promise.resolve();
```

```ts
// example: bad-behavior
// example-id: incorrect-answer
// expect-proof: incorrect-answer
export const answer = 41;
```

```ts
// example: illustrative
// reason: The surrounding guide omits its application setup.
export const applicationName = "example";
```
