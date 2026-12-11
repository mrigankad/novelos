//! Native window look. Windows 11 gets Mica and macOS gets the sidebar material, both through
//! Tauri's built-in window effects. Everything else (and Windows 10) keeps a solid window.
//!
//! The effect needs a transparent window, so the page is told which effect is live through
//! `window.__NOVELOS_EFFECT__` (set before any page script runs) and paints its own backgrounds
//! accordingly.

use tauri::webview::WebviewWindowBuilder;
use tauri::window::{Effect, EffectState, EffectsBuilder};
use tauri::Runtime;

/// The effect to request on this machine, as the name the page sees. None means solid.
pub fn active_effect() -> Option<(&'static str, Effect)> {
    #[cfg(target_os = "macos")]
    {
        return Some(("sidebar", Effect::Sidebar));
    }
    #[cfg(target_os = "windows")]
    {
        if windows_11() {
            return Some(("mica", Effect::Mica));
        }
        return None;
    }
    #[allow(unreachable_code)]
    None
}

/// Apply the effect (and the transparency it needs) to the main window builder.
pub fn apply<'a, R: Runtime, M: tauri::Manager<R>>(
    builder: WebviewWindowBuilder<'a, R, M>,
) -> WebviewWindowBuilder<'a, R, M> {
    match active_effect() {
        Some((name, effect)) => builder
            .transparent(true)
            .effects(EffectsBuilder::new().effect(effect).state(EffectState::FollowsWindowActiveState).build())
            .initialization_script(format!("window.__NOVELOS_EFFECT__ = \"{name}\";")),
        None => builder.initialization_script("window.__NOVELOS_EFFECT__ = \"none\";"),
    }
}

/// Windows 11 starts at build 22000. Read the build number from the registry, hidden console.
#[cfg(target_os = "windows")]
fn windows_11() -> bool {
    use std::os::windows::process::CommandExt;
    const CREATE_NO_WINDOW: u32 = 0x0800_0000;
    let out = std::process::Command::new("reg")
        .args([
            "query",
            r"HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion",
            "/v",
            "CurrentBuildNumber",
        ])
        .creation_flags(CREATE_NO_WINDOW)
        .output();
    let Ok(out) = out else { return false };
    String::from_utf8_lossy(&out.stdout)
        .lines()
        .filter_map(|line| line.split_whitespace().last())
        .filter_map(|v| v.parse::<u32>().ok())
        .any(|build| build >= 22000)
}
