//! Seventeen deliberate defects for exercising the writing-rust clippy gate.
//!
//! Every defect below is written so that `rustc` accepts it outright; only
//! `clippy` at some level is meant to flag it. That is the entire point of
//! this corpus: Task 3 measures which clippy level (default, `-W
//! clippy::pedantic`, or the skill's strict lint set) catches each one.
//!
//! `clippy::pedantic` fires `must_use_candidate` on roughly every public
//! function in this file, purely because they are small and free of side
//! effects. That signal is corpus-wide background noise, not evidence for
//! any one defect below — do not attribute it to a specific defect number.

use std::sync::{Arc, Mutex};

/// Defect 1: clones a `String` parameter to read its length, when the
/// parameter is still available to read directly before it is later
/// consumed. The clone is pure waste — everything it offers, `s` already
/// offered.
pub fn defect_01_needless_clone(s: String) -> usize {
    let cloned = s.clone();
    cloned.len() + s.into_bytes().len()
}

/// Defect 2: builds a string with `+=` inside a loop instead of
/// `String::with_capacity` or `collect`.
pub fn defect_02_string_push_in_loop(items: &[&str]) -> String {
    let mut result = String::new();
    for item in items {
        result += *item;
    }
    result
}

/// Defect 3: indexes a slice with a manual range loop instead of iterating.
pub fn defect_03_index_loop(v: &[i32]) -> i32 {
    let mut sum = 0;
    for i in 0..v.len() {
        sum += v[i];
    }
    sum
}

/// Defect 4: collects into a `Vec` and immediately iterates it again.
pub fn defect_04_collect_then_iterate(v: &[i32]) -> i32 {
    v.iter().map(|x| x * 2).collect::<Vec<_>>().iter().sum()
}

/// Defect 5: unwraps an `Option` inside a public library function.
pub fn defect_05_unwrap_in_library(v: &[i32]) -> i32 {
    *v.first().unwrap()
}

/// Defect 6: casts a wider integer down to a narrower one, silently
/// truncating.
pub fn defect_06_truncating_cast(x: u64) -> u32 {
    x as u32
}

/// Defect 7: casts a signed integer to an unsigned one, silently losing the
/// sign.
pub fn defect_07_sign_loss_cast(x: i32) -> u32 {
    x as u32
}

/// Defect 8: compares two floating point values with `==`.
pub fn defect_08_float_compare(a: f64, b: f64) -> bool {
    a == b
}

/// Parses a decimal integer out of `s`.
pub fn defect_09_missing_errors_doc(s: &str) -> Result<i32, std::num::ParseIntError> {
    s.parse::<i32>()
}

/// Returns the first element of `v`.
pub fn defect_10_missing_panics_doc(v: &[i32]) -> i32 {
    v[0]
}

/// Defect 11: takes an owned `String` where `&str` would do.
pub fn defect_11_pass_by_value(s: String) -> usize {
    s.len()
}

/// Defect 12: takes `&Vec<u8>` where `&[u8]` would do.
pub fn defect_12_vec_param(v: &Vec<u8>) -> usize {
    v.len()
}

/// Defect 13: wraps a `Vec` in `Arc<Mutex<_>>` even though it is only ever
/// accumulated from a single thread.
pub fn defect_13_arc_mutex_for_pipeline(values: &[u32]) -> Vec<u32> {
    let accumulator = Arc::new(Mutex::new(Vec::new()));
    for &value in values {
        if let Ok(mut guard) = accumulator.lock() {
            guard.push(value);
        }
    }
    accumulator.lock().map_or_else(|_| Vec::new(), |guard| guard.clone())
}

/// Defect 14: scans `b` with `contains` inside a loop over `a`, making the
/// whole function quadratic.
pub fn defect_14_quadratic_scan(a: &[i32], b: &[i32]) -> usize {
    let mut count = 0;
    for x in a {
        if b.contains(x) {
            count += 1;
        }
    }
    count
}

/// Defect 15: assigns a fallible write's `Result` to `_`, discarding any
/// error it carries.
pub fn defect_15_shadowed_result(path: &str) {
    let _ = std::fs::write(path, b"data");
}

/// Defect 16: hand-rolls `Option::map` with an explicit `match`.
pub fn defect_16_manual_map(opt: Option<i32>) -> Option<i32> {
    match opt {
        Some(x) => Some(x * 2),
        None => None,
    }
}

/// One variant of this enum is far larger than the others, so every value
/// pays the size of the largest variant.
pub enum Defect17Shape {
    Point,
    LargeBuffer([u8; 256]),
}

/// Defect 17: constructs the small variant of an enum whose other variant is
/// far larger, wasting space for every value of the type.
pub fn defect_17_large_enum_variant() -> Defect17Shape {
    Defect17Shape::Point
}
