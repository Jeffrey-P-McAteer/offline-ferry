
use crate::*;

use std::rc::Rc;
use std::cell::Cell;

use gtk3::StackTransitionType;
use gtk3::Stack;
use gtk3::StackSwitcher;
use gtk3::Separator;
use gtk3::Entry;
use gtk3::Label;
use gtk3::FileChooserNative;
use gtk3::FileChooserAction;
use gtk3::ResponseType;
use gtk3::ListBox;
use gtk3::SelectionMode;
use gtk3::ScrolledWindow;
use gtk3::Button;
use gtk3::Orientation;

use gtk3::prelude::*;

pub fn open_window() -> Result<(), Box<dyn std::error::Error>> {
    let mut fc = libferry::FerryCommon::init();
    fc.register_self_os_pid_u32(std::process::id());

    //gtk3::init()?;

    let app = gtk3::Application::builder()
        .application_id(libferry::FERRY_BUNDLE_ID)
        .build();

    app.connect_activate(|app| {
        // This runs after GApplication startup.
        let window = gtk3::ApplicationWindow::builder()
            .application(app)
            .title("Offline Ferry")
            .default_width(850)
            .default_height(550)
            .build();

        // Main layout
        let root = gtk3::Box::new(Orientation::Vertical, 8);
        root.set_margin_top(12);
        root.set_margin_bottom(12);
        root.set_margin_start(12);
        root.set_margin_end(12);

        // Tab navigation
        let stack = Stack::new();
        stack.set_transition_type(
            StackTransitionType::SlideLeftRight
        );

        let switcher = StackSwitcher::new();
        switcher.set_stack(Some(&stack));

        root.pack_start(&switcher, false, false, 0);
        root.pack_start(
            &Separator::new(Orientation::Horizontal),
            false,
            false,
            0,
        );
        root.pack_start(&stack, true, true, 0);

        // --------------------------------------------------------
        // TAB 1: GENERAL
        // --------------------------------------------------------

        let general = gtk3::Box::new(Orientation::Vertical, 12);
        general.set_margin_top(12);

        general.pack_start(
            &Label::new(Some("User name")),
            false, false, 0,
        );

        let username = Entry::new();
        username.set_placeholder_text(Some("Enter user name"));
        //username.set_text(&data.borrow().username);
        general.pack_start(&username, false, false, 0);

        general.pack_start(
            &Label::new(Some("Configuration file")),
            false, false, 0,
        );

        let file_row = gtk3::Box::new(Orientation::Horizontal, 8);

        let filepath = Entry::new();
        filepath.set_hexpand(true);
        filepath.set_editable(false);
        //filepath.set_text(&data.borrow().file_path);

        let browse = Button::with_label("Browse...");

        file_row.pack_start(&filepath, true, true, 0);
        file_row.pack_start(&browse, false, false, 0);

        general.pack_start(&file_row, false, false, 0);

        stack.add_titled(&general, "general", "General");

        // Username persistence
        {
            //let data = data.clone();

            username.connect_changed(move |entry| {
                //data.borrow_mut().username = entry.text().to_string();
                //save_data(&data);
            });
        }

        // Native file chooser
        {
            //let data = data.clone();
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

                //let data = data.clone();
                let filepath = filepath.clone();

                chooser.connect_response(move |dialog, response| {
                    if response == ResponseType::Accept {
                        if let Some(path) = dialog.filename() {
                            let path = path.to_string_lossy().to_string();

                            filepath.set_text(&path);
                            //data.borrow_mut().file_path = path;
                            //save_data(&data);
                        }
                    }
                });

                chooser.show();
            });
        }

        // --------------------------------------------------------
        // TAB 2: ITEMS
        // --------------------------------------------------------

        let items_page = gtk3::Box::new(Orientation::Vertical, 8);
        items_page.set_margin_top(12);

        let items_layout = gtk3::Box::new(Orientation::Horizontal, 12);
        items_layout.set_vexpand(true);

        // Left side: list and add button
        let left = gtk3::Box::new(Orientation::Vertical, 8);
        left.set_size_request(220, -1);

        let list = ListBox::new();
        list.set_selection_mode(SelectionMode::Single);

        let scroll = ScrolledWindow::new(
            None::<&gtk3::Adjustment>,
            None::<&gtk3::Adjustment>,
        );
        scroll.set_vexpand(true);
        scroll.add(&list);

        let add_button = Button::with_label("+ Add item");

        left.pack_start(
            &Label::new(Some("Items")),
            false, false, 0,
        );
        left.pack_start(&scroll, true, true, 0);
        left.pack_start(&add_button, false, false, 0);

        // Right side: selected item editor
        let right = gtk3::Box::new(Orientation::Vertical, 10);
        right.set_hexpand(true);
        right.set_margin_start(12);

        right.pack_start(
            &Label::new(Some("Item configuration")),
            false, false, 0,
        );

        right.pack_start(
            &Label::new(Some("Name")),
            false, false, 0,
        );

        let item_name = Entry::new();
        right.pack_start(&item_name, false, false, 0);

        right.pack_start(
            &Label::new(Some("Value")),
            false, false, 0,
        );

        let item_value = Entry::new();
        right.pack_start(&item_value, false, false, 0);

        items_layout.pack_start(&left, false, false, 0);
        items_layout.pack_start(
            &Separator::new(Orientation::Vertical),
            false, false, 0,
        );
        items_layout.pack_start(&right, true, true, 0);

        items_page.pack_start(&items_layout, true, true, 0);

        stack.add_titled(&items_page, "items", "Items");

        // Selection tracking
        let selected = Rc::new(Cell::new(-1_i32));

        // Prevent changed callbacks from firing while populating
        // the editor with another item's values.
        let updating = Rc::new(Cell::new(false));

        // Populate list from existing configuration
        // for item in &data.borrow().items {
        //     list.add(&Label::new(Some(&item.name)));
        // }

        // --------------------------------------------------------
        // Editing an item's name
        // --------------------------------------------------------

        {
            //let data = data.clone();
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

                // if let Some(item) =
                //     data.borrow_mut().items.get_mut(index as usize)
                // {
                //     item.name = name.clone();
                // }

                // Update the corresponding visible list entry.
                if let Some(row) = list.row_at_index(index) {
                    if let Some(label) = row.child()
                        .and_downcast::<Label>()
                    {
                        label.set_text(&name);
                    }
                }

                //save_data(&data);
            });
        }

        // --------------------------------------------------------
        // Editing an item's value
        // --------------------------------------------------------

        {
            //let data = data.clone();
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

                // if let Some(item) =
                //     data.borrow_mut().items.get_mut(index as usize)
                // {
                //     item.value = entry.text().to_string();
                // }

                //save_data(&data);
            });
        }

        // --------------------------------------------------------
        // Switching selected list items
        // --------------------------------------------------------

        {
            //let data = data.clone();
            let selected = selected.clone();
            let updating = updating.clone();
            let item_name = item_name.clone();
            let item_value = item_value.clone();

            list.connect_row_selected(move |_, row| {
                // Persist the previous selection before switching.
                //save_data(&data);

                let Some(row) = row else {
                    selected.set(-1);
                    return;
                };

                let index = row.index();

                selected.set(index);

                // let item = data.borrow()
                //     .items
                //     .get(index as usize)
                //     .cloned();

                // if let Some(item) = item {
                //     updating.set(true);

                //     item_name.set_text(&item.name);
                //     item_value.set_text(&item.value);

                //     updating.set(false);
                // }
            });
        }

        // --------------------------------------------------------
        // Creating new list items
        // --------------------------------------------------------

        {
            //let data = data.clone();
            let list = list.clone();

            add_button.connect_clicked(move |_| {
                let item = Item {
                    name: format!(
                        "Item {}",
                        1, //data.borrow().items.len() + 1
                    ),
                    value: String::new(),
                };

                let name = item.name.clone();

                //data.borrow_mut().items.push(item);

                list.add(&Label::new(Some(&name)));

                //save_data(&data);

                // Selecting the new row triggers editor population.
                // if let Some(row) = list.row_at_index(
                //     data.borrow().items.len() as i32 - 1
                // ) {
                //     list.select_row(Some(&row));
                // }
            });
        }

        // Select the first existing item, if present.
        if let Some(row) = list.row_at_index(0) {
            list.select_row(Some(&row));
        }

        // --------------------------------------------------------
        // TAB 3: ABOUT
        // --------------------------------------------------------

        let about = gtk3::Box::new(Orientation::Vertical, 10);
        about.set_margin_top(20);

        about.pack_start(
            &Label::new(Some("My Application")),
            false, false, 0,
        );

        about.pack_start(
            &Label::new(Some(
                concat!("Application version: ", env!("CARGO_PKG_VERSION"))
            )),
            false, false, 0,
        );

        about.pack_start(
            &Label::new(Some(
                &format!(
                    "GTK version: {}.{}.{}",
                    gtk3::major_version(),
                    gtk3::minor_version(),
                    gtk3::micro_version()
                )
            )),
            false, false, 0,
        );

        about.pack_start(
            &Label::new(Some(
                concat!("Package: ", env!("CARGO_PKG_NAME"))
            )),
            false, false, 0,
        );

        stack.add_titled(&about, "about", "About");

        // --------------------------------------------------------
        // Present window
        // --------------------------------------------------------

        window.add(&root);

        // GTK3 widgets are initially hidden.
        window.show_all();
        window.present();
    });


    // GTK3 ApplicationExtManual::run accepts command-line arguments.
    let _ = app.run_with_args::<&str>(&[]);

    Ok(())
}

struct Item {
    name: String,
    value: String,
}
