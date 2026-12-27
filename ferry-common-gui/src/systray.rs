use crate::*;

use std::sync::{Arc, Mutex};

use tray_icon::{TrayIconBuilder, TrayIconEvent, menu::{Menu, IconMenuItem, MenuItem, MenuEvent}};

pub fn run_systray() -> Result<(), Box<dyn std::error::Error>> {
    let mut fc = libferry::FerryCommon::init();
    fc.register_self_os_pid_u32(std::process::id());

    gtk3::init()?;

    let (icon_rgba, icon_w, icon_h) = load_embedded_icon();

    let title_icon = tray_icon::menu::Icon::from_rgba(
        icon_rgba.clone(), icon_w, icon_h
    ).expect("Failed to decode RGBA pixels");

    let title = IconMenuItem::new("Ferry", true, Some(title_icon), None);
    let quit = MenuItem::new("Quit", true, None);

    // Save IDs before moving on
    let title_id = title.id().clone();
    let quit_id = quit.id().clone();

    let mut tray_menu = Menu::new();
    tray_menu.append(&title).unwrap();
    tray_menu.append(&quit).unwrap();

    let ferry_icon = tray_icon::Icon::from_rgba(
        icon_rgba, icon_w, icon_h
    ).expect("Failed to decode RGBA pixels");

    let tray_icon = TrayIconBuilder::new()
        .with_menu(Box::new(tray_menu))
        .with_tooltip("Ferry")
        .with_menu_on_left_click(true)
        .with_menu_on_right_click(true)
        .with_icon(ferry_icon)
        .with_guid(123456 as u128 /* TODO make a better one, dynamically avoiding other app GUIDs - Windows only requirement */)
        .build()
        .expect("Failed to build Tray Icon");

    fc.register_open_main_window_fn(Box::new(|| {
        glib::MainContext::default().invoke(move || {
            crate::reexecute_self_nonblocking(["open-window"]);
        });
    }));

    let fc = Arc::new(Mutex::new(fc));

    let fc_menu = Arc::clone(&fc);

    MenuEvent::set_event_handler(Some(Arc::new(move |event| {
        let fc = Arc::clone(&fc_menu);

        let title_id = title_id.clone();
        let quit_id = quit_id.clone();

        // Schedule work on the GTK main context.
        glib::MainContext::default().invoke(move || {
            let mut fc = fc.lock().unwrap();

            if event.id == title_id {
                fc.handle_event_menu_click(libferry::MenuItemName::Open);
            } else if event.id == quit_id {
                fc.handle_event_menu_click(libferry::MenuItemName::Exit);
                std::process::exit(0);
            } else {
                println!("Unknown menu event: {:?}", event);
            }
        });
    })));

    let fc_tray = Arc::clone(&fc);

    TrayIconEvent::set_event_handler(Some(move |event| {
        let fc = Arc::clone(&fc_tray);

        glib::MainContext::default().invoke(move || {
            println!("Tray event: {:?}", event);
        });
    }));

    tray_icon.set_visible(true).expect("Could not set tray_icon visible");

    // Runs system tray event loop
    gtk3::main();

    Ok(())
}
