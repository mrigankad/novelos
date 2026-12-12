//! Engine sidecar lifecycle: spawn, readiness, log capture, crash restart and
//! graceful shutdown.
//!
//! Contract with the engine (see desktop/README.md):
//!   args: --port 0 --data-dir <dir> --ui-dir <dir> --token <hex> --parent-pid <pid>
//!   stdout: `NOVEL_OS_READY http://127.0.0.1:<port>` when ready,
//!           or `NOVEL_OS_ERROR <message>` on a fatal start-up failure.
//!   HTTP:   GET /api/health; POST /api/desktop/shutdown with `X-Novel-OS-Token`.

use std::collections::VecDeque;
use std::fs::{self, File, OpenOptions};
use std::io::{BufRead, BufReader, Read, Write};
use std::path::PathBuf;
use std::process::{Child, Command, ExitStatus, Stdio};
use std::sync::atomic::{AtomicBool, AtomicU32, Ordering};
use std::sync::mpsc::{self, RecvTimeoutError, Sender};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

use rand::RngCore;
use serde::Serialize;
use tauri::{AppHandle, Emitter, Manager, Url, WebviewUrl, WebviewWindowBuilder};
use tauri_plugin_dialog::{DialogExt, MessageDialogKind};

use crate::{lock, MAIN_LABEL, SPLASH_LABEL};

pub const EVENT_STATUS: &str = "novelos:engine-status";
const READY_PREFIX: &str = "NOVEL_OS_READY ";
const ERROR_PREFIX: &str = "NOVEL_OS_ERROR ";
const START_TIMEOUT: Duration = Duration::from_secs(60);
const SHUTDOWN_GRACE: Duration = Duration::from_secs(5);
const TAIL_LINES: usize = 50;
const MAX_LOG_BYTES: u64 = 5 * 1024 * 1024;
/// engine.log plus two rotated copies (engine.1.log, engine.2.log).
const LOG_FILES: usize = 3;

/// What the splash and the UI see when they ask for engine status.
#[derive(Clone, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct EngineStatus {
    /// "starting" | "ready" | "error" | "stopped"
    pub phase: &'static str,
    /// Base URL of the engine, without token.
    pub url: Option<String>,
    pub error: Option<String>,
    /// Last 50 engine/shell log lines (for the error screen's Copy log button).
    pub lines: Vec<String>,
}

/// Rotating log file in the app log directory.
struct LogSink {
    dir: PathBuf,
    file: Option<File>,
    written: u64,
}

impl LogSink {
    fn new(dir: PathBuf) -> Self {
        let _ = fs::create_dir_all(&dir);
        let mut sink = LogSink { dir, file: None, written: 0 };
        sink.open();
        sink
    }

    fn path(&self, n: usize) -> PathBuf {
        if n == 0 {
            self.dir.join("engine.log")
        } else {
            self.dir.join(format!("engine.{n}.log"))
        }
    }

    fn open(&mut self) {
        let path = self.path(0);
        self.written = fs::metadata(&path).map(|m| m.len()).unwrap_or(0);
        self.file = OpenOptions::new().create(true).append(true).open(path).ok();
    }

    fn rotate(&mut self) {
        self.file = None;
        for n in (1..LOG_FILES).rev() {
            let _ = fs::rename(self.path(n - 1), self.path(n));
        }
        self.open();
    }

    fn line(&mut self, text: &str) {
        let stamp = SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0);
        let entry = format!("{stamp} {text}\n");
        if self.written + entry.len() as u64 > MAX_LOG_BYTES {
            self.rotate();
        }
        if let Some(file) = self.file.as_mut() {
            if file.write_all(entry.as_bytes()).is_ok() {
                self.written += entry.len() as u64;
            }
        }
    }
}

#[derive(Default)]
struct Session {
    phase: &'static str,
    url: Option<String>,
    token: Option<String>,
    error: Option<String>,
}

/// State shared between the supervisor thread, pump threads and commands.
pub struct EngineShared {
    session: Mutex<Session>,
    tail: Mutex<VecDeque<String>>,
    log: Mutex<LogSink>,
    child: Mutex<Option<Child>>,
    restarts_left: AtomicU32,
    shutting_down: AtomicBool,
    data_dir: PathBuf,
    ui_dir: PathBuf,
    log_dir: PathBuf,
}

enum Event {
    Ready(String),
    Error(String),
}

impl EngineShared {
    pub fn new(log_dir: PathBuf, data_dir: PathBuf, ui_dir: PathBuf) -> Arc<Self> {
        Arc::new(EngineShared {
            session: Mutex::new(Session { phase: "starting", ..Default::default() }),
            tail: Mutex::new(VecDeque::with_capacity(TAIL_LINES)),
            log: Mutex::new(LogSink::new(log_dir.clone())),
            child: Mutex::new(None),
            restarts_left: AtomicU32::new(1),
            shutting_down: AtomicBool::new(false),
            data_dir,
            ui_dir,
            log_dir,
        })
    }

    pub fn log_dir(&self) -> PathBuf {
        self.log_dir.clone()
    }

    pub fn status(&self) -> EngineStatus {
        let session = lock(&self.session);
        EngineStatus {
            phase: session.phase,
            url: session.url.clone(),
            error: session.error.clone(),
            lines: lock(&self.tail).iter().cloned().collect(),
        }
    }

    /// Full URL of the UI session, including the token. Only the shell and the
    /// main window use this; the splash never sees the token.
    fn session_url(&self) -> Option<String> {
        let session = lock(&self.session);
        match (&session.url, &session.token) {
            (Some(base), Some(token)) => Some(format!("{base}/desktop/session?token={token}")),
            _ => None,
        }
    }

    fn push(&self, line: String) {
        lock(&self.log).line(&line);
        let mut tail = lock(&self.tail);
        if tail.len() == TAIL_LINES {
            tail.pop_front();
        }
        tail.push_back(line);
    }

    fn set_phase(&self, app: &AppHandle, phase: &'static str, error: Option<String>) {
        {
            let mut session = lock(&self.session);
            session.phase = phase;
            session.error = error;
        }
        let _ = app.emit(EVENT_STATUS, self.status());
    }
}

fn new_token() -> String {
    let mut bytes = [0u8; 32];
    rand::thread_rng().fill_bytes(&mut bytes);
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

/// Sidecar location: next to the app binary in bundles; in dev, from
/// src-tauri/binaries; or a dev script via NOVELOS_ENGINE_DEV_SCRIPT (fake engine).
fn engine_command() -> Result<(PathBuf, Vec<String>), String> {
    if let Ok(script) = std::env::var("NOVELOS_ENGINE_DEV_SCRIPT") {
        let python = std::env::var("NOVELOS_PYTHON").unwrap_or_else(|_| "python".into());
        return Ok((PathBuf::from(python), vec![script]));
    }
    let name = format!("novel-os-engine{}", std::env::consts::EXE_SUFFIX);
    let mut candidates = Vec::new();
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            candidates.push(dir.join(&name));
        }
    }
    candidates.push(
        PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("binaries")
            .join(format!("novel-os-engine-{}{}", env!("NOVELOS_TARGET"), std::env::consts::EXE_SUFFIX)),
    );
    candidates
        .iter()
        .find(|p| p.exists())
        .map(|p| (p.clone(), Vec::new()))
        .ok_or_else(|| format!("engine sidecar not found (looked in {})", candidates.iter().map(|p| p.display().to_string()).collect::<Vec<_>>().join(", ")))
}

fn pump<R: Read + Send + 'static>(reader: R, sh: Arc<EngineShared>, tx: Sender<Event>, is_stdout: bool) {
    thread::spawn(move || {
        for line in BufReader::new(reader).lines() {
            let Ok(line) = line else { break };
            let line = line.trim_end().to_string();
            if is_stdout {
                if let Some(url) = line.strip_prefix(READY_PREFIX) {
                    let _ = tx.send(Event::Ready(url.trim().to_string()));
                } else if let Some(msg) = line.strip_prefix(ERROR_PREFIX) {
                    let _ = tx.send(Event::Error(msg.trim().to_string()));
                }
            }
            sh.push(format!("[{}] {}", if is_stdout { "out" } else { "err" }, line));
        }
    });
}

fn kill_child(sh: &EngineShared) -> Option<ExitStatus> {
    let child = lock(&sh.child).take();
    child.and_then(|mut c| {
        let _ = c.kill();
        c.wait().ok()
    })
}

/// Spawn the engine and wait for its READY line (up to 60 s).
fn start_once(sh: &Arc<EngineShared>) -> Result<String, String> {
    let token = new_token();
    let (program, prefix) = engine_command()?;
    let mut cmd = Command::new(&program);
    cmd.args(&prefix)
        .args(["--port", "0", "--data-dir"])
        .arg(&sh.data_dir)
        .arg("--ui-dir")
        .arg(&sh.ui_dir)
        .arg("--token")
        .arg(&token)
        .arg("--parent-pid")
        .arg(std::process::id().to_string())
        // The AppImage launcher points these at its own folder, which breaks any Python we start.
        .env_remove("PYTHONHOME")
        .env_remove("PYTHONPATH")
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
    }

    sh.push(format!("[shell] starting engine: {}", program.display()));
    let mut child = cmd
        .spawn()
        .map_err(|e| format!("could not start the engine ({}): {e}", program.display()))?;
    let (tx, rx) = mpsc::channel::<Event>();
    if let Some(out) = child.stdout.take() {
        pump(out, sh.clone(), tx.clone(), true);
    }
    if let Some(err) = child.stderr.take() {
        pump(err, sh.clone(), tx.clone(), false);
    }
    drop(tx);

    lock(&sh.session).token = Some(token);
    *lock(&sh.child) = Some(child);

    let remaining = START_TIMEOUT;
    match rx.recv_timeout(remaining) {
        Ok(Event::Ready(url)) => {
            lock(&sh.session).url = Some(url.clone());
            Ok(url)
        }
        Ok(Event::Error(msg)) => {
            kill_child(sh);
            Err(msg)
        }
        Err(RecvTimeoutError::Timeout) => {
            kill_child(sh);
            Err(format!("the engine did not report ready within {} seconds", START_TIMEOUT.as_secs()))
        }
        Err(RecvTimeoutError::Disconnected) => {
            let code = kill_child(sh).map(|s| format!(" (exit {s})")).unwrap_or_default();
            Err(format!("the engine exited before it was ready{code}"))
        }
    }
}

/// Block until the child exits (returns its status) or shutdown starts (returns None).
fn wait_for_exit(sh: &EngineShared) -> Option<ExitStatus> {
    loop {
        if sh.shutting_down.load(Ordering::SeqCst) {
            return None;
        }
        {
            let mut guard = lock(&sh.child);
            let child = guard.as_mut()?;
            match child.try_wait() {
                Ok(Some(status)) => {
                    guard.take();
                    return Some(status);
                }
                Ok(None) => {}
                Err(_) => return None,
            }
        }
        thread::sleep(Duration::from_millis(250));
    }
}

fn show_main(app: &AppHandle, sh: &Arc<EngineShared>, session_url: String) {
    let app2 = app.clone();
    let sh2 = sh.clone();
    let _ = app.run_on_main_thread(move || {
        let url = match Url::parse(&session_url) {
            Ok(url) => url,
            Err(e) => {
                sh2.push(format!("[shell] bad engine URL: {e}"));
                return;
            }
        };
        if let Some(window) = app2.get_webview_window(MAIN_LABEL) {
            // Engine restart: point the existing window at the new port and token.
            let _ = window.navigate(url);
            let _ = window.show();
            let _ = window.set_focus();
            return;
        }
        let builder = WebviewWindowBuilder::new(&app2, MAIN_LABEL, WebviewUrl::External(url))
            .title("Novel OS")
            .inner_size(1280.0, 860.0)
            .min_inner_size(960.0, 600.0)
            .center();
        match crate::native::apply(builder).build()
        {
            Ok(_) => {
                if let Some(splash) = app2.get_webview_window(SPLASH_LABEL) {
                    let _ = splash.close();
                }
            }
            Err(e) => sh2.push(format!("[shell] could not open the main window: {e}")),
        }
    });
}

fn error_dialog(app: &AppHandle, message: &str) {
    app.dialog()
        .message(message)
        .title("Novel OS")
        .kind(MessageDialogKind::Error)
        .show(|_| {});
}

/// Start the engine and keep it alive. Runs on its own thread for the app's lifetime.
pub fn supervise(app: AppHandle, sh: Arc<EngineShared>) {
    thread::spawn(move || {
        let mut first = true;
        loop {
            match start_once(&sh) {
                Ok(base) => {
                    sh.push(format!("[shell] engine ready at {base}"));
                    sh.set_phase(&app, "ready", None);
                    if let Some(session_url) = sh.session_url() {
                        show_main(&app, &sh, session_url);
                    }
                    first = false;
                }
                Err(msg) => {
                    sh.push(format!("[shell] engine failed: {msg}"));
                    sh.set_phase(&app, "error", Some(msg.clone()));
                    if !first {
                        error_dialog(&app, &format!("Novel OS lost its engine and could not restart it.\n\n{msg}"));
                    }
                    return;
                }
            }

            let status = wait_for_exit(&sh);
            if sh.shutting_down.load(Ordering::SeqCst) {
                sh.set_phase(&app, "stopped", None);
                return;
            }
            let code = status.map(|s| s.to_string()).unwrap_or_else(|| "unknown".into());
            sh.push(format!("[shell] engine exited unexpectedly ({code})"));

            if sh.restarts_left.load(Ordering::SeqCst) > 0 {
                sh.restarts_left.fetch_sub(1, Ordering::SeqCst);
                sh.push("[shell] restarting the engine once".into());
                sh.set_phase(&app, "starting", None);
                continue;
            }
            let msg = format!("the engine stopped unexpectedly ({code}) and did not recover after a restart");
            sh.set_phase(&app, "error", Some(msg.clone()));
            error_dialog(&app, &format!("Novel OS engine stopped.\n\n{msg}\n\nSee the logs folder (Help > Open Logs Folder)."));
            return;
        }
    });
}

/// Graceful stop: POST /api/desktop/shutdown, wait up to 5 s, then kill.
/// Blocking; call from a worker thread or the exit handler.
pub fn shutdown(sh: &EngineShared) {
    sh.shutting_down.store(true, Ordering::SeqCst);
    let (base, token) = {
        let session = lock(&sh.session);
        (session.url.clone(), session.token.clone())
    };
    if let (Some(base), Some(token)) = (base, token) {
        let _ = ureq::post(&format!("{base}/api/desktop/shutdown"))
            .set("X-Novel-OS-Token", &token)
            .timeout(Duration::from_secs(3))
            .call();
    }
    let deadline = Instant::now() + SHUTDOWN_GRACE;
    loop {
        let finished = {
            let mut guard = lock(&sh.child);
            match guard.as_mut() {
                None => true,
                Some(child) => {
                    if matches!(child.try_wait(), Ok(Some(_))) {
                        guard.take();
                        true
                    } else if Instant::now() >= deadline {
                        let _ = child.kill();
                        let _ = child.wait();
                        guard.take();
                        true
                    } else {
                        false
                    }
                }
            }
        };
        if finished {
            break;
        }
        thread::sleep(Duration::from_millis(100));
    }
    sh.push("[shell] engine stopped".into());
}
