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
