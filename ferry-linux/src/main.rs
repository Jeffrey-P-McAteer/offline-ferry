#![allow(dead_code, unused)]

use libferry;

use std::sync::{Arc, Mutex};

use tray_icon::{TrayIconBuilder, TrayIconEvent, menu::{Menu, IconMenuItem, MenuItem, MenuEvent}};

fn main() {
    let mut fc = libferry::FerryCommon::init();

    fc.register_self_os_pid_u32(std::process::id());

    if let Err(e) = gtk::init() {
        eprintln!("{:?}", e);
        return;
    }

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
        .with_icon(ferry_icon)
        .build()
        .unwrap();

    fc.register_open_main_window_fn(Box::new(|| {
        println!("TODO open windoew");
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
                gtk::main_quit();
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

    // GTK runtime handles events and sleeps efficiently when idle.
    gtk::main();

}


/// Decode an embedded PNG into a flat RGBA byte vector.
///
/// Each pixel occupies 4 bytes: [R, G, B, A].
fn load_embedded_icon() -> (Vec<u8>, u32, u32) {
    const PNG_DATA: &[u8] = include_bytes!("../../graphics/icon.png");

    let image = image::load_from_memory_with_format(
        PNG_DATA,
        image::ImageFormat::Png,
    )
    .expect("Failed to decode embedded PNG");

    let rgba = image.into_rgba8();

    let (width, height) = rgba.dimensions();
    let pixels: Vec<u8> = rgba.into_raw();

    (pixels, width, height)
}
