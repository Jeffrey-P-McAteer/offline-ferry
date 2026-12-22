use super::*;

impl FerryCommon {
  pub fn register_self_os_pid_u32(&mut self, os_pid: u32) {
    match NonZero::new(os_pid) {
      Some(os_pid) => {
        self.register_self_os_pid(os_pid.into());
      }
      None => {
        eprintln!("WARNING: os_pid={:?} when we expect non-zero value.", os_pid);
      }
    }
  }
  pub fn register_self_os_pid(&mut self, os_pid: NonZero<u64>) {
    self.self_os_pid = Some(os_pid);
  }
}
