---
name: writing-html
description: Use when writing or editing HTML5, XHTML5, EPUB, or static documentation markup; fixing well-formedness, accessibility, duplicate IDs, missing alt/lang/title, unclosed tags, or inline on*/javascript: sinks. Excludes CSS, JavaScript application code, and Markdown.
---

# Writing HTML

Three markup profiles compete. Use the project's profile. Do not rewrite one
standard into another.

## Profiles

`web-html5` is ordinary web HTML5. Unclosed void tags such as `<br>` and
`<img src="cover.png" alt="Cover">` are valid. Custom elements and web
components are valid. Application script is allowed. Inline `on*` handlers
and `javascript:` URLs are still XSS sinks.

`epub-xhtml5-se` is Standard Ebooks and EPUB3 XHTML5. Content documents are
XML. They declare `xmlns="http://www.w3.org/1999/xhtml"` and, when they use
EPUB semantics, `xmlns:epub="http://www.idpf.org/2007/ops"` plus `epub:type`.
Void tags are self-closed: `<br/>`, `<hr/>`, `<img ... />`. Markup stays
semantic and contextual. Utility-class stacks, custom elements, and script
do not belong here. `xml:lang` is enough for the language.

`static-docs` is static documentation HTML. HTML5 serialization is valid, so
unclosed void tags are allowed. Pages stay semantic. Utility-class stacks,
custom elements, and script do not belong here.

Shared checks for every profile: unique `id` values, `img` `alt`, a language
on `html`, a non-empty `title`, and no inline `on*` handlers or `javascript:`
URLs.

## Choose the profile

An explicit `--profile` wins. Next is the nearest `html-conventions.toml`
with `[html] profile = "web-html5"`, `"epub-xhtml5-se"`, or `"static-docs"`.
Aliases `web`, `html5`, `epub`, `se`, `xhtml`, `xhtml5`, `static`, and `docs`
map to those names.

With no config, auto-detect `epub-xhtml5-se` from a `.xhtml` suffix, an EPUB
namespace or `epub:type`, a nearby `se.css`, or a path part `epub`,
`standard-ebooks`, or `standardebooks`. Auto-detect `static-docs` from a path
part `static-docs` or `documentation`. Otherwise use `web-html5`.

The gate prints the chosen profile. `html-validate` runs for `web-html5` and
`static-docs`. It is skipped for `epub-xhtml5-se`, because that validator
fights XML namespaces and EPUB attributes. `xmllint --noout` runs for `.xhtml`
and for other XML documents in the EPUB profile.

## Resolve the project gate

Run `bash resolve_gate.sh <root>` from this skill directory to print the gate
without executing project code. `--run <root> [file ...]` is the read-only
backstop: `html_fast_check.py`, then `html-validate` when the profile uses it,
`xmllint` for XML documents, `ast-grep`, and
`lychee --offline --include-fragments` when those tools exist.
Missing optional tools are reported and skipped. Missing `xmllint` with XML
files is incomplete. `--full` runs the same backstop. `--profile NAME` forces
a profile for that run.

**DONE = the resolved project gate plus relevant scoped tests.**
Exit 0 means requested checks passed, exit 1 means findings, and exit 2 means
missing tools or incomplete checks. Hooks are advisory and never establish DONE;
hook silence is unknown. Do not install tools without existing task authorization.

The PostToolUse hook runs `html_fast_check.py` with the same profile detection
and, for XML documents, `xmllint`. It must stay under 100ms. The fast checker
itself must stay under 40ms.

When agent dispatch is authorized by the session, use html-implementer or
html-reviewer as appropriate. Installation does not grant dispatch authorization.
Apply [../../review-policy.json](../../review-policy.json): one reviewer by default,
at most two unasked under its stated conditions. Report unrun review as incomplete.
