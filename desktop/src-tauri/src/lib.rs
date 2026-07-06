//! Jarvis Tauri shell.
//!
//! The window is a thin, transparent, decoration-less host for the React UI,
//! which talks to the Python backend over HTTP + WebSocket on 127.0.0.1:8765.
//! The backend is launched separately (`uv run jarvis`).

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_shell::init())
        .run(tauri::generate_context!())
        .expect("error while running Jarvis");
}
