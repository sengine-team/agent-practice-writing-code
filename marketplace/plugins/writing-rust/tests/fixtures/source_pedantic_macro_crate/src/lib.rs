macro_rules! quiet_widen {
    ($name:ident) => {
        #[allow(clippy::pedantic)]
        pub fn $name(value: u8) -> u32 {
            value as u32
        }
    };
}

quiet_widen!(widen);
