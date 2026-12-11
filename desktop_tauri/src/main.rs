#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::net::TcpStream;
use std::process::Command;
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::Duration;
use tauri::{
    menu::{Menu, MenuItem},
    tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent},
    Manager,
};
use tauri_plugin_global_shortcut::{Code, GlobalShortcutExt, Modifiers, Shortcut};

#[cfg(target_os = "windows")]
use std::os::windows::process::CommandExt;

static PINNED: AtomicBool = AtomicBool::new(false);

fn ensure_backend_running() {
    if TcpStream::connect_timeout(&"127.0.0.1:8788".parse().unwrap(), Duration::from_millis(250)).is_ok() {
        return;
    }
    let mut cmd = Command::new("python");
    cmd.args(["-m", "prismvault.server", "--port", "8788"]);
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            cmd.current_dir(dir);
        }
    }
    #[cfg(target_os = "windows")]
    cmd.creation_flags(0x08000000);
    let _ = cmd.spawn();
    for _ in 0..30 {
        if TcpStream::connect_timeout(&"127.0.0.1:8788".parse().unwrap(), Duration::from_millis(200)).is_ok() {
            break;
        }
        std::thread::sleep(Duration::from_millis(150));
    }
}

fn toggle_window(app: &tauri::AppHandle) {
    if let Some(w) = app.get_webview_window("main") {
        if w.is_visible().unwrap_or(true) && w.is_focused().unwrap_or(false) {
            let _ = w.hide();
        } else {
            let _ = w.show();
            let _ = w.unminimize();
            let _ = w.set_focus();
        }
    }
}

fn toggle_pin(app: &tauri::AppHandle) {
    if let Some(w) = app.get_webview_window("main") {
        let next = !PINNED.load(Ordering::Relaxed);
        PINNED.store(next, Ordering::Relaxed);
        let _ = w.set_always_on_top(next);
    }
}

fn main() {
    ensure_backend_running();
    tauri::Builder::default()
        .plugin(
            tauri_plugin_global_shortcut::Builder::new()
                .with_handler(|app, shortcut, event| {
                    if event.state() == tauri_plugin_global_shortcut::ShortcutState::Pressed
                        && shortcut.matches(Modifiers::ALT, Code::Space)
                    {
                        toggle_window(app);
                    }
                })
                .build(),
        )
        .setup(|app| {
            let show_i = MenuItem::with_id(app, "show", "显示 / 隐藏 (Alt+Space)", true, None::<&str>)?;
            let pin_i = MenuItem::with_id(app, "pin", "切换窗口置顶 (Always on Top)", true, None::<&str>)?;
            let quit_i = MenuItem::with_id(app, "quit", "退出 PrismVault", true, None::<&str>)?;
            let menu = Menu::with_items(app, &[&show_i, &pin_i, &quit_i])?;
            let mut tray = TrayIconBuilder::new()
                .menu(&menu)
                .tooltip("棱镜库 · PrismVault (Alt+Space)")
                .on_menu_event(|app, ev| match ev.id.as_ref() {
                    "show" => toggle_window(app),
                    "pin" => toggle_pin(app),
                    "quit" => app.exit(0),
                    _ => {}
                })
                .on_tray_icon_event(|tray, event| {
                    if let TrayIconEvent::Click {
                        button: MouseButton::Left,
                        button_state: MouseButtonState::Up,
                        ..
                    } = event
                    {
                        toggle_window(tray.app_handle());
                    }
                });
            if let Some(icon) = app.default_window_icon() {
                tray = tray.icon(icon.clone());
            }
            let _tray = tray.build(app)?;
            let _ = app.global_shortcut().register(Shortcut::new(Some(Modifiers::ALT), Code::Space));
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("failed to launch PrismVault desktop shell");
}
