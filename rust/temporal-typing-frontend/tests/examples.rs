//! The examples are the Python examples ported, read without a diagnostic,
//! and state the verdict a checker owes each model. With `TANNY` naming a
//! tanny binary, tanny checks them and gives those verdicts.

use std::collections::{BTreeMap, BTreeSet};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicUsize, Ordering};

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

/// Each model's verdict, as `tanny check` prints it, of the document `doc`.
fn verdicts(
    tanny: &str,
    doc: &temporal_typing_frontend::ir::Document,
) -> (BTreeMap<String, String>, String) {
    // tests run in parallel, some on documents of one first file: each call its own folder
    static CALLS: AtomicUsize = AtomicUsize::new(0);
    let dir = std::env::temp_dir().join(format!(
        "temporal-typing-rs-verdicts-{}-{}-{}",
        std::process::id(),
        CALLS.fetch_add(1, Ordering::Relaxed),
        doc.files
            .first()
            .map_or("", |f| f.rsplit('/').next().unwrap_or(f))
    ));
    std::fs::create_dir_all(&dir).unwrap();
    let ir = dir.join("doc.json");
    std::fs::write(&ir, serde_json::to_string(doc).unwrap()).unwrap();
    let out = std::process::Command::new(tanny)
        .arg("check")
        .arg(&ir)
        .output()
        .unwrap();
    std::fs::remove_dir_all(&dir).unwrap();
    let stdout = String::from_utf8_lossy(&out.stdout).into_owned();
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
                    .trim_end_matches(':')
            ),
        };
        got.insert(model, said);
    }
    (got, stdout)
}

#[test]
fn tanny_gives_the_verdicts() {
    let Ok(tanny) = std::env::var("TANNY") else {
        eprintln!("TANNY names no tanny binary: the verdicts are not checked");
        return;
    };
    let (got, stdout) = verdicts(&tanny, &load(&[examples()]));
    let mut want = BTreeMap::new();
    for stem in stems(&examples(), "rs") {
        want.extend(expected(&examples().join(format!("{stem}.rs"))));
    }
    assert_eq!(got, want, "{stdout}");
}

/// With `CHARON` naming Charon and `TANNY` tanny: each example's bodies are
/// rustc's MIR of them, and tanny gives the same verdicts.
#[test]
fn rustc_s_mir_of_the_bodies_gives_the_verdicts() {
    let (Ok(tanny), Ok(charon)) = (std::env::var("TANNY"), std::env::var("CHARON")) else {
        eprintln!("CHARON or TANNY names no binary: the MIR's verdicts are not checked");
        return;
    };
    let dir = std::env::temp_dir().join(format!("temporal-typing-rs-mir-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    for stem in stems(&examples(), "rs") {
        let llbc = dir.join(format!("{stem}.llbc"));
        let out = std::process::Command::new(&charon)
            .arg("cargo")
            .args(temporal_typing_frontend::mir::CHARON_OPTIONS)
            .arg("--dest-file")
            .arg(&llbc)
            .args(["--", "--example", &stem])
            .current_dir(root().join("temporal-typing"))
            .output()
            .unwrap();
        assert!(
            out.status.success(),
            "{stem}: {}",
            String::from_utf8_lossy(&out.stderr)
        );
        let file = examples().join(format!("{stem}.rs"));
        let mut doc = load(std::slice::from_ref(&file));
        let data = temporal_typing_frontend::mir::read(&llbc).unwrap();
        let replaced = temporal_typing_frontend::mir::apply(&mut doc, &data);
        assert!(doc.diagnostics.is_empty(), "{stem}: {:#?}", doc.diagnostics);
        let bodies = doc
            .specs
            .iter()
            .flat_map(|s| &s.actions)
            .filter(|a| a.body.is_some())
            .count()
            + doc.specs.iter().map(|s| s.operators.len()).sum::<usize>()
            + doc.functions.len();
        assert_eq!(replaced, bodies, "{stem}: every body is rustc's");
        let (got, stdout) = verdicts(&tanny, &doc);
        assert_eq!(got, expected(&file), "{stem}: {stdout}");
    }
    std::fs::remove_dir_all(&dir).unwrap();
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

/// With `CHARON` and `TANNY`: tests/mir, each construct whose MIR was once
/// refused or mistranslated, has through rustc's MIR the verdicts and the
/// state counts it has through its source.
#[test]
fn rustc_s_mir_of_the_cases_gives_the_source_s_verdicts_and_counts() {
    let (Ok(tanny), Ok(charon)) = (std::env::var("TANNY"), std::env::var("CHARON")) else {
        eprintln!("CHARON or TANNY names no binary: the MIR's verdicts are not checked");
        return;
    };
    let dir = Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("tests")
        .join("mir");
    let llbc = std::env::temp_dir().join(format!(
        "temporal-typing-mir-cases-{}.llbc",
        std::process::id()
    ));
    let out = std::process::Command::new(&charon)
        .arg("cargo")
        .args(temporal_typing_frontend::mir::CHARON_OPTIONS)
        .arg("--dest-file")
        .arg(&llbc)
        .current_dir(&dir)
        .output()
        .unwrap();
    assert!(
        out.status.success(),
        "{}",
        String::from_utf8_lossy(&out.stderr)
    );
    let file = dir.join("src").join("main.rs");
    let source = load(std::slice::from_ref(&file));
    let mut doc = load(std::slice::from_ref(&file));
    let data = temporal_typing_frontend::mir::read(&llbc).unwrap();
    std::fs::remove_file(&llbc).unwrap();
    let replaced = temporal_typing_frontend::mir::apply(&mut doc, &data);
    assert!(doc.diagnostics.is_empty(), "{:#?}", doc.diagnostics);
    assert_eq!(replaced, 7, "every body is rustc's");
    let (got, mir) = verdicts(&tanny, &doc);
    assert_eq!(got, expected(&file), "{mir}");
    let (_, syn) = verdicts(&tanny, &source);
    let firsts = |t: &str| {
        t.lines()
            .filter(|l| !l.starts_with(' '))
            .map(String::from)
            .collect::<Vec<_>>()
    };
    assert_eq!(firsts(&mir), firsts(&syn));
}

/// A failure whose trace is of a version playback does not read is not
/// played back, and playback says why.
#[test]
fn a_trace_of_another_version_is_not_played_back() {
    let die_hard = root()
        .join("temporal-typing")
        .join("examples")
        .join("die_hard.rs");
    let verdicts = serde_json::json!({"verdicts": [{
        "file": "examples/die_hard.rs", "model": "impl_model", "verdict": "FAIL", "temporal_trace": 1,
        "steps": [{"action": null, "args": {}, "state": {"small": 0, "big": 0}}],
    }]});
    let p = temporal_typing_frontend::playback::playback(&[die_hard], &verdicts).unwrap();
    assert_eq!(
        p.skipped,
        [
            "examples/die_hard.rs::impl_model: its trace is of version 1, and playback reads version 0"
        ]
    );
}

/// With `TANNY`: each failure tanny finds in tests/mir, played back as a
/// test of the code, passes; a counterexample the code does not have fails.
#[test]
fn a_counterexample_played_back_replays_on_the_code() {
    let Ok(tanny) = std::env::var("TANNY") else {
        eprintln!("TANNY names no tanny binary: playback is not checked");
        return;
    };
    let cases = Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("tests")
        .join("mir");
    let dir = std::env::temp_dir().join(format!("temporal-typing-playback-{}", std::process::id()));
    std::fs::create_dir_all(dir.join("src")).unwrap();
    let manifest = std::fs::read_to_string(cases.join("Cargo.toml"))
        .unwrap()
        .replace(
            "../../../temporal-typing",
            &root().join("temporal-typing").display().to_string(),
        );
    std::fs::write(dir.join("Cargo.toml"), manifest).unwrap();
    let main = dir.join("src").join("main.rs");
    let source = std::fs::read_to_string(cases.join("src").join("main.rs")).unwrap();
    std::fs::write(&main, &source).unwrap();
    let ir = dir.join("doc.json");
    std::fs::write(
        &ir,
        serde_json::to_string(&load(std::slice::from_ref(&main))).unwrap(),
    )
    .unwrap();
    let out = std::process::Command::new(&tanny)
        .args(["check", "--json"])
        .arg(&ir)
        .output()
        .unwrap();
    let verdicts: serde_json::Value = serde_json::from_slice(&out.stdout).unwrap();
    // the tests pass of the counterexamples tanny found, and one fails of
    // a counterexample whose last state the code does not reach
    let mut wrong = verdicts.clone();
    for v in wrong["verdicts"].as_array_mut().unwrap() {
        if v["model"] == "modes_model" {
            let last = v["steps"].as_array_mut().unwrap().last_mut().unwrap();
            last["state"]["hits"] = serde_json::json!(4);
        }
    }
    for (verdicts, want) in [
        (&verdicts, "test result: ok. 2 passed; 0 failed"),
        (&wrong, "test result: FAILED. 1 passed; 1 failed"),
    ] {
        let p = temporal_typing_frontend::playback::playback(std::slice::from_ref(&main), verdicts)
            .unwrap();
        assert!(p.skipped.is_empty(), "{:?}", p.skipped);
        let module = &p.modules[&main.display().to_string()];
        std::fs::write(&main, format!("{source}{module}")).unwrap();
        let out = std::process::Command::new(env!("CARGO"))
            .args(["test", "-q"])
            .current_dir(&dir)
            .output()
            .unwrap();
        let text = String::from_utf8_lossy(&out.stdout);
        assert!(
            text.contains(want),
            "{text}{}",
            String::from_utf8_lossy(&out.stderr)
        );
    }
    std::fs::remove_dir_all(&dir).unwrap();
}

/// With `CHARON` and `TANNY`: `cargo temporal` checks an example's models
/// of rustc's MIR, plays a failure back, and refuses a body Charon did not
/// compile.
#[test]
fn cargo_temporal_checks_the_package_s_mir() {
    let (Ok(_), Ok(_)) = (std::env::var("TANNY"), std::env::var("CHARON")) else {
        eprintln!("CHARON or TANNY names no binary: cargo temporal is not checked");
        return;
    };
    let run = |args: &[&str]| {
        let out = std::process::Command::new(env!("CARGO_BIN_EXE_cargo-temporal"))
            .args(args)
            .current_dir(root().join("temporal-typing"))
            .output()
            .unwrap();
        (
            out.status.code(),
            String::from_utf8_lossy(&out.stdout).into_owned(),
        )
    };
    let (code, text) = run(&["temporal", "--playback", "--", "--example", "die_hard"]);
    assert_eq!(code, Some(1), "{text}");
    assert!(
        text.contains("FAIL examples/die_hard.rs::impl_model  invariant not_solved"),
        "{text}"
    );
    assert!(
        text.contains("fn impl_model_fails_invariant_not_solved()"),
        "{text}"
    );
    // the semaphore's bodies are of another example, which Charon did not compile
    let (code, text) = run(&[
        "examples/die_hard.rs",
        "examples/semaphore.rs",
        "--",
        "--example",
        "die_hard",
    ]);
    assert_eq!(code, Some(2), "{text}");
    assert!(
        text.contains("ERROR examples/semaphore.rs::semaphore_model  unsupported"),
        "{text}"
    );
    assert!(text.contains("no MIR of it"), "{text}");
}

/// The bodies are rustc's MIR unless --source: with no Charon, the command
/// refuses, naming both ways, and does not read the source's meaning.
#[test]
fn with_no_charon_the_bodies_are_refused_unless_read_as_written() {
    let run = |args: &[&str]| {
        let out = std::process::Command::new(env!("CARGO_BIN_EXE_temporal-typing"))
            .args(args)
            .env("CHARON", "/no/charon")
            .current_dir(root().join("temporal-typing"))
            .output()
            .unwrap();
        (
            out.status.code(),
            String::from_utf8_lossy(&out.stdout).into_owned(),
            String::from_utf8_lossy(&out.stderr).into_owned(),
        )
    };
    let (code, stdout, stderr) = run(&["examples/hour_clock.rs"]);
    assert_eq!(code, Some(2), "{stdout}");
    assert!(stdout.is_empty(), "{stdout}");
    assert!(
        stderr.contains("make charon") && stderr.contains("--source"),
        "{stderr}"
    );
    let (code, stdout, _) = run(&["--source", "examples/hour_clock.rs"]);
    assert_eq!(code, Some(0), "{stdout}");
    assert!(
        stdout.contains("hour_clock_model: HourClock; 1 action"),
        "{stdout}"
    );
    assert!(!stdout.contains("MIR"), "{stdout}");
}
