---
name: writing-js
description: >
  Use when writing or editing standalone vanilla JavaScript: browser scripts,
  single-file HTML games or three.js pages, and Node scripts with no TypeScript
  build step. Positive: .js, .mjs, .cjs, and inline scripts in .html.
  Negative: .ts, .tsx, .mts, .cts, packages with a TypeScript build, React or
  application-state TypeScript work (use writing-typescript), prose-only work.
---

# Writing JavaScript

Use this skill for vanilla JavaScript that runs as written. Project configuration is law.
If the nearest package has a TypeScript build, `tsconfig.json` that owns the file, or
`.ts` sources, stop and use writing-typescript.

## Routing boundary

- writing-js owns `.js`, `.mjs`, `.cjs`, and `<script>` blocks in `.html`.
- writing-typescript owns `.ts`, `.tsx`, `.mts`, `.cts`, and JavaScript that is compiled
  or type-checked as part of a TypeScript package.
- A single-file HTML game with inline script stays here even when it loads three.js
  from a script tag.

## Always-loaded rules

1. Resolve the gate with `resolve_gate.sh` before editing, then run it on what you touched.
2. DONE is oxlint + `node --check` + optional `tsc --allowJs --checkJs --noEmit` when the
   project asks for JSDoc typing, plus scoped tests. Hook silence is unknown, not green.
3. Use `===` and `!==`. Do not use `==` or `!=`.
4. Declare every name. Do not read an undeclared global.
5. Return a promise or attach `.catch()`. Do not leave a floating promise.
6. Do not use `__proto__`. Do not call `hasOwnProperty` on the object itself.
7. Do not write untrusted text through `innerHTML`, `outerHTML`, `insertAdjacentHTML`,
   or `document.write`. Use `textContent` or a trusted sanitizer the project already owns.
8. Keep browser globals and Node globals distinct. Do not assume `document` in a Node script.

## Resolve and run the gate

Run `resolve_gate.sh <dir>` first. Print mode names `lint:`, `typecheck:`, and `test:`.
`--run-file <file>` lints one `.js` or `.html` file. `--run <dir>` is the read-only backstop:
oxlint with the plugin rules, `node --check`, and `tsc --allowJs --checkJs --noEmit` when
`jsconfig.json` or `tsconfig.json` enables `checkJs`. `--run` is not DONE when the project
gate differs.

No `package.json` is required. oxlint runs from `PATH` or `WRITING_JS_OXLINT`.

## Hooks

PostToolUse and Stop are advisory and opt-in through `.claude/writing-js-gate.local`.
The after-edit hook runs oxlint on the edited JavaScript or HTML file and must stay fast.
Stop runs the coarse gate after a recorded edit. Hooks never satisfy DONE.

## Review and delegated work

After the gate, read `../../review-policy.json`. Dispatch `js-implementer` for JavaScript
edits and `js-reviewer` for the post-gate review. Treat delegated output as unverified and
rerun the gate yourself.
