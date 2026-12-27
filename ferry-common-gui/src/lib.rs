#![allow(dead_code, unused)]

use libferry;

use std::sync::{Arc, Mutex};

use gtk4::prelude::*;
//use gio::prelude::*;
//use gio::prelude::Cast;
use tray_icon::{TrayIconBuilder, TrayIconEvent, menu::{Menu, IconMenuItem, MenuItem, MenuEvent}};

pub fn common_main() {
    let args = libferry::cli::parse_cli_args();
    match args.get_command(libferry::cli::CliCommand::TrayIcon) {
        libferry::cli::CliCommand::Help => {
            libferry::cli::print_help_and_exit_process();
        }
        libferry::cli::CliCommand::TrayIcon => {
            if let Err(e) = run_systray() {
                eprintln!("Error in run_systray: {:?}", e);
            }
        }
        libferry::cli::CliCommand::OpenWindow => {
            if let Err(e) = open_window() {
                eprintln!("Error in open_window: {:?}", e);
            }
        }
        libferry::cli::CliCommand::Status => {

        }

    }
}

fn run_systray() -> Result<(), Box<dyn std::error::Error>> {
    let mut fc = libferry::FerryCommon::init();
    fc.register_self_os_pid_u32(std::process::id());

    gtk3::init()?;

    // if let Err(e) = gtk4::init() {
    //     eprintln!("gtk4 {:?}", e);
    //     return;
    // }

    // let app = gtk4::Application::builder()
    //             .application_id(libferry::FERRY_BUNDLE_ID)
    //             .build();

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
            // Grab the default Application reference
            if let Some(maybe_app) = gio::Application::default() {
                if let Ok(app) = maybe_app.downcast::<gtk4::Application>() {
                    open_or_activate_main_window(&app);
                }
            }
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

    // app.connect_activate(|app| {
    //     // Initialize your application.
    // });

    // // GTK runtime handles events and sleeps efficiently when idle.
    // app.run();

    Ok(())
}

fn open_window() -> Result<(), Box<dyn std::error::Error>> {

    Ok(())
}

fn open_or_activate_main_window(app: &gtk4::Application) {
    let window = gtk4::ApplicationWindow::builder()
        .application(app)
        .title("My Application")
        .default_width(850)
        .default_height(550)
        .build();
    /*
    // Icon should be available in the current GTK icon theme.
    window.set_icon_name(Some("applications-system"));

    // Main layout
    let root = GtkBox::new(Orientation::Vertical, 8);
    root.set_margin_top(12);
    root.set_margin_bottom(12);
    root.set_margin_start(12);
    root.set_margin_end(12);

    // Tab navigation
    let stack = Stack::new();
    stack.set_transition_type(
        gtk::StackTransitionType::SlideLeftRight
    );

    let switcher = StackSwitcher::new();
    switcher.set_stack(Some(&stack));

    root.append(&switcher);
    root.append(&Separator::new(Orientation::Horizontal));
    root.append(&stack);

    // --------------------------------------------------------
    // TAB 1: GENERAL
    // --------------------------------------------------------

    let general = GtkBox::new(Orientation::Vertical, 12);
    general.set_margin_top(12);

    general.append(&Label::new(Some("User name")));

    let username = Entry::new();
    username.set_placeholder_text(Some("Enter user name"));
    username.set_text(&data.borrow().username);
    general.append(&username);

    general.append(&Label::new(Some("Configuration file")));

    let file_row = GtkBox::new(Orientation::Horizontal, 8);

    let filepath = Entry::new();
    filepath.set_hexpand(true);
    filepath.set_editable(false);
    filepath.set_text(&data.borrow().file_path);

    let browse = Button::with_label("Browse...");

    file_row.append(&filepath);
    file_row.append(&browse);
    general.append(&file_row);

    stack.add_titled(&general, Some("general"), "General");

    // Username persistence
    {
        let data = data.clone();

        username.connect_changed(move |entry| {
            data.borrow_mut().username = entry.text().to_string();
            save_data(&data);
        });
    }

    // Native file chooser
    {
        let data = data.clone();
        let filepath = filepath.clone();
        let window = window.clone();

        browse.connect_clicked(move |_| {
            let chooser = FileChooserNative::new(
                Some("Select configuration file"),
                Some(&window),
                FileChooserAction::Open,
                Some("Select"),
                Some("Cancel"),
            );

            let data = data.clone();
            let filepath = filepath.clone();

            chooser.connect_response(move |dialog, response| {
                if response == ResponseType::Accept {
                    if let Some(file) = dialog.file() {
                        if let Some(path) = file.path() {
                            let path = path.to_string_lossy().to_string();

                            filepath.set_text(&path);
                            data.borrow_mut().file_path = path;
                            save_data(&data);
                        }
                    }
                }
            });

            chooser.show();
        });
    }

    // --------------------------------------------------------
    // TAB 2: ITEMS
    // --------------------------------------------------------

    let items_page = GtkBox::new(Orientation::Vertical, 8);
    items_page.set_margin_top(12);

    let items_layout = GtkBox::new(Orientation::Horizontal, 12);
    items_layout.set_vexpand(true);

    // Left side: list and add button
    let left = GtkBox::new(Orientation::Vertical, 8);
    left.set_size_request(220, -1);

    let list = ListBox::new();
    list.set_selection_mode(gtk::SelectionMode::Single);

    let scroll = ScrolledWindow::new();
    scroll.set_vexpand(true);
    scroll.set_child(Some(&list));

    let add_button = Button::with_label("+ Add item");

    left.append(&Label::new(Some("Items")));
    left.append(&scroll);
    left.append(&add_button);

    // Right side: selected item editor
    let right = GtkBox::new(Orientation::Vertical, 10);
    right.set_hexpand(true);
    right.set_margin_start(12);

    right.append(&Label::new(Some("Item configuration")));

    right.append(&Label::new(Some("Name")));
    let item_name = Entry::new();
    right.append(&item_name);

    right.append(&Label::new(Some("Value")));
    let item_value = Entry::new();
    right.append(&item_value);

    items_layout.append(&left);
    items_layout.append(&Separator::new(Orientation::Vertical));
    items_layout.append(&right);

    items_page.append(&items_layout);

    stack.add_titled(&items_page, Some("items"), "Items");

    // Selection tracking
    let selected = Rc::new(Cell::new(-1_i32));

    // Prevent changed callbacks from firing while populating
    // the editor with another item's values.
    let updating = Rc::new(Cell::new(false));

    // Populate list from existing configuration
    for item in &data.borrow().items {
        list.append(&Label::new(Some(&item.name)));
    }

    // --------------------------------------------------------
    // Editing an item's name
    // --------------------------------------------------------

    {
        let data = data.clone();
        let selected = selected.clone();
        let updating = updating.clone();
        let list = list.clone();

        item_name.connect_changed(move |entry| {
            if updating.get() {
                return;
            }

            let index = selected.get();
            if index < 0 {
                return;
            }

            let name = entry.text().to_string();

            if let Some(item) =
                data.borrow_mut().items.get_mut(index as usize)
            {
                item.name = name.clone();
            }

            // Update the corresponding visible list entry.
            if let Some(row) = list.row_at_index(index) {
                if let Some(label) = row.child()
                    .and_downcast::<Label>()
                {
                    label.set_text(&name);
                }
            }

            save_data(&data);
        });
    }

    // --------------------------------------------------------
    // Editing an item's value
    // --------------------------------------------------------

    {
        let data = data.clone();
        let selected = selected.clone();
        let updating = updating.clone();

        item_value.connect_changed(move |entry| {
            if updating.get() {
                return;
            }

            let index = selected.get();
            if index < 0 {
                return;
            }

            if let Some(item) =
                data.borrow_mut().items.get_mut(index as usize)
            {
                item.value = entry.text().to_string();
            }

            save_data(&data);
        });
    }

    // --------------------------------------------------------
    // Switching selected list items
    // --------------------------------------------------------

    {
        let data = data.clone();
        let selected = selected.clone();
        let updating = updating.clone();
        let item_name = item_name.clone();
        let item_value = item_value.clone();

        list.connect_row_selected(move |_, row| {
            // Persist the previous selection before switching.
            save_data(&data);

            let Some(row) = row else {
                selected.set(-1);
                return;
            };

            let index = row.index();

            selected.set(index);

            let item = data.borrow()
                .items
                .get(index as usize)
                .cloned();

            if let Some(item) = item {
                updating.set(true);

                item_name.set_text(&item.name);
                item_value.set_text(&item.value);

                updating.set(false);
            }
        });
    }

    // --------------------------------------------------------
    // Creating new list items
    // --------------------------------------------------------

    {
        let data = data.clone();
        let list = list.clone();

        add_button.connect_clicked(move |_| {
            let item = Item {
                name: format!(
                    "Item {}",
                    data.borrow().items.len() + 1
                ),
                value: String::new(),
            };

            let name = item.name.clone();

            data.borrow_mut().items.push(item);

            list.append(&Label::new(Some(&name)));

            save_data(&data);

            // Selecting the new row triggers editor population.
            if let Some(row) = list.row_at_index(
                data.borrow().items.len() as i32 - 1
            ) {
                list.select_row(Some(&row));
            }
        });
    }

    // Select the first existing item, if present.
    if let Some(row) = list.row_at_index(0) {
        list.select_row(Some(&row));
    }

    // --------------------------------------------------------
    // TAB 3: ABOUT
    // --------------------------------------------------------

    let about = GtkBox::new(Orientation::Vertical, 10);
    about.set_margin_top(20);

    about.append(&Label::new(Some("My Application")));
    about.append(&Label::new(Some(
        concat!("Application version: ", env!("CARGO_PKG_VERSION"))
    )));
    about.append(&Label::new(Some(
        &format!(
            "GTK version: {}.{}.{}",
            gtk::major_version(),
            gtk::minor_version(),
            gtk::micro_version()
        )
    )));
    about.append(&Label::new(Some(
        concat!("Package: ", env!("CARGO_PKG_NAME"))
    )));

    stack.add_titled(&about, Some("about"), "About");

    // --------------------------------------------------------
    // Present window
    // --------------------------------------------------------

    window.set_child(Some(&root));*/
    window.present();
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
