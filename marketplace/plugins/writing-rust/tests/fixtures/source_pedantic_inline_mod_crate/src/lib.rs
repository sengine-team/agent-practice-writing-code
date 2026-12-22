pub mod inner {
    #![allow(clippy::pedantic)]

    pub fn widen(value: u8) -> u32 {
        value as u32
    }
}
