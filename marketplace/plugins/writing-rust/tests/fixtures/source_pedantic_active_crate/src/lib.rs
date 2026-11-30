#![deny(clippy::pedantic)]

#[must_use]
pub fn add(left: u32, right: u32) -> u32 {
    left + right
}

pub mod inner {
    #![warn(clippy::pedantic)]

    #[must_use]
    pub fn double(value: u32) -> u32 {
        value * 2
    }
}
