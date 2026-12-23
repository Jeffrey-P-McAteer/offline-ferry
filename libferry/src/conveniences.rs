
use super::*;

impl FerryCommon {
  pub fn run_open_main_window_fn(&self) {
    match &self.open_main_window_fn {
      Some(open_main_window_fn) => {
        open_main_window_fn();
      }
      None => {
        eprintln!("Warning: run_open_main_window_fn called and we do not have FerryCommon::open_main_window_fn registered yet!");
      }
    }
  }
}
