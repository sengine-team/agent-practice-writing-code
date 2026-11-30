//! Every occurrence of the attribute text below is a comment or a string literal, never an
//! attribute: `#![allow(clippy::pedantic)]`.

// #![allow(clippy::pedantic)]

/* outer /* nested #![allow(clippy::pedantic)] */ still a comment */

/// A doc comment mentioning `#![allow(clippy::pedantic)]`.
#[must_use]
pub fn add(left: u32, right: u32) -> u32 {
    left + right
}

pub const QUOTED: &str = "#![allow(clippy::pedantic)]";
pub const RAW: &str = r"#![allow(warnings)] #![expect(clippy::pedantic)]";
