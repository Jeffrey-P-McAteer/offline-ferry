
pub fn parse_cli_args() -> CliArgs {
  use clap::Parser;
  return CliArgs::parse();
}

pub fn print_help_and_exit_process() -> ! {
  use clap::CommandFactory;
  if let Err(e) = CliArgs::command().print_long_help() {
    eprintln!("Error printing CLI help: {:?}", e);
  }
  std::process::exit(0);
}

#[derive(clap::Parser, Debug)]
#[command(name = "offline-ferry", version, about = "My application")]
pub struct CliArgs {
  /// Command to run
  #[arg(value_enum)]
  pub command: Option<CliCommand>,

  /// Increase verbosity (-v, -vv, -vvv)
  #[arg(short, action = clap::ArgAction::Count)]
  pub verbose: u8,

}

#[derive(Debug, Clone, Copy, PartialEq, Eq, clap::ValueEnum)]
#[value(rename_all = "kebab-case")]
pub enum CliCommand {
    #[value(help = "Print this help text")]
    Help,

    #[value(help = "Run the System Tray GUI application")]
    TrayIcon,

    #[value(help = "Open the main window")]
    OpenWindow,

    #[value(help = "Print the status of all detected Ferry hardware")]
    Status,
}


impl CliArgs {
  pub fn get_command(&self, default_command: CliCommand) -> CliCommand {
    return self.command.unwrap_or(default_command);
  }
}

