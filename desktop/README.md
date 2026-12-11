# Novel OS desktop

Native shell for Novel OS (Tauri 2). It starts the engine sidecar, shows a splash while the
engine boots, then opens the studio UI served by the engine on `127.0.0.1`. Windows, macOS and
Linux. Lives in `desktop/`; the engine and the web UI are built elsewhere and bundled here.

## Layout

```
desktop/
  package.json            Tauri CLI, stage-ui / fake-engine scripts (npm install here only)
  bridge.ts               JS bridge for the web UI (docs + implementation, not built here)
  splash/splash.html      splash and engine-error screen (the Tauri frontendDist)
  ui-staging/             generated; the static UI copied into the bundle as resources/ui
  scripts/stage-ui.mjs    stages NOVELOS_UI_DIR (or a placeholder) into ui-staging/
  dev/fake-engine.py      stand-in engine honouring the sidecar contract
  dev/build-fake-sidecar.py  freezes the fake engine into src-tauri/binaries (PyInstaller)
  src-tauri/
    tauri.conf.json       bundles, file association, deep link, updater, externalBin, resources
    capabilities/         main.json (remote 127.0.0.1 UI), splash.json
    icons/                generated with `npx tauri icon "../Novel Os(Fav Icon).svg" -o src-tauri/icons`
    binaries/             sidecar (novel-os-engine-<triple>[.exe]); gitignored
    src/lib.rs            app setup, single instance, window events, run loop
    src/engine.rs         sidecar spawn, READY/ERROR parsing, log rotation, restart, shutdown
    src/menu.rs           native menu and menu event routing
    src/commands.rs       Tauri commands: status, pending launches, logs folder, dialogs
    src/secrets.rs        OS keychain commands
```

Repo root: `.github/workflows/desktop.yml` builds all four targets.

## Engine contract

The shell launches the sidecar as:

```
novel-os-engine --port 0 --data-dir <app data dir> --ui-dir <resource dir>/ui \
                --token <64 hex chars> --parent-pid <shell pid>
```

- stdout `NOVEL_OS_READY http://127.0.0.1:<port>` once listening. Anything else is logged.
- stdout `NOVEL_OS_ERROR <message>` on a fatal start-up error (shown on the splash).
- `GET /api/health` for liveness.
- `POST /api/desktop/shutdown` with header `X-Novel-OS-Token: <token>` for graceful stop.
- The main window opens `http://127.0.0.1:<port>/desktop/session?token=<token>`.
- The engine should exit by itself when `--parent-pid` is gone (the fake engine does).

Start-up waits up to 60 s. Engine stdout and stderr go to `engine.log` in the app log directory
(rotated at 5 MB, three files kept). The splash error screen shows the last 50 lines and has
Copy log and Open logs folder buttons.

On close the shell POSTs shutdown, waits 5 s, then kills the process. If the engine dies while
the app runs, the shell restarts it once and points the main window at the new port and token;
a second failure shows an error dialog.

Window size and position are remembered for the main window (window-state plugin; the splash
is excluded). Launching a second copy focuses the running app and forwards `.novelos` paths.

## Development with the fake engine

Needs Node 20+, Rust stable, Python 3.

```
cd desktop
npm install
npm run stage-ui                      # placeholder UI
npm run tauri dev                     # uses NOVELOS_ENGINE_DEV_SCRIPT if set, else the sidecar
```

Run the shell against the Python stand-in without building the sidecar:

```
# PowerShell
$env:NOVELOS_ENGINE_DEV_SCRIPT = "$PWD\dev\fake-engine.py"; npm run tauri dev
# bash
NOVELOS_ENGINE_DEV_SCRIPT=$PWD/dev/fake-engine.py npm run tauri dev
```

`NOVELOS_PYTHON` selects the interpreter (default `python`). Fake-engine switches:
`FAKE_ENGINE_FAIL=<msg>` (error screen), `FAKE_ENGINE_HANG=1` (60 s timeout),
`FAKE_ENGINE_CRASH_AFTER=<seconds>` (exercises the one automatic restart).

To produce a bundle with the fake engine as the sidecar (local testing only):

```
python -I dev/build-fake-sidecar.py   # needs pyinstaller; writes src-tauri/binaries/
npm run build                          # stage-ui + tauri build
```

The real sidecar is produced by `scripts/build_engine.py` at the repo root
(`--target <triple> --out desktop/src-tauri/binaries`). Step-by-step build commands are in
[CONTRIBUTING.md](../CONTRIBUTING.md#desktop-build).

## Building installers

```
cd desktop
NOVELOS_UI_DIR=../web/out npm run build      # static UI from the web app
```

Outputs under `src-tauri/target/release/bundle/`:

| Platform | Bundles (tauri.conf.json `bundle.targets`) |
|---|---|
| Windows | nsis (`.exe`), msi |
| macOS | app, dmg (per arch: build with `--target aarch64-apple-darwin` or `x86_64-apple-darwin`) |
| Linux | appimage, deb, rpm |

## Commands (window.__TAURI__.core.invoke)

| Command | Args | Returns |
|---|---|---|
| `engine_status` | none | `{ phase: "starting"\|"ready"\|"error"\|"stopped", url, error, lines }` |
| `take_pending_open` | none | `{ paths: string[], urls: string[] }` (drains launches made before the UI listened) |
| `open_logs_folder` | none | opens the log directory |
| `dialog_open_file` | `{ opts: { title?, filters?: [{name, extensions}], multiple? } }` | `string[] \| null` |
| `dialog_save_file` | `{ opts: { title?, defaultName?, filters? } }` | `string \| null` |
| `secret_set` | `{ key, value }` | |
| `secret_get` | `{ key }` | `string \| null` |
| `secret_delete` | `{ key }` | `boolean` |
| `read_file_base64` | `{ path }` | base64 string; only for paths granted by an open dialog or a launch |
| `save_bytes` | `{ path, dataBase64 }` | writes the file; only the path a save dialog returned, used once, and only for .epub, .docx, .pdf, .novelos, .zip |

Secrets use the service name `Novel OS` and the key as the account name. Keys are limited to
`[A-Za-z0-9._:-]`, 128 characters; values to 16 KiB. Backends: Windows Credential Manager,
macOS Keychain, Linux Secret Service (needs a running keyring such as GNOME Keyring or KWallet).
The web UI (`web/lib/desktop.ts`, `web/lib/desktop-keys.ts`) saves each provider key as
`novelos.connection.<provider>` and sends the engine the set of keys into memory only
(`PUT /api/settings/desktop/session-keys`). The engine keeps them in process memory and never
writes them to its database. The UI sends them again at start-up and after an engine restart.

## Events (window.__TAURI__.event.listen)

| Event | Payload | When |
|---|---|---|
| `novelos:menu` | menu id string | a native menu item that the shell does not handle |
| `novelos:open-files` | `{ paths, urls }` | `.novelos` file or `novelos://` URL launched while running |
| `novelos:engine-status` | `EngineStatus` (as above) | every engine phase change |

Menu ids sent on `novelos:menu`:

| Menu | Ids |
|---|---|
| File | `file.new-book`, `file.open-backup`, `file.import-manuscript`, `file.export-epub`, `file.export-docx`, `file.export-pdf`, `file.settings` |
| Edit | standard (undo, redo, cut, copy, paste, select all) |
| View | `view.zoom-in`, `view.zoom-out`, `view.zoom-reset` (handled by the shell), `view.fullscreen` (shell), `view.toggle-sidebar` |
| Help | `help.docs` (shell opens the docs URL), `help.logs` (shell), `help.about` (shell dialog) |

`file.quit` is handled by the shell. The UI gets the rest.

The web app wraps these in `web/lib/desktop.ts` (no npm package; it uses the globals that
`withGlobalTauri` injects) with browser fallbacks. `bridge.ts` here is the older design note and is
not used by the build.

## File association and deep links

- `.novelos` (backup files): `bundle.fileAssociations` in `tauri.conf.json`.
- `novelos://` scheme: `plugins.deep-link.desktop.schemes`. The installers register it.
  Development on Windows and Linux does not register it automatically.

## Updater keys

The updater plugin is configured with a placeholder endpoint
(`https://updates.example.invalid/...`) and the public key in `tauri.conf.json`. Only the
public key is committed.

The private key was generated locally at:

```
C:\Users\mriga_ijtdono\.tauri\novelos-desktop.key      (private, never commit)
C:\Users\mriga_ijtdono\.tauri\novelos-desktop.key.pub  (public, already in tauri.conf.json)
```

Regenerate with `npx tauri signer generate -w <path> -p ""`. Put the private key content in the
repository secret `TAURI_SIGNING_PRIVATE_KEY` (and the password, if any, in
`TAURI_SIGNING_PRIVATE_KEY_PASSWORD`). Replace the public key in `tauri.conf.json` if you
regenerate. Losing the private key means existing installs cannot receive updates.

Updater artifacts are created only when the secret is set (CI passes
`--config '{"bundle":{"createUpdaterArtifacts":true}}'`), so local builds do not need the key.

## CI (.github/workflows/desktop.yml)

Matrix: Windows x64, macOS arm64, macOS x64, Ubuntu 22.04 x64. Steps: engine sidecar
(`python scripts/build_engine.py --target <triple> --out desktop/src-tauri/binaries`, fails with
a clear message if the script is missing), UI (`npm run build:desktop` in `web/`, which must be
added), `npm run stage-ui`, `tauri build`, artifact upload. The Linux job then launches the
AppImage under `xvfb-run` with the fake engine (`NOVELOS_ENGINE_DEV_SCRIPT`) and requires the log
line `engine ready at`.

Signing is optional and gated on secrets:

| Secret | Effect |
|---|---|
| `TAURI_SIGNING_PRIVATE_KEY` (+ `_PASSWORD`) | updater artifacts are signed |
| `APPLE_CERTIFICATE`, `APPLE_CERTIFICATE_PASSWORD`, `APPLE_SIGNING_IDENTITY`, `APPLE_ID`, `APPLE_PASSWORD`, `APPLE_TEAM_ID` | macOS signing and notarisation (Tauri reads these env vars) |
| `WINDOWS_CERTIFICATE` (base64 PFX), `WINDOWS_CERTIFICATE_PASSWORD` | Windows signCommand via signtool |

Nothing is pushed or released by the workflow itself; it uploads artifacts only.

## Verification status

Tested on Windows 11 (x64) with the fake engine:

- `cargo build`, `cargo clippy` (no warnings) in `src-tauri/`; `desktop.yml` parses as YAML.
- Release build (`npx tauri build --no-bundle`, about 3 to 8 minutes with LTO).
- Start: splash, then the engine reports ready, then the main window loads `/desktop/session` (HTTP 200).
- Close: main window close POSTs shutdown, the engine exits within about 1 s, no leftover processes.
- Crash: engine exit code 3 after 5 s is restarted once; a second crash shows the error dialog.
- Start-up error: `FAKE_ENGINE_FAIL` shows the splash error screen with the message and log lines.
- Installer: see below.

Not verified:

- **Tauri's own NSIS bundle could not be produced on this machine.** `npx tauri build --bundles nsis`
  builds the release exe, then fails while downloading the NSIS toolset
  (`nsis-3.13.zip` from GitHub) with `failed to bundle project: timeout: global`. The download
  itself works with curl (about 22 s for 2.3 MB), so the bundler's timeout is the limit here. Retry
  on a faster network or in CI. Signing and CI are untested for the same reason.
- As a stand-in, an NSIS installer was built by hand with the cached `makensis`
  (`Novel-OS_0.1.0_x64-setup.exe`, 9.8 MB, per-user install to `%LOCALAPPDATA%\Programs\Novel OS`,
  Start Menu shortcut, uninstaller). It installs silently, launches, loads the UI, and uninstalls
  cleanly. It has no file association or deep link registration; use Tauri's bundle for release.
- The release exe is about 6.6 MB. The engine sidecar in the fake build is 7.9 MB
  (PyInstaller onefile, so two processes show up at runtime).
- Not tested: macOS and Linux builds, the Linux smoke test, the single-instance hand-off and
  `.novelos` launches, deep links, updater, menu events, zoom, Copy log button, keychain
  commands (no UI calls them yet).
- The UI build is `npm run build:desktop` in `web/` (a static export into `web/out`).
- The docs URL in `src/menu.rs` (`DOCS_URL`) is a placeholder.
- The bundle identifier `com.novelos.desktop` and the update endpoint are placeholders.
