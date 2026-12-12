---
name: writing-html
description: Use when writing or editing HTML5, XHTML5, or EPUB markup; fixing well-formedness, accessibility, duplicate IDs, missing alt/lang/title, unclosed tags, or inline on*/javascript: sinks. Excludes CSS, JavaScript application code, and Markdown.
---

# Writing HTML

Cover both HTML5 and strict XHTML5/EPUB. HTML5 may omit some end tags. XHTML5 and
EPUB content documents must be XML well-formed: lowercase tags, quoted attributes,
and a closing tag for every element. EPUB files use the XHTML namespace.

## Markup rules

- The root `html` element has `lang`. XHTML also accepts `xml:lang`.
- The document has a non-empty `title`.
- Every `img` has `alt`. Use `alt=""` only for decorative images.
- `id` values are unique in the document.
- Do not use inline `on*` handlers or `javascript:` URLs.
- XHTML: `xmllint --noout` must pass. Unclosed or overlapping tags fail.

## Resolve the project gate

Run `bash resolve_gate.sh <root>` from this skill directory to print the gate
without executing project code. `--run <root> [file ...]` is the read-only
backstop: `html_fast_check.py`, then `html-validate`, `xmllint` for `.xhtml`,
`ast-grep`, and `lychee --offline --include-fragments` when those tools exist.
Missing optional tools are reported and skipped. Missing `xmllint` with `.xhtml`
files is incomplete. `--full` runs the same backstop.

**DONE = the resolved project gate plus relevant scoped tests.**
Exit 0 means requested checks passed, exit 1 means findings, and exit 2 means
missing tools or incomplete checks. Hooks are advisory and never establish DONE;
hook silence is unknown. Do not install tools without existing task authorization.

The PostToolUse hook runs `html_fast_check.py` and, for `.xhtml`, `xmllint`. It
must stay under 100ms. The fast checker itself must stay under 40ms.

When agent dispatch is authorized by the session, use html-implementer or
html-reviewer as appropriate. Installation does not grant dispatch authorization.
Apply [../../review-policy.json](../../review-policy.json): one reviewer by default,
at most two unasked under its stated conditions. Report unrun review as incomplete.
