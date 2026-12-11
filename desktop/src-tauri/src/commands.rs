//! Tauri commands and event helpers exposed to the UI (see desktop/README.md).

use serde::{Deserialize, Serialize};
use tauri::{AppHandle, Emitter, Manager, Runtime, State};
use tauri_plugin_dialog::{DialogExt, FileDialogBuilder, FilePath};
use tauri_plugin_opener::OpenerExt;

use crate::engine::EngineStatus;
use crate::{focus_main, lock, AppState};

pub const EVENT_OPEN_FILES: &str = "novelos:open-files";

/// Files and deep links that arrived from the OS, not yet consumed by the UI.
#[derive(Clone, Default, Serialize, Deserialize)]
pub struct OpenRequest {
    pub paths: Vec<String>,
    pub urls: Vec<String>,
}

#[derive(Deserialize, Default)]
#[serde(rename_all = "camelCase")]
pub struct FileFilter {
    pub name: String,
    pub extensions: Vec<String>,
}

#[derive(Deserialize, Default)]
#[serde(rename_all = "camelCase")]
pub struct DialogOptions {
    pub title: Option<String>,
    pub filters: Option<Vec<FileFilter>>,
    pub default_name: Option<String>,
    pub multiple: Option<bool>,
}

/// Route launch arguments to the UI: stash them, emit `novelos:open-files`, focus the window.
pub fn dispatch_open(app: &AppHandle, req: OpenRequest) {
    if req.paths.is_empty() && req.urls.is_empty() {
        return;
    }
    if let Some(state) = app.try_state::<AppState>() {
        let mut pending = lock(&state.pending);
        pending.paths.extend(req.paths.iter().cloned());
        pending.urls.extend(req.urls.iter().cloned());
    }
    let _ = app.emit(EVENT_OPEN_FILES, &req);
    focus_main(app);
}

#[tauri::command]
pub fn engine_status(state: State<'_, AppState>) -> EngineStatus {
    state.engine.status()
}

/// Drain launches that happened before the UI was ready.
#[tauri::command]
pub fn take_pending_open(state: State<'_, AppState>) -> OpenRequest {
    std::mem::take(&mut *lock(&state.pending))
}

#[tauri::command]
pub fn open_logs_folder(app: AppHandle, state: State<'_, AppState>) -> Result<(), String> {
    let dir = state.engine.log_dir().to_string_lossy().into_owned();
    app.opener().open_path(dir, None::<&str>).map_err(|e| e.to_string())
}

fn configure<R: Runtime>(mut dialog: FileDialogBuilder<R>, opts: &DialogOptions) -> FileDialogBuilder<R> {
    if let Some(title) = &opts.title {
        dialog = dialog.set_title(title.clone());
    }
    if let Some(name) = &opts.default_name {
        dialog = dialog.set_file_name(name.clone());
    }
    for filter in opts.filters.iter().flatten() {
        let exts: Vec<&str> = filter.extensions.iter().map(String::as_str).collect();
        dialog = dialog.add_filter(filter.name.clone(), &exts);
    }
    dialog
}

fn path_string(file: FilePath) -> Result<String, String> {
    file.into_path()
        .map(|p| p.to_string_lossy().into_owned())
        .map_err(|e| e.to_string())
}

/// Native open dialog. Resolves to the chosen paths, or null when cancelled.
#[tauri::command]
pub async fn dialog_open_file(app: AppHandle, opts: DialogOptions) -> Result<Option<Vec<String>>, String> {
    let dialog = configure(app.dialog().file(), &opts);
    let multiple = opts.multiple.unwrap_or(false);
    let picked: Option<Vec<FilePath>> = if multiple {
        let (tx, rx) = std::sync::mpsc::channel::<Option<Vec<FilePath>>>();
        dialog.pick_files(move |files| {
            let _ = tx.send(files);
        });
        tauri::async_runtime::spawn_blocking(move || rx.recv())
            .await
            .map_err(|e| e.to_string())?
            .map_err(|e| e.to_string())?
    } else {
        let (tx, rx) = std::sync::mpsc::channel::<Option<FilePath>>();
        dialog.pick_file(move |file| {
            let _ = tx.send(file);
        });
        tauri::async_runtime::spawn_blocking(move || rx.recv())
            .await
            .map_err(|e| e.to_string())?
            .map_err(|e| e.to_string())?
            .map(|f| vec![f])
    };
    picked
        .map(|files| files.into_iter().map(path_string).collect::<Result<Vec<String>, String>>())
        .transpose()
}

/// Native save dialog. Resolves to the chosen path, or null when cancelled.
#[tauri::command]
pub async fn dialog_save_file(app: AppHandle, opts: DialogOptions) -> Result<Option<String>, String> {
    let dialog = configure(app.dialog().file(), &opts);
    let (tx, rx) = std::sync::mpsc::channel::<Option<FilePath>>();
    dialog.save_file(move |file| {
        let _ = tx.send(file);
    });
    let picked = tauri::async_runtime::spawn_blocking(move || rx.recv())
        .await
        .map_err(|e| e.to_string())?
        .map_err(|e| e.to_string())?;
    picked.map(path_string).transpose()
}
