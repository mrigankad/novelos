fn main() {
    // The target triple is needed at runtime to locate the dev-mode sidecar
    // (binaries/novel-os-engine-<triple>). Cargo only exposes it to build scripts.
    let target = std::env::var("TARGET").unwrap_or_default();
    println!("cargo:rustc-env=NOVELOS_TARGET={target}");
    tauri_build::build()
}
