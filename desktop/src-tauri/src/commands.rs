//! Tauri commands and event helpers exposed to the UI (see desktop/README.md).

use std::path::PathBuf;

use base64::Engine as _;
use serde::{Deserialize, Serialize};
use tauri::{AppHandle, Emitter, Manager, Runtime, State};
use tauri_plugin_dialog::{DialogExt, FileDialogBuilder, FilePath};
use tauri_plugin_opener::OpenerExt;

use crate::engine::EngineStatus;
use crate::{focus_main, lock, AppState};

/// Largest file the UI may read through the shell (backups can be large).
const MAX_READ_BYTES: u64 = 512 * 1024 * 1024;
/// Largest export the UI may write through the shell.
const MAX_WRITE_BYTES: usize = 256 * 1024 * 1024;
/// Extensions a save may use: the exports and the backup format.
const SAVE_EXTENSIONS: [&str; 5] = ["epub", "docx", "pdf", "novelos", "zip"];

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
        lock(&state.read_grants).extend(req.paths.iter().map(PathBuf::from));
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
    let paths = picked
        .map(|files| files.into_iter().map(path_string).collect::<Result<Vec<String>, String>>())
        .transpose()?;
    if let (Some(state), Some(list)) = (app.try_state::<AppState>(), &paths) {
        lock(&state.read_grants).extend(list.iter().map(PathBuf::from));
    }
    Ok(paths)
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
    let path = picked.map(path_string).transpose()?;
    if let (Some(state), Some(p)) = (app.try_state::<AppState>(), &path) {
        lock(&state.save_grants).insert(PathBuf::from(p));
    }
    Ok(path)
}

/// Read a file the user picked (open dialog or launch argument) and return it base64 encoded.
#[tauri::command]
pub fn read_file_base64(state: State<'_, AppState>, path: String) -> Result<String, String> {
    let path = PathBuf::from(&path);
    if !lock(&state.read_grants).contains(&path) {
        return Err("That file was not chosen in a dialog or opened with Novel OS.".into());
    }
    let meta = std::fs::metadata(&path).map_err(|e| e.to_string())?;
    if !meta.is_file() || meta.len() > MAX_READ_BYTES {
        return Err("That file is missing or too large.".into());
    }
    let bytes = std::fs::read(&path).map_err(|e| e.to_string())?;
    Ok(base64::engine::general_purpose::STANDARD.encode(bytes))
}

/// Write an export to the path the save dialog returned. The path must be one that dialog
/// handed out and it is used once; anything else is refused.
#[tauri::command]
pub fn save_bytes(state: State<'_, AppState>, path: String, data_base64: String) -> Result<(), String> {
    let target = PathBuf::from(&path);
    if !lock(&state.save_grants).remove(&target) {
        return Err("Choose the save location first.".into());
    }
    let ext_ok = target
        .extension()
        .and_then(|e| e.to_str())
        .map(|e| SAVE_EXTENSIONS.contains(&e.to_ascii_lowercase().as_str()))
        .unwrap_or(false);
    if !ext_ok {
        return Err("Novel OS only saves .epub, .docx, .pdf and backup files here.".into());
    }
    if data_base64.len() > MAX_WRITE_BYTES / 3 * 4 + 4 {
        return Err("The export is too large to save.".into());
    }
    let bytes = base64::engine::general_purpose::STANDARD
        .decode(data_base64)
        .map_err(|_| "The export data is not valid base64.".to_string())?;
    if bytes.len() > MAX_WRITE_BYTES {
        return Err("The export is too large to save.".into());
    }
    std::fs::write(&target, bytes).map_err(|e| e.to_string())
}
