//! То немногое из dayzmake-core, без чего не собирается odol.rs.
use std::fmt::Display;
use std::io::Error;

#[macro_export]
macro_rules! error {
    ($($arg:tt)*) => (
        std::io::Error::new(std::io::ErrorKind::Other, format!($($arg)*))
    )
}

pub mod error {
    use super::*;

    pub trait ErrorExt<T> {
        fn prepend_error<M: AsRef<[u8]> + Display>(self, msg: M) -> Result<T, Error>;
    }
    impl<T> ErrorExt<T> for Result<T, Error> {
        fn prepend_error<M: AsRef<[u8]> + Display>(self, msg: M) -> Result<T, Error> {
            self.map_err(|e| crate::error!("{}\n{}", msg, e))
        }
    }
}

pub mod rvmat {
    #[derive(Clone, Copy, Debug, PartialEq)]
    pub struct UvTransform {
        pub aside: [f32; 3],
        pub up: [f32; 3],
        pub dir: [f32; 3],
        pub pos: [f32; 3],
    }
    impl Eq for UvTransform {}
    impl Default for UvTransform {
        fn default() -> Self {
            Self::IDENTITY
        }
    }
    impl UvTransform {
        pub const IDENTITY: UvTransform =
            UvTransform { aside: [1.0, 0.0, 0.0], up: [0.0, 1.0, 0.0], dir: [0.0, 0.0, 1.0], pos: [0.0, 0.0, 0.0] };
        pub fn new(aside: [f32; 3], up: [f32; 3], dir: [f32; 3], pos: [f32; 3]) -> Self {
            UvTransform { aside, up, dir, pos }
        }
    }
}

pub mod p3d {
    pub fn resolution_name(resolution: f32) -> String {
        if resolution < 1.0e3 { format!("Resolution {resolution}") } else { format!("{resolution:e}") }
    }
}
