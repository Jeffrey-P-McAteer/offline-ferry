#![allow(dead_code, unused)]

use std::num::NonZero;

pub mod events;
pub mod register_fns;

/**
 * Common data which all Ferry implementations use; this is OS-agnostic and the various frontends
 * send common events into this structure to be processed.
 **/
pub struct FerryCommon {
  /// Injected by frontends early, used to self-identify or use for OS message-sharing purposes
  pub self_os_pid: Option<NonZero<u64>>,
  /// Injected by frontends to allow the library to request the main window be drawn
  pub open_main_window_fn: Option<Box<dyn Fn() + Send + Sync>>,

}

impl FerryCommon {
  pub fn init() -> FerryCommon {
    FerryCommon {
      self_os_pid: None,
      open_main_window_fn: None,
    }
  }
}


#[derive(Debug,Clone)]
pub enum FerryEvent {
  USBDeviceConnected { os_id: u64, friendly_id: String },
  USBDeviceDisconnected { os_id: u64, friendly_id: String },
  SystemMenuItemClicked { name: MenuItemName },
}

#[derive(Debug,Clone)]
pub enum MenuItemName {
  Open,
  Exit
}


impl AsRef<FerryEvent> for FerryEvent {
    fn as_ref(&self) -> &FerryEvent {
        &self
    }
}
impl AsRef<MenuItemName> for MenuItemName {
    fn as_ref(&self) -> &MenuItemName {
        &self
    }
}


