
use super::*;

impl FerryCommon {
  pub fn handle_event_menu_click(&self, menu_item_name: MenuItemName) {
    let common_e = FerryEvent::SystemMenuItemClicked{ name: menu_item_name };
    self.handle_event(&common_e);
  }

  pub fn handle_event<E: AsRef<FerryEvent> + std::fmt::Debug>(&self, event: E) {
    println!("handle_event({:?})", event);
  }
}
