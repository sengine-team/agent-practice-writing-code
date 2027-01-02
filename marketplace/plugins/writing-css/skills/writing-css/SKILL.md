---
name: writing-css
description: Use when writing or editing CSS, including modern web-app stylesheets, Standard Ebooks or EPUB3 styles, print or static CSS, stylelint or biome failures, !important, duplicate properties, or broken var() syntax. Excludes HTML markup, JavaScript/TypeScript logic, and Markdown or prose work.
---

# Writing CSS

Keep stylesheets valid and honest about the target. Web apps, Standard Ebooks EPUB, and print CSS follow different selector and unit rules. Resolve the profile before judging specificity.

## Resolve the gate

Run `bash resolve_gate.sh <root>` from this skill folder. It prints stylelint and biome commands and does not run them. `--run` executes the read-only backstop. DONE means the project gate plus the printed stylelint and biome checks on the touched CSS. Hooks never establish DONE.

Read the nearest `css-conventions.toml`. `profile` is `web-app`, `epub-standard-ebooks`, or `print-static`. Aliases `web`, `epub`, `print`, and `print/static` still work. If the file is absent, the resolver auto-detects from path names and from `epub|type` or `@namespace epub` in the CSS. See [css-conventions.sample.toml](css-conventions.sample.toml).

## Rules while writing

1. Prefer cascade and custom properties over `!important`.
2. Do not repeat a property in the same block unless a fallback is required and commented.
3. Write `var(--name)` with a closed call and a `--` name.
4. Web-app: keep selectors flat and low-specificity. Prefer classes, `@layer`, and Grid or Flexbox. Do not use ID selectors or deep contextual chains.
5. Standard Ebooks / EPUB3: use highly selective contextual selectors such as `section[epub|type~="chapter"] > p + p` so chapter styles do not leak. Prefer `em` units and e-reader-safe properties. No `position: fixed` or `sticky`, and no `vh`/`vw` units. Do not treat those contextual selectors as too specific.
6. Print / static: include `@page` when `@media print` is present, and do not size pages with viewport units.
7. Keep stylelint disable comments rare, scoped, and explained.

## Review

After the gate, read [../../review-policy.json](../../review-policy.json). One reviewer by default. Dispatch css-implementer or css-reviewer only when the session authorizes it.
