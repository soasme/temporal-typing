//! cargo temporal [--playback] [PATH ...] [-- CARGO_ARGS]
//!
//! As `cargo kani`: check the temporal-typing models of the cargo package
//! of the current directory, each body as rustc compiles it. Charon
//! (`CHARON`, else `charon`) compiles the package as `cargo build
//! CARGO_ARGS` does; the front-end reads the specifications of each PATH
//! (else the example `--example` names, else `src`); tanny (`TANNY`, else
//! `tanny`) checks them. A body Charon did not compile is refused. With
//! --playback, print after the verdicts each failure as a test that
//! replays it on the code. Exits as tanny does, or 2.

use std::path::PathBuf;
use std::process::{Command, ExitCode};

use temporal_typing_frontend::{load, mir, playback};

fn main() -> ExitCode {
    let mut all: Vec<String> = std::env::args().skip(1).collect();
    // cargo runs `cargo-temporal temporal ARGS`
    if all.first().map(String::as_str) == Some("temporal") {
        all.remove(0);
    }
    let (args, cargo) = match all.iter().position(|a| a == "--") {
        Some(i) => (all[..i].to_vec(), all[i + 1..].to_vec()),
        None => (all, Vec::new()),
    };
    if args.iter().any(|a| a == "-h" || a == "--help") {
        println!("usage: cargo temporal [--playback] [PATH ...] [-- CARGO_ARGS]");
        return ExitCode::SUCCESS;
    }
    let replay = args.iter().any(|a| a == "--playback");
    let mut paths: Vec<PathBuf> = args
        .iter()
        .filter(|a| !a.starts_with('-'))
        .map(PathBuf::from)
        .collect();
    if paths.is_empty() {
        paths = match cargo.iter().position(|a| a == "--example") {
            Some(i) => match cargo.get(i + 1) {
                Some(name) => vec![PathBuf::from("examples").join(format!("{name}.rs"))],
                None => return fail("--example names no example"),
            },
            None => vec![PathBuf::from("src")],
        };
    }
    let data = match mir::compile(&cargo) {
        Ok(d) => d,
        Err(e) => return fail(&e),
    };
    let mut doc = load(&paths);
    mir::apply_all(&mut doc, &data);
    let dir = std::env::temp_dir().join(format!("cargo-temporal-{}", std::process::id()));
    if let Err(e) = std::fs::create_dir_all(&dir) {
        return fail(&e.to_string());
    }
    let ir = dir.join("doc.json");
    let written = serde_json::to_string(&doc)
        .map_err(|e| e.to_string())
        .and_then(|t| std::fs::write(&ir, t).map_err(|e| e.to_string()));
    if let Err(e) = written {
        return fail(&e);
    }
    let tanny = std::env::var("TANNY").unwrap_or_else(|_| "tanny".into());
    let code = check(&tanny, &ir, replay, &paths);
    let _ = std::fs::remove_dir_all(&dir);
    code
}

/// tanny's verdicts of the document `ir`, and with `replay` each failure's
/// test.
fn check(tanny: &str, ir: &std::path::Path, replay: bool, paths: &[PathBuf]) -> ExitCode {
    let status = match Command::new(tanny).arg("check").arg(ir).status() {
        Ok(s) => s,
        Err(e) => return fail(&format!("{tanny}: {e}")),
    };
    if replay {
        let out = match Command::new(tanny)
            .args(["check", "--json"])
            .arg(ir)
            .output()
        {
            Ok(o) => o,
            Err(e) => return fail(&format!("{tanny}: {e}")),
        };
        let verdicts = match serde_json::from_slice(&out.stdout) {
            Ok(v) => v,
            Err(e) => return fail(&format!("{tanny} check --json: {e}")),
        };
        match playback::playback(paths, &verdicts) {
            Ok(p) => {
                for s in p.skipped {
                    eprintln!("cargo temporal: not replayed: {s}");
                }
                for (file, module) in p.modules {
                    println!("// {file}{module}");
                }
            }
            Err(e) => return fail(&e),
        }
    }
    ExitCode::from(
        status
            .code()
            .and_then(|c| u8::try_from(c).ok())
            .unwrap_or(2),
    )
}

fn fail(message: &str) -> ExitCode {
    eprintln!("cargo temporal: {message}");
    ExitCode::from(2)
}
