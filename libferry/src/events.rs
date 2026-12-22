
use super::*;

impl FerryCommon {
  pub fn on_event_menu_click(&self, menu_item_name: MenuItemName) {
    let common_e = FerryEvent::SystemMenuItemClicked{ name: menu_item_name };
    self.on_event(&common_e);
  }

  pub fn on_event<E: AsRef<FerryEvent> + std::fmt::Debug>(&self, event: E) {
    println!("on_event({:?})", event);
  }
}
