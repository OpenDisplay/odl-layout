//! Links the unwinder statically into the module on Linux with musl.
//!
//! There Rust's standard library asks for `-lgcc_s`, and Maturin would then copy GCC's library into
//! the wheel. This puts a linker script with that name first in the search path. It points to LLVM's
//! libunwind, which comes with Rust's musl targets and has the same functions.

use std::env;
use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;

fn main() {
    println!("cargo::rerun-if-changed=rust/build.rs");
    if env::var("CARGO_CFG_TARGET_ENV").as_deref() != Ok("musl") {
        return;
    }

    let output = Command::new(env::var_os("RUSTC").unwrap())
        .args(["--print=target-libdir", "--target"])
        .arg(env::var_os("TARGET").unwrap())
        .output()
        .unwrap();
    let library_directory = String::from_utf8(output.stdout).unwrap();
    let unwinder = Path::new(library_directory.trim()).join("self-contained/libunwind.a");
    if !unwinder.is_file() {
        // A Rust from a Linux distribution. It links the distribution's own library.
        return;
    }

    let directory = PathBuf::from(env::var_os("OUT_DIR").unwrap());
    let script = format!("INPUT(\"{}\")\n", unwinder.display());
    fs::write(directory.join("libgcc_s.so"), script).unwrap();
    println!("cargo::rustc-link-search=native={}", directory.display());
}
