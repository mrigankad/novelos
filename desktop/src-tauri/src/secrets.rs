//! OS keychain access: Windows Credential Manager, macOS Keychain, Linux Secret Service.
//!
//! All secrets live under one service name; `key` is the account name. Keys are
//! limited to [A-Za-z0-9._:-], at most 128 characters. Values are capped at 16 KiB.

use keyring::Entry;

const SERVICE: &str = "Novel OS";
const MAX_KEY: usize = 128;
const MAX_VALUE: usize = 16 * 1024;

fn entry(key: &str) -> Result<Entry, String> {
    let valid = !key.is_empty()
        && key.len() <= MAX_KEY
        && key.chars().all(|c| c.is_ascii_alphanumeric() || matches!(c, '.' | '_' | ':' | '-'));
    if !valid {
        return Err("invalid secret key".into());
    }
    Entry::new(SERVICE, key).map_err(|e| e.to_string())
}

/// Store or replace a secret.
#[tauri::command]
pub async fn secret_set(key: String, value: String) -> Result<(), String> {
    if value.len() > MAX_VALUE {
        return Err("secret value is too large".into());
    }
    entry(&key)?.set_password(&value).map_err(|e| e.to_string())
}

/// Read a secret. Resolves to null when none is stored.
#[tauri::command]
pub async fn secret_get(key: String) -> Result<Option<String>, String> {
    match entry(&key)?.get_password() {
        Ok(value) => Ok(Some(value)),
        Err(keyring::Error::NoEntry) => Ok(None),
        Err(e) => Err(e.to_string()),
    }
}

/// Delete a secret. Resolves to false when there was nothing to delete.
#[tauri::command]
pub async fn secret_delete(key: String) -> Result<bool, String> {
    match entry(&key)?.delete_credential() {
        Ok(()) => Ok(true),
        Err(keyring::Error::NoEntry) => Ok(false),
        Err(e) => Err(e.to_string()),
    }
}
