//! temporal-typing [--ir] [-q] PATH ...
//!
//! Read the Rust files and directories given, print every diagnostic and a
//! line for each model saying what a checker would check of it; with --ir,
//! print the Temporal IR document instead. Exits 1 when there is an error.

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
    let args: Vec<String> = std::env::args().skip(1).collect();
    let ir = args.iter().any(|a| a == "--ir");
    let quiet = args.iter().any(|a| a == "-q" || a == "--quiet");
    let paths: Vec<PathBuf> = args
        .iter()
        .filter(|a| !a.starts_with('-'))
        .map(PathBuf::from)
        .collect();
    if paths.is_empty() || args.iter().any(|a| a == "-h" || a == "--help") {
        println!("usage: temporal-typing [--ir] [-q] PATH ...");
        return if paths.is_empty() {
            ExitCode::from(2)
        } else {
            ExitCode::SUCCESS
        };
    }
    let doc = load(&paths);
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
    }
    if doc.diagnostics.iter().any(|d| d.severity == "error") {
        ExitCode::from(1)
    } else {
        ExitCode::SUCCESS
    }
}
