#![allow(dead_code, unused)]

use libferry;

pub mod systray;
pub mod window;

pub fn common_main() {
    let args = libferry::cli::parse_cli_args();
    match args.get_command(libferry::cli::CliCommand::TrayIcon) {
        libferry::cli::CliCommand::Help => {
            libferry::cli::print_help_and_exit_process();
        }
        libferry::cli::CliCommand::TrayIcon => {
            if let Err(e) = systray::run_systray() {
                eprintln!("Error in run_systray: {:?}", e);
            }
        }
        libferry::cli::CliCommand::OpenWindow => {
            if let Err(e) = window::open_window() {
                eprintln!("Error in open_window: {:?}", e);
            }
        }
        libferry::cli::CliCommand::Status => {
            std::unimplemented!()
        }
    }
}

/// Re-execute self with different CLI args
pub fn reexecute_self_blocking<I, S>(args: I) -> std::io::Result<std::process::ExitStatus>
where
    I: IntoIterator<Item = S>,
    S: AsRef<std::ffi::OsStr>,
{
    let executable = std::env::current_exe()?;

    std::process::Command::new(executable)
        .args(args)
        .status()
}

/// Re-execute self with different CLI args
pub fn reexecute_self_nonblocking<I, S>(args: I) -> std::io::Result<std::process::Child>
where
    I: IntoIterator<Item = S>,
    S: AsRef<std::ffi::OsStr>,
{
    let executable = std::env::current_exe()?;

    std::process::Command::new(executable)
        .args(args)
        .spawn()
}

/// Decode an embedded PNG into a flat RGBA byte vector.
///
/// Each pixel occupies 4 bytes: [R, G, B, A].
pub fn load_embedded_icon() -> (Vec<u8>, u32, u32) {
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
