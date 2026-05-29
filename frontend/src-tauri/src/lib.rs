use std::process::{Child, Command};
use std::sync::{Arc, Mutex};
use std::time::Duration;
use tauri::Manager;

struct BackendProcess(Arc<Mutex<Option<Child>>>);

fn find_python(app_handle: &tauri::AppHandle) -> Option<String> {
    // prefer the project venv
    let venv_candidates: Vec<std::path::PathBuf> = vec![
        app_handle
            .path()
            .resource_dir()
            .ok()
            .map(|p| p.join("..").join(".venv").join("bin").join("python"))
            .unwrap_or_default(),
        // dev mode: walk up from exe to find .venv
        std::env::current_exe()
            .ok()
            .and_then(|p| {
                let mut dir = p.parent()?.to_path_buf();
                for _ in 0..8 {
                    let candidate = dir.join(".venv").join("bin").join("python");
                    if candidate.exists() {
                        return Some(candidate);
                    }
                    dir = dir.parent()?.to_path_buf();
                }
                None
            })
            .unwrap_or_default(),
    ];

    for candidate in &venv_candidates {
        if candidate.exists() {
            return Some(candidate.to_string_lossy().to_string());
        }
    }

    // fallback to system python
    for candidate in &["python3", "python"] {
        if Command::new(candidate)
            .arg("--version")
            .output()
            .map(|o| o.status.success())
            .unwrap_or(false)
        {
            return Some(candidate.to_string());
        }
    }
    None
}

fn spawn_backend(app_handle: &tauri::AppHandle) -> Option<Child> {
    let python = find_python(app_handle)?;

    // Resolve backend directory relative to the app's resource directory,
    // falling back to the project root for dev mode.
    let backend_dir = app_handle
        .path()
        .resource_dir()
        .ok()
        .map(|p| p.join("backend"))
        .filter(|p| p.exists())
        .unwrap_or_else(|| {
            // dev mode: walk up from the binary to find backend/
            let exe = std::env::current_exe().unwrap_or_default();
            let mut dir = exe.parent().unwrap_or(&exe).to_path_buf();
            for _ in 0..8 {
                let candidate = dir.join("backend");
                if candidate.join("main.py").exists() {
                    return candidate;
                }
                dir = match dir.parent() {
                    Some(p) => p.to_path_buf(),
                    None => break,
                };
            }
            std::env::current_dir().unwrap_or_default().join("backend")
        });

    let child = Command::new(&python)
        .args(["-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", "8000"])
        .current_dir(&backend_dir)
        .spawn()
        .ok()?;

    Some(child)
}

fn wait_for_backend(max_attempts: u32) -> bool {
    for _ in 0..max_attempts {
        if let Ok(resp) = ureq::get("http://127.0.0.1:8000/status").call() {
            if resp.status() == 200 {
                return true;
            }
        }
        std::thread::sleep(Duration::from_millis(500));
    }
    false
}

#[tauri::command]
fn open_file(path: String) -> Result<(), String> {
    #[cfg(target_os = "macos")]
    Command::new("open")
        .arg(&path)
        .spawn()
        .map_err(|e| e.to_string())?;
    #[cfg(target_os = "windows")]
    Command::new("explorer")
        .arg(&path)
        .spawn()
        .map_err(|e| e.to_string())?;
    #[cfg(target_os = "linux")]
    Command::new("xdg-open")
        .arg(&path)
        .spawn()
        .map_err(|e| e.to_string())?;
    Ok(())
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .setup(|app| {
            let handle = app.handle().clone();
            let child = spawn_backend(&handle);
            let process = BackendProcess(Arc::new(Mutex::new(child)));
            app.manage(process);

            // wait for backend in a background thread
            std::thread::spawn(move || {
                let ready = wait_for_backend(60);
                if !ready {
                    eprintln!("[second-brain] Backend did not start in time");
                }
            });

            Ok(())
        })
        .on_window_event(|window, event| {
            if let tauri::WindowEvent::Destroyed = event {
                if let Some(state) = window.try_state::<BackendProcess>() {
                    if let Ok(mut guard) = state.0.lock() {
                        if let Some(child) = guard.as_mut() {
                            let _ = child.kill();
                        }
                    }
                }
            }
        })
        .invoke_handler(tauri::generate_handler![open_file])
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}
