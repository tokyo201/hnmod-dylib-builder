# Horizon Native Mod to iOS Dylib Builder (`hnmod-dylib-builder`)

Automated build workflow and public pipeline to convert **Horizon Native Mods** (`.hnmod`) into iOS `arm64` dynamic libraries (`.dylib`) ready for Just-In-Time (JIT) dynamic loading in Metallic Horizon Rust.

---

## 🚀 How It Works

1. **Input:** Standard `.hnmod` packages containing `horizon-native.json`, `horizon-mixin.toml`, and Rust mixin sources.
2. **Pipeline:** Automated GitHub Actions (running on Apple Silicon macOS) extracts mod metadata, constructs a native `cdylib` crate targeting `aarch64-apple-ios`, configures `__attribute__((constructor))` dyld entry points, compiles, and ad-hoc signs the `.dylib`.
3. **Output:** Standalone iOS `.dylib` libraries ready to be placed directly into Metallic Launcher.

---

## ⚙️ Architecture & Dynamic Loading

Each generated `.dylib` contains:
- **Target Architecture:** `aarch64-apple-ios` (iOS 15.0+ 64-bit ARM).
- **Constructor Hook:** Uses Mach-O `__DATA,__mod_init_func` and `__attribute__((constructor))` so that upon `dlopen()` in Horizon Rust, the mod registers its hooks and state automatically without requiring manual symbol lookups.
- **Codesigning:** Ad-hoc signed (`codesign -s - --force`) for compatibility with sideloaded and LiveContainer iOS sandboxes.
