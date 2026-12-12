//! Native application menu. Item ids are the event names the UI receives on
//! `novelos:menu` (payload: the id string). See desktop/README.md.

use tauri::menu::{Menu, MenuItem, PredefinedMenuItem, Submenu};
use tauri::{AppHandle, Emitter, Manager, Runtime};
use tauri_plugin_dialog::{DialogExt, MessageDialogKind};
use tauri_plugin_opener::OpenerExt;

use crate::{lock, AppState, MAIN_LABEL};

pub const EVENT_MENU: &str = "novelos:menu";
/// Placeholder; point at the published docs before release.
pub const DOCS_URL: &str = "https://github.com/mrigankad/novelos#readme";

pub fn build<R: Runtime>(app: &AppHandle<R>) -> tauri::Result<Menu<R>> {
    let file = Submenu::with_items(
        app,
        "File",
        true,
        &[
            &MenuItem::with_id(app, "file.new-book", "New Book", true, Some("CmdOrCtrl+N"))?,
            &MenuItem::with_id(app, "file.open-backup", "Open Backup...", true, Some("CmdOrCtrl+O"))?,
            &MenuItem::with_id(app, "file.import-manuscript", "Import Manuscript...", true, None::<&str>)?,
            &PredefinedMenuItem::separator(app)?,
            &MenuItem::with_id(app, "file.export-epub", "Export EPUB...", true, None::<&str>)?,
            &MenuItem::with_id(app, "file.export-docx", "Export DOCX...", true, None::<&str>)?,
            &MenuItem::with_id(app, "file.export-pdf", "Export PDF...", true, None::<&str>)?,
            &PredefinedMenuItem::separator(app)?,
            &MenuItem::with_id(app, "file.settings", "Settings...", true, Some("CmdOrCtrl+,"))?,
            &PredefinedMenuItem::separator(app)?,
            &MenuItem::with_id(app, "file.quit", "Quit Novel OS", true, Some("CmdOrCtrl+Q"))?,
        ],
    )?;

    let edit = Submenu::with_items(
        app,
        "Edit",
        true,
        &[
            &PredefinedMenuItem::undo(app, None)?,
            &PredefinedMenuItem::redo(app, None)?,
            &PredefinedMenuItem::separator(app)?,
            &PredefinedMenuItem::cut(app, None)?,
            &PredefinedMenuItem::copy(app, None)?,
            &PredefinedMenuItem::paste(app, None)?,
            &PredefinedMenuItem::select_all(app, None)?,
        ],
    )?;

    let view = Submenu::with_items(
        app,
        "View",
        true,
        &[
            &MenuItem::with_id(app, "view.zoom-in", "Zoom In", true, Some("CmdOrCtrl+="))?,
            &MenuItem::with_id(app, "view.zoom-out", "Zoom Out", true, Some("CmdOrCtrl+-"))?,
            &MenuItem::with_id(app, "view.zoom-reset", "Actual Size", true, Some("CmdOrCtrl+0"))?,
            &PredefinedMenuItem::separator(app)?,
            &MenuItem::with_id(app, "view.fullscreen", "Toggle Full Screen", true, Some("F11"))?,
            &PredefinedMenuItem::separator(app)?,
            &MenuItem::with_id(app, "view.toggle-sidebar", "Toggle Sidebar", true, Some("CmdOrCtrl+\\"))?,
        ],
    )?;

    let help = Submenu::with_items(
        app,
        "Help",
        true,
        &[
            &MenuItem::with_id(app, "help.docs", "Documentation", true, None::<&str>)?,
            &MenuItem::with_id(app, "help.logs", "Open Logs Folder", true, None::<&str>)?,
            &PredefinedMenuItem::separator(app)?,
            &MenuItem::with_id(app, "help.about", "About Novel OS", true, None::<&str>)?,
        ],
    )?;

    #[cfg(target_os = "macos")]
    {
        let app_menu = Submenu::with_items(
            app,
            "Novel OS",
            true,
            &[
                &PredefinedMenuItem::about(app, None, None)?,
                &PredefinedMenuItem::separator(app)?,
                &PredefinedMenuItem::services(app, None)?,
                &PredefinedMenuItem::separator(app)?,
                &PredefinedMenuItem::hide(app, None)?,
                &PredefinedMenuItem::hide_others(app, None)?,
                &PredefinedMenuItem::show_all(app, None)?,
                &PredefinedMenuItem::separator(app)?,
                &PredefinedMenuItem::quit(app, None)?,
            ],
        )?;
        return Menu::with_items(app, &[&app_menu, &file, &edit, &view, &help]);
    }

    #[cfg(not(target_os = "macos"))]
    Menu::with_items(app, &[&file, &edit, &view, &help])
}

/// Handle a menu click. Shell-owned actions run here; the rest is forwarded to the UI.
pub fn handle<R: Runtime>(app: &AppHandle<R>, id: &str) {
    match id {
        "file.quit" => app.exit(0),
        "view.zoom-in" | "view.zoom-out" | "view.zoom-reset" => {
            let Some(window) = app.get_webview_window(MAIN_LABEL) else { return };
            if let Some(state) = app.try_state::<AppState>() {
                let mut zoom = lock(&state.zoom);
                *zoom = match id {
                    "view.zoom-in" => (*zoom + 0.1).min(3.0),
                    "view.zoom-out" => (*zoom - 0.1).max(0.5),
                    _ => 1.0,
                };
                let _ = window.set_zoom(*zoom);
            }
        }
        "view.fullscreen" => {
            if let Some(window) = app.get_webview_window(MAIN_LABEL) {
                let full = window.is_fullscreen().unwrap_or(false);
                let _ = window.set_fullscreen(!full);
            }
        }
        "help.logs" => {
            if let Some(state) = app.try_state::<AppState>() {
                let dir = state.engine.log_dir().to_string_lossy().into_owned();
                let _ = app.opener().open_path(dir, None::<&str>);
            }
        }
        "help.docs" => {
            let _ = app.opener().open_url(DOCS_URL, None::<&str>);
        }
        "help.about" => {
            app.dialog()
                .message(format!("Novel OS desktop {}", env!("CARGO_PKG_VERSION")))
                .title("About Novel OS")
                .kind(MessageDialogKind::Info)
                .show(|_| {});
        }
        other => {
            let _ = app.emit(EVENT_MENU, other);
        }
    }
}
