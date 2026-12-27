use crate::*;

use std::sync::{Arc, Mutex, atomic::{AtomicBool, Ordering}};

use tray_icon::{TrayIconBuilder, TrayIconEvent, menu::{Menu, IconMenuItem, MenuItem, MenuEvent}};

pub static EXIT_FLAG: AtomicBool = AtomicBool::new(false);

pub fn run_systray() -> Result<(), Box<dyn std::error::Error>> {
    let mut fc = libferry::FerryCommon::init();
    fc.register_self_os_pid_u32(std::process::id());

    let (child_proc_tx, child_proc_rx) = std::sync::mpsc::channel::<std::process::Child>();

    gtk3::init()?;

    std::thread::spawn(move || {
        let mut children: Vec<std::process::Child> = Vec::new();

        loop {
            if EXIT_FLAG.load(Ordering::Relaxed) {
                break;
            }

            // Collect newly spawned children.
            while let Ok(child) = child_proc_rx.try_recv() {
                children.push(child);
            }

            // Reap exited children.
            children.retain_mut(|child| {
                match child.try_wait() {
                    Ok(Some(status)) => {
                        println!(
                            "Child {} exited with code {:?}",
                            child.id(),
                            status.code()
                        );
                        false
                    }
                    Ok(None) => true,
                    Err(e) => {
                        eprintln!("Failed to wait for child {}: {}", child.id(), e);
                        false
                    }
                }
            });

            std::thread::sleep(std::time::Duration::from_millis(1000));
        }

        // Reap remaining children before exiting.
        for mut child in children {
            match child.try_wait() {
                Ok(Some(status)) => {
                    println!(
                        "Child {} exited with code {:?}",
                        child.id(),
                        status.code()
                    );
                }
                Ok(None) => {
                    // Still running. Do not block shutdown.
                }
                Err(e) => {
                    eprintln!("Failed to wait for child {}: {}", child.id(), e);
                }
            }
        }
    });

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
        .with_guid(libferry::FERRY_SYSTRAY_ID_WINGUID)
        .build()
        .expect("Failed to build Tray Icon");

    fc.register_open_main_window_fn(Box::new({
        let child_proc_tx = child_proc_tx.clone();
        move || {
            let child_proc_tx = child_proc_tx.clone();
            glib::MainContext::default().invoke(move || {
                match crate::reexecute_self_nonblocking(["open-window"]) {
                    Ok(child_proc) => {
                        let res = child_proc_tx.send(child_proc);
                        if let Err(e) = res {
                            eprintln!("{:?}", e);
                        }
                    }
                    Err(e) => {
                        eprintln!("{:?}", e);
                    }
                }
            });
        }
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
                EXIT_FLAG.store(true, Ordering::Relaxed);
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
