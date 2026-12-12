# Release checklist

There are two kinds of release. A **source release** is a tag and release notes: do sections 1 to 3 and
10. A **desktop release** also publishes installers: do every section.

Work through the list in order before any version is tagged or published. It names where each
secret lives and what it is for, but it never contains a secret value. Keep values in the
password manager and the CI secret store only.

## 1. Version and changelog

- [ ] Choose the version (see "Versions" in `CONTRIBUTING.md`).
- [ ] Set the same version in all of these: `pyproject.toml`, `server/main.py` (`VERSION`),
      `novel_os/__init__.py` (`__version__`), `web/package.json` and `web/package-lock.json`,
      `desktop/package.json` and `desktop/package-lock.json`, `desktop/src-tauri/tauri.conf.json`,
      `desktop/src-tauri/Cargo.toml` and `desktop/src-tauri/Cargo.lock`.
- [ ] Run `python -m pytest tests/test_version.py`, which checks that they match, and confirm the
      health endpoint (`/api/health`) and the launcher print the new version.
- [ ] In `CHANGELOG.md`, rename `## [Unreleased]` to the version and date, and add its link at the end.

## 2. CI is green on every platform

- [ ] `ci.yml` passed on the release commit: Python 3.10, 3.11 and 3.13; web typecheck, lint, vitest
      and the production build; the Playwright e2e run; the stub eval; the Postgres job; the Docker
      build; `alembic upgrade head` on a fresh SQLite database.
- [ ] `desktop.yml` built all four targets: Windows x64, macOS arm64, macOS x64 and Ubuntu 22.04 x64.
      The Linux job launched the AppImage under `xvfb-run` and found `engine ready at` in the log.
- [ ] Every README GIF still matches the UI. If a screen changed, re-run `scripts/docs/record_gifs.mjs`
      and check the new frames before release.

## 3. Documentation review

- [ ] Counsel has reviewed every freedom-to-operate or licensing note in the docs and the README, and
      the provider list in `docs/PROVIDERS.md` (names, endpoints, and what is marked "not confirmed").
- [ ] The README install and quick-start steps were run on a clean machine for each path: desktop app,
      `python -m novel_os`, and Docker.
- [ ] The documentation URL in `desktop/src-tauri/src/menu.rs` (`DOCS_URL`) points at the real docs,
      not the placeholder.

## 4. Signing keys (desktop updater)

- [ ] The updater private key exists outside the repository (generated with
      `npx tauri signer generate`). Only the public key is committed, in `tauri.conf.json`.
- [ ] CI secret `TAURI_SIGNING_PRIVATE_KEY` holds the private key, and `TAURI_SIGNING_PRIVATE_KEY_PASSWORD`
      holds its password if one is set.
- [ ] A backup of the private key is stored in the password manager. Losing it means installed copies
      can never receive an update, so a new key is a new channel.

## 5. Update endpoint

- [ ] The updater `endpoint` in `tauri.conf.json` is still `https://updates.example.invalid/...`. Replace
      it with the real hosting location before release, and confirm it serves the signed manifest.
- [ ] A test install on the previous version updates to the release candidate and restarts cleanly.

## 6. Bundle identifier decision

- [ ] `com.novelos.desktop` is a placeholder. Decide the final identifier before the first public
      install. The identifier decides the app data folder and the keychain entries, so changing it after
      release moves user data and abandons existing installs.

## 7. macOS: signing and notarisation

- [ ] Secrets set: `APPLE_CERTIFICATE`, `APPLE_CERTIFICATE_PASSWORD`, `APPLE_SIGNING_IDENTITY`,
      `APPLE_ID`, `APPLE_PASSWORD` (an app-specific password), `APPLE_TEAM_ID`.
- [ ] The app and the dmg are signed with a Developer ID certificate and notarised. Check with
      `codesign --verify --deep --strict` and `spctl --assess --type execute` on a clean Mac, and
      staple the ticket.
- [ ] The bundled engine sidecar is signed too, since it is a separate executable.

## 8. Windows: SmartScreen and signing

- [ ] Secrets set: `WINDOWS_CERTIFICATE` (base64 PFX) and `WINDOWS_CERTIFICATE_PASSWORD`, used by the
      signtool command in CI. Timestamp every signature.
- [ ] Both the NSIS and the MSI installers are signed, and the engine sidecar is signed.
- [ ] Install on a clean Windows machine. A new certificate has little SmartScreen reputation, so expect
      a warning at first; say so in the release notes rather than suggesting users bypass it.

## 9. Linux

- [ ] The AppImage, deb and rpm install and launch. The keychain commands need a running Secret Service
      (GNOME Keyring or KWallet); note this in the release notes.

## 10. Publish

- [ ] Tag the release commit on `master` as `v<version>` and create the GitHub release from it, with the
      matching CHANGELOG section as the notes. Say plainly when installers are not included.
- [ ] Desktop release only, after sections 4 to 9: push `desktop-v<version>` to build the installers (the
      workflow uploads artifacts; it does not publish), then attach them and the updater manifest.
- [ ] The `v<version>` tag starts `package.yml`, which tests the Docker image and publishes it as
      `ghcr.io/mrigankad/novelos:<version>` and `latest`. Check that it passed, and update the version in the
      `docker run` commands in `README.md` and `docs/DOCKER.md`.
