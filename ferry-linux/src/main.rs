
use libferry;

use tray_icon::{TrayIconBuilder, TrayIconEvent, menu::{Menu, MenuEvent}};

fn main() {
    println!("Hello, world!");
    if let Err(e) = gtk::init() {
        eprintln!("{:?}", e);
        return;
    }
    let tray_menu = Menu::new();
    let (icon_rgba, icon_w, icon_h) = load_embedded_icon();
    let tray_icon = TrayIconBuilder::new()
        .with_menu(Box::new(tray_menu))
        .with_tooltip("system-tray - tray icon library!")
        .with_icon(tray_icon::Icon::from_rgba(
            icon_rgba, icon_w, icon_h
        ).expect("Failed to decode RGBA pixels"))
        .build()
        .unwrap();

    tray_icon.set_visible(true).expect("Could not set visible");

    loop {
        while gtk::events_pending() {
            gtk::main_iteration();
        }

        if let Ok(event) = TrayIconEvent::receiver().try_recv() {
            println!("{:?}", event);
        }

        if let Ok(event) = MenuEvent::receiver().try_recv() {
            println!("menu event: {:?}", event);
        }

        std::thread::sleep(std::time::Duration::from_millis(10));
    }
}


/// Decode an embedded PNG into a flat RGBA byte vector.
///
/// Each pixel occupies 4 bytes: [R, G, B, A].
fn load_embedded_icon() -> (Vec<u8>, u32, u32) {
    use image::{ImageFormat, RgbaImage};
    use std::io::Cursor;

    const PNG_DATA: &[u8] = include_bytes!("../../graphics/icon.png");

    let image = image::load_from_memory_with_format(
        PNG_DATA,
        ImageFormat::Png,
    )
    .expect("Failed to decode embedded PNG");

    let rgba = image.into_rgba8();

    let (width, height) = rgba.dimensions();
    let pixels: Vec<u8> = rgba.into_raw();

    (pixels, width, height)
}
