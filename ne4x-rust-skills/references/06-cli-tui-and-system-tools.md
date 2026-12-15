# CLI, TUI, and System Tools Engineering

Testable CLI architecture (`main.rs` + `lib.rs`), `clap` v4 derive modeling, streaming `BufRead` without newline loss, TUI state machines (`ratatui`), and deterministic `assert_cmd` + `insta` verification.

## Table of Contents
1. [CLI Architecture (`main.rs` + `lib.rs`)](#1-cli-architecture-mainrs--librs)
2. [Argument Parsing with `clap` Derive](#2-argument-parsing-with-clap-derive)
3. [Streaming I/O, UTF-8 Safety, and `BrokenPipe`](#3-streaming-io-utf-8-safety-and-brokenpipe)
4. [TUI Engineering (`ratatui` + Panic-Safe Terminal + `TestBackend`)](#4-tui-engineering-ratatui--panic-safe-terminal--testbackend)
5. [Exit Codes, Signals, Progress Output, and Environment Safety](#5-exit-codes-signals-progress-output-and-environment-safety)
6. [End-to-End CLI Testing (`assert_cmd`, `predicates`, `insta`)](#6-end-to-end-cli-testing-assert_cmd-predicates-insta)

---

## 1. CLI Architecture (`main.rs` + `lib.rs`)

Keep `src/main.rs` minimal and untestable-code-free so integration tests and library callers share the exact application pipeline:

```rust
// src/main.rs
use std::process::ExitCode;

fn main() -> ExitCode {
    if let Err(err) = my_cli::run() {
        eprintln!("error: {err:#}");
        return ExitCode::FAILURE;
    }
    ExitCode::SUCCESS
}
```

```rust
// src/lib.rs
use anyhow::Result;
use clap::Parser;
use std::io::{self, BufRead, Write};

pub fn run() -> Result<()> {
    let args = Cli::parse();
    let stdout = io::stdout();
    let mut writer = io::BufWriter::new(stdout.lock());
    execute(args, &mut writer)?;
    writer.flush()?;
    Ok(())
}

pub fn execute(args: Cli, out: &mut impl Write) -> Result<()> {
    let _ = (args, out);
    Ok(())
}
```

**Why this matters:** Injecting `&mut dyn BufRead` / `&mut impl Write` lets unit tests verify streaming logic in microseconds without spawning subprocesses, while `assert_cmd` verifies binary flags, exit codes, and `STDIN`/`STDERR` contracts end-to-end.

---

## 2. Argument Parsing with `clap` Derive

- Use `#[derive(Parser, Debug)]` with `#[command(version, about, long_about = None)]`.
- Support environment variable fallbacks cleanly (`#[arg(long, env = "MY_API_KEY")]`).
- Use `ValueEnum` for fixed flag choices (never raw strings with manual `match` + fallback panic).
- Separate `Subcommand` enums per action and group shared flags with `#[command(flatten)]`.

```rust
use clap::{Args, Parser, Subcommand, ValueEnum};
use std::path::PathBuf;

#[derive(Parser, Debug)]
#[command(version, about = "Fast structured log inspector")]
pub struct Cli {
    #[arg(short, long, global = true)]
    pub verbose: bool,

    #[command(subcommand)]
    pub command: Command,
}

#[derive(Subcommand, Debug)]
pub enum Command {
    Scan(ScanArgs),
}

#[derive(Args, Debug)]
pub struct ScanArgs {
    #[arg(value_name = "FILE", default_value = "-")]
    pub input: String,

    #[arg(long, value_enum, default_value_t = OutputFormat::Text)]
    pub format: OutputFormat,

    #[arg(long)]
    pub out: Option<PathBuf>,
}

#[derive(ValueEnum, Clone, Copy, Debug, Eq, PartialEq)]
pub enum OutputFormat {
    Text,
    Json,
}
```

---

## 3. Streaming I/O, UTF-8 Safety, and `BrokenPipe`

1. **Unify `STDIN` (`"-"`) and file inputs via `Box<dyn BufRead>`:**
   ```rust
   use std::fs::File;
   use std::io::{self, BufRead, BufReader};

   pub fn open_input(path: &str) -> io::Result<Box<dyn BufRead>> {
       match path {
           "-" => Ok(Box::new(BufReader::new(io::stdin().lock()))),
           p => Ok(Box::new(BufReader::new(File::open(p)?))),
       }
   }
   ```
2. **Preserve `\n` / `\r\n` and avoid per-line allocations:** `BufRead::lines()` strips `\n` and `\r\n` and allocates a new `String` per line. Reuse a single `Vec<u8>` buffer with `read_until(b'\n', &mut buf)` and `buf.clear()`, converting non-UTF-8 bytes safely with `String::from_utf8_lossy` (or Rust 1.99+ `String::from_utf8_lossy_owned`).
3. **Handle `ErrorKind::BrokenPipe` cleanly:** When users pipe CLI output (`my_cli scan big.log | head -n 5`), `stdout` closes early and returns `BrokenPipe`. Treat `BrokenPipe` as normal exit `0` rather than printing an error or panicking via `println!`.

```rust
use std::io::{self, BufRead, ErrorKind, Write};

pub fn copy_numbered_lines(reader: &mut dyn BufRead, out: &mut impl Write) -> io::Result<()> {
    let mut buf = Vec::with_capacity(4096);
    let mut line_no = 1usize;

    loop {
        buf.clear();
        let bytes_read = reader.read_until(b'\n', &mut buf)?;
        if bytes_read == 0 {
            break;
        }
        let text = String::from_utf8_lossy(&buf);
        if let Err(err) = write!(out, "{line_no:6}\t{text}") {
            if err.kind() == ErrorKind::BrokenPipe {
                return Ok(());
            }
            return Err(err);
        }
        line_no += 1;
    }
    Ok(())
}
```

---

## 4. TUI Engineering (`ratatui` + Panic-Safe Terminal + `TestBackend`)

When building interactive terminal UIs (`ratatui` + `crossterm`) or terminal parsers:
- **Panic hook / `DropGuard` terminal restoration is mandatory:** Leaving raw mode or the alternate screen active on panic corrupts the user's shell. Use `ratatui::init()` / `ratatui::restore()` (which installs a panic-restoring hook) or an explicit `Drop` guard.
- **Event loop decoupling:** Keep the UI thread responsive by offloading slow network/disk work onto Tokio/worker threads communicating through a bounded `mpsc` channel.
- **Headless state & rendering tests (`TestBackend`):** Keep application state and rendering pure so unit tests verify layout and key handling deterministically without a TTY.

```rust
use ratatui::{
    backend::TestBackend,
    widgets::{Block, Borders, Paragraph},
    Frame, Terminal,
};

#[derive(Default)]
pub struct AppState {
    pub items_processed: usize,
    pub should_quit: bool,
}

pub enum Action {
    Tick,
    Quit,
}

pub fn reduce(state: &mut AppState, action: Action) {
    match action {
        Action::Tick => state.items_processed += 1,
        Action::Quit => state.should_quit = true,
    }
}

pub fn render(frame: &mut Frame, state: &AppState) {
    let text = format!("Processed: {}", state.items_processed);
    let widget = Paragraph::new(text).block(Block::default().borders(Borders::ALL).title("Status"));
    frame.render_widget(widget, frame.area());
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn renders_processed_count_headlessly() {
        let mut state = AppState::default();
        reduce(&mut state, Action::Tick);
        let backend = TestBackend::new(40, 5);
        let mut terminal = Terminal::new(backend).unwrap();
        terminal.draw(|f| render(f, &state)).unwrap();
        let buffer = terminal.backend().buffer();
        let content: String = buffer.content().iter().map(|c| c.symbol()).collect();
        assert!(content.contains("Processed: 1"));
    }
}
```

---

## 5. Exit Codes, Signals, Progress Output, and Environment Safety

- **Unix `sysexits` / structured `ExitCode`:** `0` success, `1` runtime/IO error, `2` CLI usage/parse error (handled automatically by `clap`).
- **Stream separation (`stdout` vs `stderr`):** Send primary data and `--format json` payloads ONLY to `stdout`; send human progress spinners (`indicatif` targeting `ProgressDrawTarget::stderr()`), logs, and warnings to `stderr` (`std::io::IsTerminal::is_terminal()` to disable ANSI colors/spinners when piped).
- **Never call `std::env::set_var` / `remove_var` in multi-threaded tools:** In Edition 2024 these are `unsafe fn` due to OS `getenv` data races. Pass `Command::env(k, v)` on child processes instead of mutating the parent process environment.

---

## 6. End-to-End CLI Testing (`assert_cmd`, `predicates`, `insta`)

```rust
// tests/cli.rs
use assert_cmd::Command;
use predicates::prelude::*;

#[test]
fn reads_stdin_and_outputs_expected_text() {
    Command::cargo_bin("my_cli")
        .unwrap()
        .args(["scan", "-"])
        .write_stdin("alpha\nbeta\n")
        .assert()
        .success()
        .stdout(predicate::str::contains("alpha"));
}

#[test]
fn fails_cleanly_on_missing_file() {
    Command::cargo_bin("my_cli")
        .unwrap()
        .args(["scan", "does-not-exist.log"])
        .assert()
        .failure()
        .stderr(predicate::str::contains("does-not-exist.log"));
}
```
- Pair `assert_cmd` with `tempfile::TempDir` for filesystem isolation and `insta::assert_snapshot!` for complex CLI tables and `--help` output regression checks.

### CLI Output Formatting & Snapshot Testing (`insta`)
When CLI subcommands emit complex human-readable tables or `--help` text, pair `assert_cmd` with `insta::assert_snapshot!` so unintended flag or layout regressions fail immediately in `cargo test` (`cargo insta review` updates approved snapshots):

```rust
#[test]
fn help_output_matches_snapshot() {
    let out = assert_cmd::Command::cargo_bin("my_cli")
        .unwrap()
        .arg("--help")
        .output()
        .unwrap();
    assert!(out.status.success());
    insta::assert_snapshot!(String::from_utf8_lossy(&out.stdout));
}
```
