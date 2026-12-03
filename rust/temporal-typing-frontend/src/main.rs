//! temporal-typing [--ir] [-q] [--source | --llbc FILE] PATH ... [-- CARGO_ARGS]
//! temporal-typing --playback VERDICTS PATH ...
//!
//! Read the Rust files and directories given, print every diagnostic and a
//! line for each model saying what a checker would check of it; with --ir,
//! print the Temporal IR document instead. The bodies are rustc's MIR of
//! them: Charon (CHARON, else `charon`) compiles the cargo package of the
//! current directory, `cargo build CARGO_ARGS`, and a body it did not
//! compile is refused. With --llbc, Charon already wrote it to FILE. With
//! --source, the bodies are read as written, with no Charon. Exits 1 when
//! there is an error.
//!
//! With --playback, print a test module replaying each failure of
//! VERDICTS, as `tanny check --json` writes them, on the code: to append to
//! the file it follows the line naming.

use std::path::PathBuf;
use std::process::ExitCode;

use temporal_typing_frontend::ir::Document;
use temporal_typing_frontend::load;

fn plural(n: usize, what: &str) -> String {
    format!("{n} {what}{}", if n == 1 { "" } else { "s" })
}

fn summary(doc: &Document, quiet: bool) -> Vec<String> {
    let place = |at: (usize, usize, usize)| {
        format!(
            "{}:{}",
            doc.files.get(at.0).map_or("?", String::as_str),
            at.1
        )
    };
    let mut out = Vec::new();
    for d in &doc.diagnostics {
        if quiet && d.severity == "warning" {
            continue;
        }
        out.push(format!(
            "{}: {}[{}]: {}",
            place(d.at),
            d.severity,
            d.code,
            d.message
        ));
    }
    for m in &doc.models {
        if quiet
            || m.diagnostics
                .iter()
                .any(|&i| doc.diagnostics[i].severity == "error")
        {
            continue;
        }
        let mut parts = Vec::new();
        if let Some(spec) = doc
            .specs
            .iter()
            .find(|s| Some(&s.qualname) == m.spec.as_ref())
        {
            parts.push(spec.name.clone());
            parts.push(plural(m.actions.len(), "action"));
            if !m.invariants.is_empty() {
                parts.push(format!("invariants {}", m.invariants.join(", ")));
            }
            if !m.properties.is_empty() {
                parts.push(format!("properties {}", m.properties.join(", ")));
            }
        } else if let Some(c) = &m.contract {
            parts.push(format!("contract {}", c.rsplit('.').next().unwrap_or(c)));
        }
        if m.state_constraint.is_some() {
            parts.push("state constraint".into());
        }
        if m.action_constraint.is_some() {
            parts.push("action constraint".into());
        }
        if !m.symmetry.is_empty() {
            parts.push(format!("symmetry of {}", m.symmetry.join(", ")));
        }
        out.push(format!("{}: {}: {}", place(m.at), m.name, parts.join("; ")));
    }
    let errors = doc
        .diagnostics
        .iter()
        .filter(|d| d.severity == "error")
        .count();
    let contracts = doc
        .functions
        .iter()
        .filter(|f| !f.requires.is_empty() || !f.ensures.is_empty())
        .count();
    out.push(format!(
        "{}: {}, {}, {}; {}, {}",
        plural(doc.files.len(), "file"),
        plural(doc.specs.len(), "specification"),
        plural(contracts, "contract"),
        plural(doc.models.len(), "model"),
        plural(errors, "error"),
        plural(doc.diagnostics.len() - errors, "warning"),
    ));
    out
}

fn main() -> ExitCode {
    let all: Vec<String> = std::env::args().skip(1).collect();
    let (args, cargo) = match all.iter().position(|a| a == "--") {
        Some(i) => (all[..i].to_vec(), all[i + 1..].to_vec()),
        None => (all, Vec::new()),
    };
    let source = args.iter().any(|a| a == "--source");
    let ir = args.iter().any(|a| a == "--ir");
    let quiet = args.iter().any(|a| a == "-q" || a == "--quiet");
    let value_of = |flag: &str| {
        args.iter()
            .position(|a| a == flag)
            .and_then(|i| args.get(i + 1))
            .map(PathBuf::from)
    };
    let llbc = value_of("--llbc");
    let playback = value_of("--playback");
    let paths: Vec<PathBuf> = args
        .iter()
        .enumerate()
        .filter(|(i, a)| {
            !a.starts_with('-')
                && (*i == 0 || !["--llbc", "--playback"].contains(&args[i - 1].as_str()))
        })
        .map(|(_, a)| PathBuf::from(a))
        .collect();
    if let (Some(verdicts), false) = (&playback, paths.is_empty()) {
        return replay(verdicts, &paths);
    }
    if paths.is_empty() || args.iter().any(|a| a == "-h" || a == "--help") {
        println!(
            "usage: temporal-typing [--ir] [-q] [--source | --llbc FILE] PATH ... [-- CARGO_ARGS]\n       temporal-typing --playback VERDICTS PATH ..."
        );
        return if paths.is_empty() {
            ExitCode::from(2)
        } else {
            ExitCode::SUCCESS
        };
    }
    let mut doc = load(&paths);
    let mut from_mir = None;
    let data = match (source, llbc) {
        (true, _) => None,
        (false, Some(llbc)) => Some(temporal_typing_frontend::mir::read(&llbc)),
        (false, None) => Some(temporal_typing_frontend::mir::compile(&cargo).map_err(|e| {
            format!("{e}\nCharon at commit 64152f2 (`make charon`) compiles the bodies; --source reads them as written")
        })),
    };
    if let Some(data) = data {
        match data {
            Ok(data) => {
                from_mir = Some(temporal_typing_frontend::mir::apply(&mut doc, &data));
            }
            Err(e) => {
                eprintln!("temporal-typing: {e}");
                return ExitCode::from(2);
            }
        }
    }
    if ir {
        match serde_json::to_string(&doc) {
            Ok(s) => println!("{s}"),
            Err(e) => {
                eprintln!("temporal-typing: {e}");
                return ExitCode::from(2);
            }
        }
    } else {
        for line in summary(&doc, quiet) {
            println!("{line}");
        }
        match from_mir {
            Some(1) => println!("1 body is rustc's MIR"),
            Some(n) => println!("{n} bodies are rustc's MIR"),
            None => {}
        }
    }
    if doc.diagnostics.iter().any(|d| d.severity == "error") {
        ExitCode::from(1)
    } else {
        ExitCode::SUCCESS
    }
}

/// Print the test module replaying each failure of the verdicts' file.
fn replay(verdicts: &std::path::Path, paths: &[PathBuf]) -> ExitCode {
    let json = match std::fs::read_to_string(verdicts)
        .map_err(|e| e.to_string())
        .and_then(|t| serde_json::from_str(&t).map_err(|e| e.to_string()))
    {
        Ok(j) => j,
        Err(e) => {
            eprintln!("temporal-typing: {}: {e}", verdicts.display());
            return ExitCode::from(2);
        }
    };
    match temporal_typing_frontend::playback::playback(paths, &json) {
        Ok(p) => {
            for s in p.skipped {
                eprintln!("temporal-typing: not replayed: {s}");
            }
            for (file, module) in p.modules {
                println!("// {file}{module}");
            }
            ExitCode::SUCCESS
        }
        Err(e) => {
            eprintln!("temporal-typing: {e}");
            ExitCode::from(1)
        }
    }
}
