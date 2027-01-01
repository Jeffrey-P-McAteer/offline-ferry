#![allow(dead_code, unused)]

use std::num::NonZero;

pub mod events;
pub mod register_fns;
pub mod conveniences;
pub mod cli;

/// Keep in sync with publisher.py Config
pub const FERRY_BUNDLE_ID: &'static str = "com.jmcateer.ferry";
pub const FERRY_MAIN_WINDOW_ID: &'static str = "com.jmcateer.ferry.MainWindow";
pub const FERRY_SYSTRAY_ID: &'static str = "com.jmcateer.ferry.SystemTray";
pub const FERRY_SYSTRAY_ID_WINGUID: u128 = 0xff00ff00ff00ff00ff00ff00ff00ff00 as u128;
/**
 * Common data which all Ferry implementations use; this is OS-agnostic and the various frontends
 * send common events into this structure to be processed.
 **/
pub struct FerryCommon {
  /// Injected by frontends early, used to self-identify or use for OS message-sharing purposes
  pub self_os_pid: Option<NonZero<u64>>,
  /// Injected by frontends to allow the library to request the main window be drawn
  pub open_main_window_fn: Option<Box<dyn Fn() + Send + Sync>>,
  /// Storage space for frontends who want to hold OS or GUI framework-specific structs. Frontend is responsible for calling .downcast_*<T>() and handling all threading details.
  pub frontend_userdata_0: Option<Box<dyn std::any::Any + Send + Sync>>,
  pub frontend_userdata_1: Option<Box<dyn std::any::Any + Send + Sync>>,
  pub frontend_userdata_2: Option<Box<dyn std::any::Any + Send + Sync>>,

}

impl FerryCommon {
  pub fn init() -> FerryCommon {
    FerryCommon {
      self_os_pid: None,
      open_main_window_fn: None,
      frontend_userdata_0: None,
      frontend_userdata_1: None,
      frontend_userdata_2: None,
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

#[derive(Debug,Clone,serde::Serialize, serde::Deserialize)]
pub enum IpcMsg {
  #[serde(rename = "1")]
  QuitAllFerryProcesses,

  #[serde(rename = "2")]
  FocusMainWindow,

}

