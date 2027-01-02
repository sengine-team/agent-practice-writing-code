# Writing Rust: Deterministic Baselines, Suppression Examples, and Judgment Rules

## Deterministic baselines shipped beside this skill

- **`strict-lints.toml`** (`Cargo.toml` `[lints.clippy]`): enables `pedantic` plus restriction lints `undocumented_unsafe_blocks`, `unwrap_used`, `indexing_slicing`, `let_underscore_must_use`, `allow_attributes`, and `allow_attributes_without_reason` (allowing only `must_use_candidate`, recorded as corpus-wide noise in `docs/measurements/2026-08-21-clippy-levels.md`).
- **`clippy.toml`** (crate root): configures test exemptions (`allow-unwrap-in-tests`, `allow-indexing-slicing-in-tests`), `await-holding-invalid-types` (`tracing::span::Entered`, `tracing::span::EnteredSpan`), and `disallowed-methods` (`tokio::sync::mpsc::unbounded_channel`, timeout-less `reqwest` helpers, `std::process::exit`). `clippy.toml` sets thresholds and disallowed items; it cannot express lint levels.
- **`ast-grep/sgconfig.yml`**: structural AST rules for patterns clippy misses (`collect::<Vec<_>>().iter()`, blocking `thread::sleep`/`std::fs` in async, `read_exact`/`write_all` in `select!`, detached `tokio::spawn`, loop `s = s + &...`, `span.enter()` across `.await`). Run `ast-grep scan -c ast-grep/sgconfig.yml <path>`.

## Suppression examples

```rust
// illustrative
fn narrow(x: u64) -> Result<u32, std::num::TryFromIntError> {
    x.try_into()
}

fn widen(x: u8) -> u32 {
    x.into()
}

fn to_index(x: f64) -> Option<usize> {
    #[expect(clippy::cast_precision_loss, reason = "rounding usize::MAX only widens the checked upper bound slightly")]
    let upper_bound = usize::MAX as f64;
    if x.is_finite() && x >= 0.0 && x <= upper_bound {
        #[expect(clippy::cast_sign_loss, clippy::cast_possible_truncation, reason = "range check guarantees 0.0 <= x <= upper_bound")]
        let idx = x as usize;
        Some(idx)
    } else {
        None
    }
}
```

```rust
// illustrative
unsafe fn read_at(ptr: *const u8, len: usize) -> &'static [u8] {
    // SAFETY: caller guarantees `ptr` is valid for `len` bytes and lives for 'static.
    unsafe { std::slice::from_raw_parts(ptr, len) }
}
```

## Judgment rules not caught by clippy or ast-grep

Measured against this plugin's 17-defect corpus (`docs/measurements/2026-08-21-clippy-levels.md`, source repository only), clippy pedantic alone catches 10 of 17 defects and nursery adds nothing. `strict-lints.toml` and `ast-grep/sgconfig.yml` enforce the deterministic subset. Review by hand for the remaining judgment calls:

1. An unexamined `.clone()` with no structural reason behind it.
2. Unsigned subtraction (`a - b` on `u32`/etc.) that panics in debug and wraps in release when the subtrahend is not provably smaller — use `checked_sub`, `saturating_sub`, or `wrapping_sub`.
3. `Arc<Mutex<T>>` around single-threaded work where an owned value threaded through calls suffices.
4. A quadratic scan (`.contains()` on a slice inside a loop) where a `HashSet`/`HashMap` or sorted binary search turns it linear or log-linear.
5. Loop string building with `+=` without upfront capacity (`String::with_capacity` or iterator `collect()`).
6. Float equality (`==`) inside a function whose name starts or ends with `eq`: pedantic's `float_cmp` catches float `==` everywhere else, but silences itself on `eq`-named helpers.
7. Public-API lints silenced by clippy's default `avoid-breaking-exported-api = true` (15 lints in `strict-lints.toml`, including `wrong_self_convention`, `vec_box`, `option_option`, `redundant_allocation`, `unnecessary_wraps`). Set `avoid-breaking-exported-api = false` in `clippy.toml` on pre-1.0 or internal crates (`../rust-api.md`).

For worked examples, see `../rust-antipatterns.md`.
