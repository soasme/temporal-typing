//! The examples are the Python examples ported, read without a diagnostic,
//! and state the verdict a checker owes each model. With `TANNY` naming a
//! tanny binary, tanny checks them and gives those verdicts.

use std::collections::{BTreeMap, BTreeSet};
use std::path::{Path, PathBuf};

use temporal_typing_frontend::load;

fn root() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("..")
}

fn examples() -> PathBuf {
    root().join("temporal-typing").join("examples")
}

fn stems(dir: &Path, ext: &str) -> BTreeSet<String> {
    std::fs::read_dir(dir)
        .unwrap()
        .filter_map(|e| {
            let p = e.unwrap().path();
            (p.extension()? == ext).then(|| p.file_stem().unwrap().to_string_lossy().into_owned())
        })
        .collect()
}

/// The `Expected:` lines of an example's doc comment: each model's verdict.
fn expected(file: &Path) -> BTreeMap<String, String> {
    let text = std::fs::read_to_string(file).unwrap();
    let mut out = BTreeMap::new();
    let mut inside = false;
    for line in text.lines().take_while(|l| l.starts_with("//!")) {
        let line = line.trim_start_matches("//!");
        if line.trim() == "Expected:" {
            inside = true;
        } else if inside && line.starts_with("     ") {
            let (model, verdict) = line
                .trim()
                .split_once(": ")
                .unwrap_or_else(|| panic!("not a verdict line: {line}"));
            out.insert(model.to_string(), verdict.to_string());
        } else if inside {
            break;
        }
    }
    assert!(!out.is_empty(), "{} states no verdict", file.display());
    out
}

#[test]
fn are_the_python_examples_ported() {
    assert_eq!(
        stems(&examples(), "rs"),
        stems(&root().join("..").join("examples"), "py")
    );
}

#[test]
fn read_without_a_diagnostic_and_state_a_verdict_for_each_model() {
    let doc = load(&[examples()]);
    assert!(doc.diagnostics.is_empty(), "{:#?}", doc.diagnostics);
    for stem in stems(&examples(), "rs") {
        let file = examples().join(format!("{stem}.rs"));
        let models: BTreeSet<String> = doc
            .models
            .iter()
            .filter(|m| {
                Path::new(&doc.files[m.at.0]).canonicalize().unwrap()
                    == file.canonicalize().unwrap()
            })
            .map(|m| m.name.clone())
            .collect();
        assert_eq!(models, expected(&file).keys().cloned().collect(), "{stem}");
    }
}

#[test]
fn tanny_gives_the_verdicts() {
    let Ok(tanny) = std::env::var("TANNY") else {
        eprintln!("TANNY names no tanny binary: the verdicts are not checked");
        return;
    };
    let dir = std::env::temp_dir().join(format!(
        "temporal-typing-rs-examples-{}",
        std::process::id()
    ));
    std::fs::create_dir_all(&dir).unwrap();
    let ir = dir.join("examples.json");
    std::fs::write(&ir, serde_json::to_string(&load(&[examples()])).unwrap()).unwrap();
    let out = std::process::Command::new(&tanny)
        .arg("check")
        .arg(&ir)
        .output()
        .unwrap();
    std::fs::remove_dir_all(&dir).unwrap();
    let stdout = String::from_utf8_lossy(&out.stdout);
    let mut got = BTreeMap::new();
    for line in stdout.lines().filter(|l| !l.starts_with(' ')) {
        // PASS examples/x.rs::model  ...   or   FAIL examples/x.rs::model  invariant name
        let (verdict, rest) = line.split_once(' ').unwrap();
        let (unit, detail) = rest.split_once("  ").unwrap_or((rest, ""));
        let model = unit.rsplit("::").next().unwrap().to_string();
        let said = match verdict {
            "PASS" => "PASS".to_string(),
            _ => format!(
                "{verdict} {}",
                detail
                    .split_whitespace()
                    .take(2)
                    .collect::<Vec<_>>()
                    .join(" ")
            ),
        };
        got.insert(model, said);
    }
    let mut want = BTreeMap::new();
    for stem in stems(&examples(), "rs") {
        want.extend(expected(&examples().join(format!("{stem}.rs"))));
    }
    assert_eq!(got, want, "{stdout}");
}

#[test]
fn the_readme_s_specification_reads_as_the_example_does() {
    let readme = std::fs::read_to_string(root().join("README.md")).unwrap();
    let block = readme
        .split("```rust\n")
        .nth(1)
        .unwrap()
        .split("```")
        .next()
        .unwrap();
    let dir =
        std::env::temp_dir().join(format!("temporal-typing-rs-readme-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    std::fs::write(dir.join("hour_clock.rs"), block).unwrap();
    let doc = load(std::slice::from_ref(&dir));
    std::fs::remove_dir_all(&dir).unwrap();
    assert!(doc.diagnostics.is_empty(), "{:#?}", doc.diagnostics);
    let example = load(&[examples().join("hour_clock.rs")]);
    let ir = |d: &temporal_typing_frontend::ir::Document| {
        let mut v = serde_json::to_value(&d.specs).unwrap();
        // the places differ: the example has a doc comment
        strip_at(&mut v);
        v
    };
    assert_eq!(ir(&doc), ir(&example));
    assert_eq!(doc.models.len(), 1);
}

fn strip_at(v: &mut serde_json::Value) {
    match v {
        serde_json::Value::Object(m) => {
            m.remove("at");
            m.values_mut().for_each(strip_at);
        }
        serde_json::Value::Array(xs) => xs.iter_mut().for_each(strip_at),
        _ => {}
    }
}
