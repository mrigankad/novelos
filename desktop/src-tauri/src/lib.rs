//! Novel OS desktop shell.
//!
//! Responsibilities: start the engine sidecar, show a splash while it boots,
//! open the main window on the engine's local URL, keep window state, enforce
//! a single instance, route `.novelos` / `novelos://` launches, expose native
//! menus, dialogs and the OS keychain to the UI, and shut the engine down.

mod commands;
mod engine;
mod menu;
mod native;
mod secrets;

use std::collections::HashSet;
use std::path::PathBuf;
use std::sync::{Arc, Mutex, MutexGuard};

use tauri::{AppHandle, Manager, RunEvent, WebviewUrl, WebviewWindowBuilder, WindowEvent};

pub use commands::OpenRequest;

pub const MAIN_LABEL: &str = "main";
pub const SPLASH_LABEL: &str = "splash";

/// Shared state managed by Tauri.
pub struct AppState {
    pub engine: Arc<engine::EngineShared>,
    /// File and URL launches received before the UI asked for them.
    pub pending: Mutex<OpenRequest>,
    /// Current webview zoom factor (View menu).
    pub zoom: Mutex<f64>,
    /// Paths the UI may read: chosen in an open dialog, or passed on a launch.
    pub read_grants: Mutex<HashSet<PathBuf>>,
    /// Paths the UI may write: exactly the paths a save dialog returned, each used once.
    pub save_grants: Mutex<HashSet<PathBuf>>,
}

/// Lock that ignores poisoning: a panicked logger must not take the shell down.
pub fn lock<T>(m: &Mutex<T>) -> MutexGuard<'_, T> {
    m.lock().unwrap_or_else(|e| e.into_inner())
}

pub fn focus_main(app: &AppHandle) {
    if let Some(w) = app.get_webview_window(MAIN_LABEL) {
        let _ = w.unminimize();
        let _ = w.show();
        let _ = w.set_focus();
    }
}

/// Pick `.novelos` files and `novelos://` URLs out of a launch command line.
pub fn open_request_from_args<I: IntoIterator<Item = String>>(args: I) -> OpenRequest {
    let mut req = OpenRequest::default();
    for arg in args {
        let lower = arg.to_ascii_lowercase();
        if lower.starts_with("novelos://") {
            req.urls.push(arg);
        } else if lower.ends_with(".novelos") && std::path::Path::new(&arg).exists() {
            req.paths.push(arg);
        }
    }
    req
}

pub fn run() {
    let mut builder = tauri::Builder::default();

    // Single instance must be registered first so a second launch forwards
    // its arguments here and exits.
    #[cfg(desktop)]
    {
        builder = builder.plugin(tauri_plugin_single_instance::init(|app, args, _cwd| {
            commands::dispatch_open(app, open_request_from_args(args.into_iter().skip(1)));
            focus_main(app);
        }));
    }

    builder = builder
        .plugin(tauri_plugin_deep_link::init())
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_opener::init())
        .plugin(
            tauri_plugin_window_state::Builder::default()
                // The splash is transient; only the main window remembers its geometry.
                .with_denylist(&[SPLASH_LABEL])
                .build(),
        )
        .menu(menu::build)
        .on_menu_event(|app, event| menu::handle(app, event.id().as_ref()))
        .on_window_event(|window, event| {
            if window.label() != MAIN_LABEL {
                return;
            }
            if let WindowEvent::CloseRequested { api, .. } = event {
                // Graceful engine shutdown first, then really close the window.
                api.prevent_close();
                let app = window.app_handle().clone();
                let win = window.clone();
                std::thread::spawn(move || {
                    if let Some(state) = app.try_state::<AppState>() {
                        engine::shutdown(&state.engine);
                    }
                    let _ = app.run_on_main_thread(move || {
                        let _ = win.destroy();
                    });
                });
            }
        })
        .invoke_handler(tauri::generate_handler![
            commands::engine_status,
            commands::take_pending_open,
            commands::open_logs_folder,
            commands::dialog_open_file,
            commands::dialog_save_file,
            commands::read_file_base64,
            commands::save_bytes,
            secrets::secret_set,
            secrets::secret_get,
            secrets::secret_delete,
        ])
        .setup(setup);

    #[cfg(desktop)]
    {
        builder = builder.plugin(tauri_plugin_updater::Builder::new().build());
    }

    let app = builder
        .build(tauri::generate_context!())
        .expect("error while building the Novel OS desktop shell");

    app.run(|app, event| match event {
        #[cfg(any(target_os = "macos", target_os = "ios"))]
        RunEvent::Opened { urls } => {
            let mut req = OpenRequest::default();
            for url in urls {
                if url.scheme() == "file" {
                    if let Ok(path) = url.to_file_path() {
                        req.paths.push(path.to_string_lossy().into_owned());
                    }
                } else {
                    req.urls.push(url.to_string());
                }
            }
            commands::dispatch_open(app, req);
        }
        RunEvent::Exit => {
            if let Some(state) = app.try_state::<AppState>() {
                engine::shutdown(&state.engine);
            }
        }
        _ => {}
    });
}

fn setup(app: &mut tauri::App) -> Result<(), Box<dyn std::error::Error>> {
    let handle = app.handle().clone();
    let log_dir = app.path().app_log_dir()?;
    let data_dir = app.path().app_data_dir()?;
    std::fs::create_dir_all(&data_dir)?;
    let ui_dir = app.path().resource_dir()?.join("ui");

    let engine = engine::EngineShared::new(log_dir, data_dir, ui_dir);
    let initial = open_request_from_args(std::env::args().skip(1));
    app.manage(AppState {
        engine: engine.clone(),
        read_grants: Mutex::new(initial.paths.iter().map(PathBuf::from).collect()),
        pending: Mutex::new(initial),
        zoom: Mutex::new(1.0),
        save_grants: Mutex::new(HashSet::new()),
    });

    // The app menu is window-agnostic on Windows and Linux; the splash gets an
    // empty one so it does not show File/Edit/View/Help.
    WebviewWindowBuilder::new(&handle, SPLASH_LABEL, WebviewUrl::App("splash.html".into()))
        .menu(tauri::menu::Menu::new(&handle)?)
        .title("Novel OS")
        .inner_size(460.0, 300.0)
        .resizable(false)
        .center()
        .build()?;

    engine::supervise(handle, engine);
    Ok(())
}
