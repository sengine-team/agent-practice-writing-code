---
kind: reference
status: active
created: 2026-08-21
last_verified: 2026-12-01
---

# What each clippy level catches in the writing-rust defect corpus

## Agent Index

- **Kind:** reference
- **Status:** active
- **Read when:** deciding what goes in `strict-lints.toml`'s allow list, deciding what belongs in
  `rust-antipatterns.md`, citing a claim about what clippy default, pedantic, or nursery catches
  in this corpus, or citing a claim about what `avoid-breaking-exported-api` silences on a public
  item.
- **Search terms:** clippy levels, clippy default, clippy pedantic, clippy nursery,
  expected-lints.json, must_use_candidate, missing_const_for_fn, too_long_first_doc_paragraph,
  defect corpus, writing-rust, avoid-breaking-exported-api, wrong_self_convention, vec_box,
  option_option, redundant_allocation, unnecessary_wraps

Pedantic catches 10 of the corpus's 17 defects. Default catches 4 of those 10. Nursery catches
the same 10 pedantic already catches — nothing more. That is the headline finding: in this corpus,
nursery adds no coverage over pedantic, which is direct evidence for the specification's decision
to ship pedantic and leave nursery off.

`rust-antipatterns.md` covers what pedantic does not catch, per the specification, because pedantic
is the level `strict-lints.toml` ships. That is 7 defects, not the 10 pedantic catches subtracted
from 17: 1, 2, 4, 10, 13, 14, 15. An earlier version of this record put defect 8 in that list too;
see "A naming-based false negative in defect 8," below, for why that was wrong and how it was
found.

## Tool versions

- `rustc 1.98.0 (88d9e12ae 2026-08-18)`
- `clippy 0.1.98 (88d9e12ae1 2026-08-18)`
- `rustfmt 1.9.0-stable (88d9e12ae1 2026-08-18)`

Every claim below is only true at these versions. A later clippy release can move a lint between
groups or add a new one.

On 2026-12-01 the corpus results were re-run with `rustc 1.99.1 (58cf8f9c3 2026-10-13)` and
`clippy 0.1.100 (0ef1bc3860 2026-11-09)`. All three levels, run with `cargo clean` between them,
gave the same table and the same raw diagnostics as below. `test_measured_lints.py` passed against
`expected-lints.json`. The `avoid-breaking-exported-api` section was not re-run; its numbers are
still the 0.1.98 measurement.

## Method

Three commands ran against
`marketplace/plugins/writing-rust/tests/fixtures/corpus`, with `cargo clean` between each so a warm
cache could not hide a level's output:

```
cargo clippy --message-format=json -- -D warnings
cargo clean
cargo clippy --message-format=json -- -W clippy::pedantic -D warnings
cargo clean
cargo clippy --message-format=json -- -W clippy::pedantic -W clippy::nursery -D warnings
```

Each run's JSON stream was parsed for `compiler-message` entries carrying a lint `code`. A
diagnostic counts as catching a defect only when its primary span's line number falls inside that
defect's item — its doc comment through its closing brace. `clippy::must_use_candidate` was
excluded before attribution: it fired on 15 of the 17 functions in every run that included
pedantic, purely because the functions are small and side-effect-free. It is corpus-wide noise, not
evidence for any one defect, and no cell in the table below is credited to it.

One item boundary needed a special case. `defect_17_large_enum_variant`'s
`large_enum_variant` lint fires on the `Defect17Shape` enum declaration that precedes the function,
not inside the function body. That enum exists only to give the function something oversized to
construct, so its lines were counted as part of defect 17's item rather than left unattributed.

Two nursery-level lints resolve to a specific function's span but do not count as catching that
function's defect, and this measurement's first pass wrongly credited them before a review caught
the mistake. `too_long_first_doc_paragraph` fires on defect 1's doc comment (about a needless clone)
for being long, not for anything to do with cloning. `missing_const_for_fn` fires on seven
functions that happen to be simple enough to mark `const`, including defect 10, whose named defect
is an undocumented panic. Landing inside an item's span is necessary for attribution but not
sufficient: the lint also has to speak to the defect that function is named for. Neither of these
two does, so both are the same kind of "some warning appeared somewhere in this function" case the
attribution rule excludes, the same reasoning that excludes `must_use_candidate`. Both fire — the
raw counts below include them — but neither is credited as a catch, and defects 1 and 10 are
recorded as caught by no level.

## A naming-based false negative in defect 8

The first version of this measurement recorded defect 8 (float equality) as caught by no clippy
level. That was wrong, and the cause was not a limitation of clippy pedantic — it was the corpus's
own naming.

The corpus originally named the function `defect_08_float_eq`. `clippy::float_cmp`, part of
pedantic, suppresses itself when the enclosing function's name starts or ends with the
underscore-delimited segment `eq` — the lint appears to treat that as a signal that the function is
itself an equality helper. `defect_08_float_eq` ends in exactly that segment, so `float_cmp`
produced no diagnostic on it at any level, even though `float_cmp` fires on the identical
comparison under almost any other name.

This was found while drafting `rust-antipatterns.md`: an independently written function comparing
two floats with `==`, under an ordinary name, tripped `float_cmp` immediately, contradicting this
record. Isolated single- and multi-function crates confirmed the mechanism — `float_eq`, `eq_check`,
`check_eq`, and `values_eq` all suppress the lint; `bar`, `sequence_check`, `eqcheck`, and `checkeq`
do not. A sweep that renamed each of the corpus's other 16 functions to a generic name, one at a
time, and re-ran clippy pedantic after each rename, found no other case: defect 8 was the only
function whose own name changed clippy's output on the corpus.

The corpus's function is now `defect_08_float_compare`. This record's table, raw counts, and
cross-check below all reflect a fresh three-level measurement taken against that name, with
`cargo clean` between each run, exactly as the Method above describes. The general lesson: a
lint's output can depend on the name of the code it is checking, not only the code's shape, so a
corpus built to measure lint coverage has to treat its own identifiers as part of what it is
testing, not as neutral labels.

## Results

"Caught by" is cumulative: the pedantic run enables default lints too, and the nursery run enables
both. `Level` in the last two columns records the *lowest* level whose run produced that lint on
that defect's span, which is why defects 3, 12, 16, and 17 are marked `default` even though they
also appear in the cross-check below, which was pedantic-only.

| # | Defect | Default | Pedantic | Nursery | Level | Lint |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | needless_clone | no | no | no | — | — |
| 2 | string_push_in_loop | no | no | no | — | — |
| 3 | index_loop | yes | yes | yes | default | `clippy::needless_range_loop` |
| 4 | collect_then_iterate | no | no | no | — | — |
| 5 | unwrap_in_library | no | yes | yes | pedantic | `clippy::missing_panics_doc` |
| 6 | truncating_cast | no | yes | yes | pedantic | `clippy::cast_possible_truncation` |
| 7 | sign_loss_cast | no | yes | yes | pedantic | `clippy::cast_sign_loss` |
| 8 | float_compare | no | yes | yes | pedantic | `clippy::float_cmp` |
| 9 | missing_errors_doc | no | yes | yes | pedantic | `clippy::missing_errors_doc` |
| 10 | missing_panics_doc | no | no | no | — | — |
| 11 | pass_by_value | no | yes | yes | pedantic | `clippy::needless_pass_by_value` |
| 12 | vec_param | yes | yes | yes | default | `clippy::ptr_arg` |
| 13 | arc_mutex_for_pipeline | no | no | no | — | — |
| 14 | quadratic_scan | no | no | no | — | — |
| 15 | shadowed_result | no | no | no | — | — |
| 16 | manual_map | yes | yes | yes | default | `clippy::manual_map` |
| 17 | large_enum_variant | yes | yes | yes | default | `clippy::large_enum_variant` |

Raw diagnostic counts, excluding `must_use_candidate` (which fired 15 times in every run that
included pedantic): the default run produced 4 diagnostics, one per caught defect. The pedantic run
produced 10: the same 4 plus 6 new ones (defects 5, 6, 7, 8, 9, 11). The nursery run physically
produced 19 diagnostics: the pedantic 10, plus `too_long_first_doc_paragraph` on defect 1 and
`missing_const_for_fn` on defect 10 (both excluded from attribution, per Method above), plus
`missing_const_for_fn` firing a second time on six defects already caught by an earlier level (5, 6,
7, 12, 16, 17), plus `option_if_let_else` firing a second time on defect 16. None of those extra
nursery diagnostics attributes to a defect pedantic did not already catch. Including the excluded
`must_use_candidate` fires, the raw totals `cargo` itself reported were 4, 25, and 34.

Default catches 4 of 17: defects 3, 12, 16, 17. Pedantic catches 10 of 17, adding defects 5, 6, 7,
8, 9, and 11 on top of default's 4. Nursery also catches 10 of 17 — the identical set pedantic
catches. It adds nothing.

Pedantic catches nothing for defects 1, 2, 4, 10, 13, 14, and 15 — a needless clone with no
structural reason for it, needless string concatenation in a loop, collect then immediately
re-iterate, an undocumented panic on out-of-range indexing, `Arc<Mutex<_>>` for single-threaded
accumulation, a quadratic scan, and a discarded `Result`. Because nursery catches nothing pedantic
does not already catch, this same seven-defect set is also what nothing catches at any measured
level. It is the contents of `rust-antipatterns.md`, per the specification's definition of that
document as covering what pedantic — the level `strict-lints.toml` ships — does not catch.

## Cross-check against the prior pedantic measurement

A prior independent measurement of the pedantic level reported this mapping:
`needless_range_loop→03, missing_panics_doc→05, cast_possible_truncation→06, cast_sign_loss→07,
missing_errors_doc→09, needless_pass_by_value→11, ptr_arg→12, manual_map→16,
large_enum_variant→17`, with no pedantic signal for defects 01, 02, 04, 08, 10, 13, 14, 15.

Before the fix described in "A naming-based false negative in defect 8," above, this measurement
agreed with the prior one on every point, including defect 8: both found no pedantic signal for it.
That agreement was not independent confirmation — it was the same naming artifact affecting both
measurements, since the prior measurement also ran against the corpus's original
`defect_08_float_eq` function name. Once the function was renamed and re-measured, this record no
longer agrees on that one point: it now finds `clippy::float_cmp` catching defect 8 at the pedantic
level, which the prior measurement could not have observed against the original name.

Every other point still agrees: the same nine other defect numbers, the same nine other lint
names, and the same seven silent defects at the pedantic level, defect 10 included — this
measurement's nursery run does not change that, once `missing_const_for_fn` is correctly excluded
as incidental rather than credited (see Method above). The only refinement beyond the defect-8
correction is which of those defects first fire at the *default* level rather than needing
pedantic: defects 3, 12, 16, and 17 already fire under plain `cargo clippy -D warnings`, so they
are recorded as `level: "default"` here rather than `"pedantic"`. The prior measurement did not
distinguish default from pedantic because it ran pedantic only, so this is not a disagreement — it
is additional resolution this measurement's default-level run supplies.

## `avoid-breaking-exported-api`: what it silences in this table, unrelated to the corpus above

Everything above this section measures the defect corpus. This section measures something
different and independent: how many of the lints `strict-lints.toml` enables go quiet on a
crate's public items because of a separate clippy default, `avoid-breaking-exported-api`. It
uses the same pinned toolchain (see "Tool versions," above) but no corpus fixture; it is recorded
here, rather than in a new file, because this file is the plugin's evidence base for what the
shipped table catches, and this is a claim of exactly that shape. `rust-api.md`'s naming section
cites this record for the mechanism and the worked example; `strict-lints.toml`'s header comment
and `SKILL.md`'s "Behavior (judgment)" section both point here for the full list.

### What the key does and its documented scope

Clippy's own bundled `lint_configuration.html` (installed alongside the pinned toolchain via
`rustup component add clippy`, at
`$(rustc --print sysroot)/share/doc/rust/html/clippy/lint_configuration.html`) documents
`avoid-breaking-exported-api` as: "Suppress lints whenever the suggested change would cause
breakage for other crates." Its default value is `true`. That same page lists 19 lints as
"Affected": `box_collection`, `enum_variant_names`, `large_types_passed_by_value`, `linkedlist`,
`needless_pass_by_ref_mut`, `option_option`, `owned_cow`, `rc_buffer`, `rc_mutex`,
`redundant_allocation`, `ref_option`, `single_call_fn`, `trivially_copy_pass_by_ref`,
`unnecessary_box_returns`, `unnecessary_wraps`, `unused_self`, `upper_case_acronyms`, `vec_box`,
`wrong_self_convention`.

### Method

Each of the 19 was built as a real `pub` item in a scratch crate carrying `strict-lints.toml`'s
`[lints.clippy]` table pasted verbatim into its manifest, then checked with exactly the gate this
plugin ships and nothing else: `cargo clippy --manifest-path ... -- -D warnings`. Every
type-shape trigger (a type nested the wrong way, like `Box<Vec<T>>` or `Box<Rc<T>>`) was written
as a struct field rather than a function parameter, so an unrelated lint that only applies to
unused parameters or locals (`boxed_local`, `unused_variables`) could never confound the read.
Every behavioral trigger (a self-parameter shape, an always-`Some` return, an unused `&self`) was
written with a real, reachable function body for the same reason. Each of the 19 was run three
ways: once under the shipped gate with no `clippy.toml` present (the default,
`avoid-breaking-exported-api = true`); once under the shipped gate with a `clippy.toml` next to
the crate's `Cargo.toml` setting the key `false`; and once under `-W clippy::pedantic` alone
(clippy.toml still absent) with a private copy of the same trigger, to establish whether a lint
that stayed silent in the first two runs was silenced by this key or simply not enabled by
`strict-lints.toml`'s `pedantic = { level = "warn" }` at all, independent of visibility.

### Results

15 of the 19 are real, live lints in the shipped table, silenced today on a `pub` item by the
default `avoid-breaking-exported-api = true`, and restored the moment a `clippy.toml` sets it
`false`: `box_collection`, `enum_variant_names`, `large_types_passed_by_value`, `linkedlist`,
`option_option`, `owned_cow`, `redundant_allocation`, `ref_option`, `trivially_copy_pass_by_ref`,
`unnecessary_box_returns`, `unnecessary_wraps`, `unused_self`, `upper_case_acronyms`, `vec_box`,
`wrong_self_convention`. A single combined scratch crate carrying one `pub` trigger per lint, for
the 13 of these found on the first pass, went from 0 diagnostics (default) to 14 diagnostics
spanning exactly those 13 lint IDs the moment the `clippy.toml` line was added and nothing else
changed (`trivially_copy_pass_by_ref` fired twice, on two different functions, accounting for the
14th). `owned_cow` and `unnecessary_box_returns` were not part of that combined crate; see "A
second naming-based false negative," below, for how they were found afterward and confirmed
separately rather than by rerunning the combined crate.

Seven of the 15 — `box_collection` (`perf`), `enum_variant_names` (`style`), `owned_cow` (`style`),
`redundant_allocation` (`perf`), `upper_case_acronyms` (`style`), `vec_box` (`complexity`), and
`wrong_self_convention` (`style`) — are default-warn lints in one of clippy's default-enabled
groups, so they are already part of `-D warnings` with no mention of `pedantic` required; the
other 8 are `pedantic`-group, already enabled by this table's `pedantic = { level = "warn" }`.
Either way, all 15 are live in `strict-lints.toml` today — just silenced on public items.

The remaining 4 of the 19 are unaffected in practice, because `strict-lints.toml` does not enable
them at all, independent of `avoid-breaking-exported-api`: `needless_pass_by_ref_mut`,
`rc_buffer`, `rc_mutex`, `single_call_fn`. Each stayed silent under plain `-W clippy::pedantic` on
a private copy of its trigger, with `avoid-breaking-exported-api = false` already in effect and a
real diagnostic-worthy pattern present — proving the key was not what silenced them — and each was
separately confirmed to exist and fire when named explicitly with `-D clippy::<name>`. They are
real lints this plugin simply does not turn on; making them fire on a public item is a different,
unasked question about extending `strict-lints.toml`'s coverage, not about this key.

| Lint | In shipped table? | Silenced on `pub` by the default? |
| --- | --- | --- |
| `box_collection` | yes (perf, default-warn) | yes |
| `enum_variant_names` | yes (style, default-warn) | yes |
| `large_types_passed_by_value` | yes (pedantic) | yes |
| `linkedlist` | yes (pedantic) | yes |
| `option_option` | yes (pedantic) | yes |
| `owned_cow` | yes (style, default-warn) | yes |
| `redundant_allocation` | yes (perf, default-warn) | yes |
| `ref_option` | yes (pedantic) | yes |
| `trivially_copy_pass_by_ref` | yes (pedantic) | yes |
| `unnecessary_box_returns` | yes (pedantic) | yes |
| `unnecessary_wraps` | yes (pedantic) | yes |
| `unused_self` | yes (pedantic) | yes |
| `upper_case_acronyms` | yes (style, default-warn) | yes |
| `vec_box` | yes (complexity, default-warn) | yes |
| `wrong_self_convention` | yes (style, default-warn) | yes |
| `needless_pass_by_ref_mut` | no | n/a |
| `rc_buffer` | no | n/a |
| `rc_mutex` | no | n/a |
| `single_call_fn` | no | n/a |

### A second naming-based false negative: `owned_cow` and `unnecessary_box_returns`

The results above originally recorded `owned_cow` and `unnecessary_box_returns` in the "not
enabled at all" set, alongside the 4 lints that genuinely are absent from this table. That was
wrong, for the same class of reason as defect 8's false negative, above: the trigger, not the
lint, was the problem.

The `owned_cow` trigger was a `Cow<'_, str>` field — already the fixed form the lint recommends,
so it can never fire regardless of level or visibility. A `Cow<'static, String>` field, the
actually-owned shape the lint exists to catch, does fire: as a private field, under this table,
with no `clippy.toml` at all (confirming it is default-warn, not pedantic-gated); and, made
`pub`, it is silenced by the default `avoid-breaking-exported-api = true` and restored by setting
the key `false`, exactly like the other 14.

The `unnecessary_box_returns` trigger was a function named `boxed_return`. `unnecessary_box_returns`
silences itself when the function's own name contains the substring "box" — the same mechanism
"A naming-based false negative in defect 8," above, describes for `float_cmp` and the segment
`eq`. A same-shaped function named `make_payload` fires immediately under `-W clippy::pedantic`
alone, confirming the lint is pedantic-group and genuinely enabled by this table; made `pub`, it
too is silenced by the default and restored by setting the key `false`. The lesson repeats: a
lint's output can depend on the name of the code it is checking, and a measurement built to prove
a lint silent has to rule out its own trigger's name before it rules out the lint.

This record does not take a position on whether a project should set
`avoid-breaking-exported-api = false`. `rust-api.md` states the tradeoff: on while an API is
still moving, coverage is free; on a crate deliberately holding its public surface stable after
1.0, the same coverage becomes noise recommending changes nobody intends to make. This file
records only what is silenced and what restores it.

## What this feeds

`expected-lints.json` in the same corpus directory encodes the `Level` and `Lint` columns above,
keyed by defect number, with `null` for the seven defects pedantic does not catch (1, 2, 4, 10, 13,
14, 15). `test_measured_lints.py` pins the pedantic-and-below subset of that file against a live
clippy run, and a second test pins the nursery-level measurement the same way, so a future clippy
release that stops catching one of these defects — or starts catching a defect the record says
nursery does not catch — fails a test instead of leaving a stale doc uncorrected. Task 14's
`strict-lints.toml` allow list and Task 18's `rust-antipatterns.md` both cite this file rather than
restating the numbers.
