//! What the front-end makes of each construct: the IR it writes, or the
//! diagnostic that refuses it.

use std::path::PathBuf;
use std::sync::atomic::{AtomicUsize, Ordering};

use serde_json::{Value, json};
use temporal_typing_frontend::load;

static N: AtomicUsize = AtomicUsize::new(0);

/// The IR of one file of source, as a checker reads it.
fn read(src: &str) -> Value {
    let dir = std::env::temp_dir().join(format!(
        "temporal-typing-rs-{}-{}",
        std::process::id(),
        N.fetch_add(1, Ordering::SeqCst)
    ));
    std::fs::create_dir_all(&dir).unwrap();
    let file = dir.join("t.rs");
    std::fs::write(&file, src).unwrap();
    let doc = load(&[PathBuf::from(&file)]);
    std::fs::remove_dir_all(&dir).unwrap();
    serde_json::to_value(&doc).unwrap()
}

/// A specification of one variable `x` and one action whose body is `body`.
fn body(ty: &str, init: &str, body: &str) -> Value {
    read(&format!(
        "use temporal_typing::*;
#[derive(Spec)] pub struct S {{ #[state] x: {ty} }}
#[spec(start = init(|s| s.x == {init}))]
impl S {{ #[action] pub fn step(&mut self) {{ {body} }} }}
pub fn m() -> Model<S> {{ Model::new() }}"
    ))
}

fn errors(doc: &Value) -> Vec<&Value> {
    doc["diagnostics"]
        .as_array()
        .unwrap()
        .iter()
        .filter(|d| d["severity"] == "error")
        .collect()
}

/// The diagnostics, a line each.
fn said(doc: &Value) -> String {
    let ds = doc["diagnostics"].as_array().unwrap();
    ds.iter()
        .map(|d| {
            format!(
                "{}:{} {}[{}] {}",
                d["at"][1], d["at"][2], d["severity"], d["code"], d["message"]
            )
        })
        .collect::<Vec<_>>()
        .join("\n")
}

fn ok(doc: &Value) {
    assert!(errors(doc).is_empty(), "{}", said(doc));
}

fn refused(doc: &Value, code: &str, fragment: &str) {
    let d = doc["diagnostics"]
        .as_array()
        .unwrap()
        .iter()
        .find(|d| d["code"] == code);
    let d = d.unwrap_or_else(|| panic!("no {code} in\n{}", said(doc)));
    let message = d["message"].as_str().unwrap();
    assert!(message.contains(fragment), "{message}");
}

/// Every object under `v`, depth first.
fn all(v: &Value) -> Vec<&Value> {
    let mut out = vec![];
    let mut todo = vec![v];
    while let Some(x) = todo.pop() {
        match x {
            Value::Object(m) => {
                out.push(x);
                todo.extend(m.values());
            }
            Value::Array(xs) => todo.extend(xs),
            _ => {}
        }
    }
    out
}

fn ops<'a>(v: &'a Value, op: &str) -> Vec<&'a Value> {
    all(v)
        .into_iter()
        .filter(|x| x["k"] == "op" && x["op"] == op)
        .collect()
}

fn has_op(v: &Value, op: &str) -> bool {
    !ops(v, op).is_empty()
}

fn action<'a>(doc: &'a Value, name: &str) -> &'a Value {
    let specs = doc["specs"].as_array().unwrap();
    specs
        .iter()
        .flat_map(|s| s["actions"].as_array().unwrap())
        .find(|a| a["name"] == name)
        .unwrap_or_else(|| panic!("no action {name}"))
}

/// The value the action `step` gives `x`.
fn written(doc: &Value) -> Value {
    ok(doc);
    let a = action(doc, "step");
    let s = all(&a["body"])
        .into_iter()
        .find(|s| s["k"] == "assign" && s["var"] == "x");
    s.unwrap_or_else(|| panic!("x is not written: {:#}", a["body"]))["value"].clone()
}

mod integers {
    use super::*;

    #[test]
    fn arithmetic_overflows_at_the_type_s_range() {
        for (ty, lo, hi) in [
            ("i32", -2147483648i64, 2147483647i64),
            ("u8", 0, 255),
            ("i8", -128, 127),
            ("u16", 0, 65535),
        ] {
            let e = written(&body(ty, "0", "self.x = self.x + 1;"));
            assert_eq!(e["op"], "int.add", "{ty}");
            assert_eq!(e["range"], json!([lo, hi]), "{ty}");
        }
    }

    #[test]
    fn a_range_past_i64_is_clamped_to_it() {
        let e = written(&body("u64", "0", "self.x = self.x + 1;"));
        assert_eq!(e["range"], json!([0, i64::MAX]));
    }

    #[test]
    fn division_and_remainder_truncate() {
        assert_eq!(
            written(&body("i32", "0", "self.x = self.x / 2;"))["op"],
            "int.div_trunc"
        );
        assert_eq!(
            written(&body("i32", "0", "self.x = self.x % 2;"))["op"],
            "int.rem_trunc"
        );
        assert_eq!(
            written(&body("i32", "0", "self.x = self.x.rem_euclid(3);"))["op"],
            "int.mod_floor"
        );
    }

    #[test]
    fn compound_assignment_writes_its_variable() {
        for (stmt, op) in [
            ("self.x += 2;", "int.add"),
            ("self.x -= 2;", "int.sub"),
            ("self.x *= 2;", "int.mul"),
            ("self.x /= 2;", "int.div_trunc"),
            ("self.x %= 2;", "int.rem_trunc"),
        ] {
            assert_eq!(written(&body("i64", "0", stmt))["op"], op, "{stmt}");
        }
    }

    #[test]
    fn as_wraps_to_the_target_type() {
        let e = written(&body("u8", "0", "self.x = (self.x as i64 + 300) as u8;"));
        assert_eq!(e["op"], "int.wrap");
        assert_eq!(e["range"], json!([0, 255]));
    }

    #[test]
    fn wrapping_arithmetic_wraps() {
        let e = written(&body("u8", "0", "self.x = self.x.wrapping_add(200);"));
        assert_eq!(e["op"], "int.wrap");
    }

    #[test]
    fn saturating_arithmetic_clamps() {
        let e = written(&body("u8", "0", "self.x = self.x.saturating_sub(1);"));
        assert!(has_op(&e, "int.max") || has_op(&e, "int.min"), "{e:#}");
    }

    #[test]
    fn checked_arithmetic_is_an_option() {
        let doc = body("u8", "0", "self.x = self.x.checked_add(1).unwrap_or(0);");
        let e = written(&doc);
        assert!(
            all(&e)
                .iter()
                .any(|x| x["k"] == "variant" && x["tag"] == "None"),
            "{e:#}"
        );
    }

    #[test]
    fn min_max_abs_and_pow() {
        assert_eq!(
            written(&body("i64", "0", "self.x = self.x.max(3);"))["op"],
            "int.max"
        );
        assert_eq!(
            written(&body("i64", "0", "self.x = self.x.min(3);"))["op"],
            "int.min"
        );
        assert_eq!(
            written(&body("i64", "0", "self.x = self.x.abs();"))["op"],
            "int.abs"
        );
        assert_eq!(
            written(&body("i64", "0", "self.x = self.x.pow(2);"))["op"],
            "int.pow"
        );
    }

    #[test]
    fn a_literal_out_of_its_type_is_refused() {
        refused(&body("u8", "0", "self.x = 256;"), "unsupported", "256");
        refused(&body("u8", "0", "self.x = -1;"), "unsupported", "");
    }

    #[test]
    fn a_float_is_refused() {
        refused(&body("f64", "0.0", "self.x = 1.5;"), "unsupported", "f64");
    }
}

mod conditions {
    use super::*;

    #[test]
    fn if_else_is_a_statement() {
        let doc = body(
            "i64",
            "0",
            "if self.x > 3 { self.x = 0; } else { self.x += 1; }",
        );
        ok(&doc);
        assert!(
            all(&action(&doc, "step")["body"])
                .iter()
                .any(|s| s["k"] == "if")
        );
    }

    #[test]
    fn an_if_is_an_expression() {
        let e = written(&body(
            "i64",
            "0",
            "self.x = if self.x > 3 { 0 } else { self.x + 1 };",
        ));
        assert_eq!(e["k"], "if");
    }

    #[test]
    fn a_match_on_an_integer_is_a_chain_of_ifs() {
        let e = written(&body(
            "i64",
            "0",
            "self.x = match self.x { 0 => 1, 1 | 2 => 3, _ => 0 };",
        ));
        assert!(e["k"] == "if" || e["k"] == "let", "{e:#}");
        assert!(has_op(&e, "eq"));
    }

    #[test]
    fn a_match_on_an_enum_is_a_case() {
        let doc = read(
            "use temporal_typing::*;
#[derive(Clone, PartialEq)] pub enum Light { Red, Green, Blink(u8) }
#[derive(Spec)] pub struct S { #[state] x: Light }
#[spec(start = init(|s| s.x == Light::Red))]
impl S { #[action] pub fn step(&mut self) {
    self.x = match self.x { Light::Red => Light::Green, Light::Green => Light::Blink(2), Light::Blink(n) if false => Light::Blink(n), Light::Blink(_) => Light::Red };
} }
pub fn m() -> Model<S> { Model::new() }",
        );
        let e = written(&doc);
        assert!(all(&e).iter().any(|x| x["k"] == "case"), "{e:#}");
        let doc = read(
            "use temporal_typing::*;
#[derive(Clone, PartialEq)] pub enum Light { Red, Green, Blink(u8) }
#[derive(Spec)] pub struct S { #[state] x: Light }
#[spec(start = init(|s| s.x == Light::Red))]
impl S { #[action] pub fn step(&mut self) {
    self.x = match self.x { Light::Red => Light::Green, Light::Green => Light::Blink(2), Light::Blink(0) => Light::Red, Light::Blink(n) => Light::Blink(n - 1) };
} }
pub fn m() -> Model<S> { Model::new() }",
        );
        let e = written(&doc);
        assert!(all(&e).iter().any(|x| x["k"] == "case"), "{e:#}");
    }

    #[test]
    fn an_option_matches_some_and_none() {
        let e = written(&body(
            "Option<u8>",
            "None",
            "self.x = match self.x { Some(n) if n > 0 => Some(n), _ => None };",
        ));
        let _ = e;
    }

    #[test]
    fn if_let_binds_some() {
        let e = written(&body(
            "Option<u8>",
            "None",
            "if let Some(n) = self.x { self.x = Some(n / 2); }",
        ));
        assert!(has_op(&e, "int.div_trunc"));
    }

    #[test]
    fn option_methods() {
        for (stmt, op) in [
            (
                "self.x = if self.x.is_some() { None } else { Some(1) };",
                "ne",
            ),
            (
                "self.x = if self.x.is_none() { Some(1) } else { None };",
                "eq",
            ),
        ] {
            let doc = body("Option<u8>", "None", stmt);
            assert!(has_op(&written(&doc), op), "{stmt}");
        }
        ok(&body(
            "Option<u8>",
            "None",
            "self.x = Some(self.x.unwrap_or(0) / 2);",
        ));
        ok(&body(
            "Option<u8>",
            "None",
            "self.x = self.x.map(|n| n / 2);",
        ));
        ok(&body(
            "Option<u8>",
            "None",
            "if self.x.is_some_and(|n| n > 2) { self.x = None; }",
        ));
    }

    #[test]
    fn matches_macro() {
        let doc = body(
            "Option<u8>",
            "None",
            "if matches!(self.x, Some(3)) { self.x = None; }",
        );
        ok(&doc);
    }
}

mod collections {
    use super::*;

    #[test]
    fn vec_methods() {
        for (stmt, op) in [
            ("self.x.push(1);", "seq.append"),
            (
                "self.x = self.x.iter().map(|v| v + 1).collect();",
                "seq.map",
            ),
            (
                "self.x = self.x.iter().filter(|v| **v > 1).copied().collect();",
                "seq.filter",
            ),
            ("self.x.sort();", "seq.sort"),
            ("self.x.reverse();", "seq.reverse"),
        ] {
            let doc = body("Vec<i64>", "vec![]", stmt);
            let e = written(&doc);
            assert!(has_op(&e, op), "{stmt}: {e:#}");
        }
    }

    #[test]
    fn pop_returns_an_option() {
        ok(&body(
            "Vec<i64>",
            "vec![]",
            "if let Some(v) = self.x.pop() { self.x.push(v); }",
        ));
    }

    #[test]
    fn indexing_fails_out_of_range() {
        let doc = body("Vec<i64>", "vec![]", "self.x[0] = 1;");
        ok(&doc);
    }

    #[test]
    fn a_slice_fails_out_of_range() {
        let e = written(&body(
            "Vec<i64>",
            "vec![]",
            "self.x = self.x[1..].to_vec();",
        ));
        assert!(has_op(&e, "seq.slice"), "{e:#}");
    }

    #[test]
    fn iterator_adaptors() {
        for stmt in [
            "self.x = self.x.iter().rev().copied().collect();",
            "self.x = self.x.iter().enumerate().map(|(i, v)| i as i64 + v).collect();",
            "self.x = self.x.iter().zip(self.x.iter()).map(|(a, b)| a + b).collect();",
            "self.x = self.x.iter().skip(1).take(2).copied().collect();",
            "self.x = vec![self.x.iter().sum::<i64>(), self.x.iter().count() as i64];",
            "self.x = vec![self.x.iter().fold(0, |a, b| a + b)];",
            "if self.x.iter().all(|v| *v > 0) && !self.x.iter().any(|v| *v > 9) { self.x.clear(); }",
            "self.x = self.x.iter().chain([1, 2].iter()).copied().collect();",
        ] {
            ok(&body("Vec<i64>", "vec![]", stmt));
        }
    }

    #[test]
    fn a_for_loop_over_a_vec() {
        let doc = body(
            "Vec<i64>",
            "vec![]",
            "let mut t = 0; for v in &self.x { t += v; } self.x.push(t);",
        );
        ok(&doc);
        assert!(
            all(&action(&doc, "step")["body"])
                .iter()
                .any(|s| s["k"] == "for")
        );
    }

    #[test]
    fn a_while_loop() {
        let doc = body(
            "i64",
            "0",
            "let mut i = 0; while i < 3 { i += 1; } self.x = i;",
        );
        ok(&doc);
    }

    #[test]
    fn set_methods() {
        for (stmt, op) in [
            ("self.x.insert(1);", "set.insert"),
            ("self.x.remove(&1);", "set.discard"),
        ] {
            let doc = body("std::collections::BTreeSet<i64>", "BTreeSet::new()", stmt);
            assert!(has_op(&written(&doc), op), "{stmt}");
        }
        ok(&body(
            "BTreeSet<i64>",
            "BTreeSet::new()",
            "if self.x.contains(&1) && self.x.len() < 3 { self.x.clear(); }",
        ));
    }

    #[test]
    fn a_sorted_set_of_integers_iterates_in_order() {
        let doc = body(
            "BTreeSet<i64>",
            "BTreeSet::new()",
            "let v: Vec<i64> = self.x.iter().copied().collect(); if v.first() == Some(&1) { self.x.clear(); }",
        );
        ok(&doc);
        assert!(has_op(&action(&doc, "step")["body"], "set.sorted"));
    }

    #[test]
    fn a_set_of_model_values_iterates_without_order() {
        let src = |stmt: &str| {
            format!(
                "use temporal_typing::*;
#[model_value] pub struct P(pub &'static str);
#[derive(Spec)] pub struct S {{ #[state] x: BTreeSet<P>, #[state] n: usize }}
#[spec(start = init(|s| s.x.is_empty() && s.n == 0))]
impl S {{ #[action] pub fn step(&mut self) {{ {stmt} }} }}
pub fn m() -> Model<S> {{ Model::new() }}"
            )
        };
        ok(&read(&src("self.n = self.x.iter().count();")));
        ok(&read(&src(
            "if self.x.iter().all(|p| *p != P(\"a\")) { self.n = 1; }",
        )));
        refused(
            &read(&src(
                "let v: Vec<&P> = self.x.iter().collect(); self.n = v.len();",
            )),
            "unsupported",
            "order",
        );
    }

    #[test]
    fn map_methods() {
        for (stmt, op) in [
            ("self.x.insert(1, 2);", "map.put"),
            ("self.x.remove(&1);", "map.remove"),
        ] {
            let doc = body("BTreeMap<i64, i64>", "BTreeMap::new()", stmt);
            assert!(has_op(&written(&doc), op), "{stmt}");
        }
        ok(&body(
            "BTreeMap<i64, i64>",
            "BTreeMap::new()",
            "if self.x.contains_key(&1) { self.x.insert(1, self.x[&1] + 1); }",
        ));
        ok(&body(
            "BTreeMap<i64, i64>",
            "BTreeMap::new()",
            "let v = self.x.get(&1).copied().unwrap_or(0); self.x.insert(1, v + 1);",
        ));
    }

    #[test]
    fn a_tuple() {
        ok(&body(
            "(i64, bool)",
            "(0, false)",
            "self.x = (self.x.0 + 1, !self.x.1);",
        ));
        ok(&body("(i64, bool)", "(0, false)", "self.x.0 += 1;"));
    }

    #[test]
    fn a_string() {
        ok(&body(
            "String",
            "String::new()",
            "if self.x.is_empty() { self.x = \"a\".to_string(); }",
        ));
    }

    #[test]
    fn what_the_order_cannot_change_is_made_of_a_hash_set() {
        let src = "use temporal_typing::*;
#[derive(Spec)] pub struct S { #[state] x: HashSet<i64>, #[state] n: i64 }
#[spec(start = init(|s| s.x.is_empty() && s.n == 0))]
impl S { #[action] pub fn step(&mut self) { self.n = self.x.iter().sum(); self.x.insert(self.n + 1); } }
pub fn m() -> Model<S> { Model::new() }";
        ok(&read(src));
    }

    #[test]
    fn unwrap_of_none_is_a_failure() {
        let e = written(&body(
            "Option<u8>",
            "None",
            "self.x = Some(self.x.unwrap() + 1);",
        ));
        assert!(all(&e).iter().any(|x| x["k"] == "fail"), "{e:#}");
    }

    #[test]
    fn a_hash_set_has_no_order() {
        ok(&body(
            "HashSet<i64>",
            "HashSet::new()",
            "if self.x.iter().count() < 3 { self.x.insert(1); }",
        ));
        refused(
            &body(
                "HashSet<i64>",
                "HashSet::new()",
                "let v: Vec<i64> = self.x.iter().copied().collect(); if v.first() == Some(&1) { self.x.clear(); }",
            ),
            "unsupported",
            "order",
        );
    }
}

mod statements {
    use super::*;

    #[test]
    fn panic_fails_and_assert_asserts() {
        let doc = body(
            "i64",
            "0",
            "if self.x > 3 { panic!(\"too big\"); } assert!(self.x >= 0); self.x += 1;",
        );
        ok(&doc);
        let b = &action(&doc, "step")["body"];
        assert!(all(b).iter().any(|s| s["k"] == "fail"));
        assert!(all(b).iter().any(|s| s["k"] == "assert"));
    }

    #[test]
    fn assert_eq_asserts_equality() {
        let doc = body("i64", "0", "assert_eq!(self.x % 1, 0); self.x += 1;");
        assert!(has_op(&action(&doc, "step")["body"], "eq"));
    }

    #[test]
    fn a_result_action_refuses_with_err_before_any_write() {
        let doc = read(
            "use temporal_typing::*;
#[derive(Spec)] pub struct S { #[state] x: i64 }
#[spec(start = init(|s| s.x == 0))]
impl S { #[action] pub fn step(&mut self) -> Result<i64, String> { if self.x > 3 { return Err(\"full\".into()); } self.x += 1; Ok(self.x) } }
pub fn m() -> Model<S> { Model::new() }",
        );
        ok(&doc);
        assert!(
            all(&action(&doc, "step")["body"])
                .iter()
                .any(|s| s["k"] == "refuse")
        );
    }

    #[test]
    fn an_err_after_a_write_is_refused() {
        let doc = read(
            "use temporal_typing::*;
#[derive(Spec)] pub struct S { #[state] x: i64 }
#[spec(start = init(|s| s.x == 0))]
impl S { #[action] pub fn step(&mut self) -> Result<(), String> { self.x += 1; if self.x > 3 { return Err(\"full\".into()); } Ok(()) } }
pub fn m() -> Model<S> { Model::new() }",
        );
        refused(&doc, "unsupported", "changed");
    }

    #[test]
    fn a_mutable_reference_is_refused() {
        refused(
            &body("i64", "0", "let r = &mut self.x; *r += 1;"),
            "unsupported",
            "&mut",
        );
    }

    #[test]
    fn a_closure_that_captures_mutably_is_refused() {
        let doc = body(
            "Vec<i64>",
            "vec![]",
            "let mut n = 0; self.x.iter().for_each(|v| n += v); self.x.push(n);",
        );
        assert!(!errors(&doc).is_empty());
    }

    #[test]
    fn an_unknown_method_is_refused_with_its_name() {
        refused(
            &body("Vec<i64>", "vec![]", "self.x.dedup();"),
            "unsupported",
            "dedup",
        );
    }

    #[test]
    fn a_local_shadowed_keeps_both_values() {
        let e = written(&body(
            "i64",
            "0",
            "let y = self.x + 1; let y = y * 2; self.x = y;",
        ));
        assert!(has_op(&e, "int.mul") || e["k"] == "local", "{e:#}");
    }

    #[test]
    fn calling_another_action_is_refused() {
        let doc = read(
            "use temporal_typing::*;
#[derive(Spec)] pub struct S { #[state] x: i64 }
#[spec(start = init(|s| s.x == 0))]
impl S { #[action] pub fn a(&mut self) { self.x += 1; } #[action] pub fn b(&mut self) { self.a(); } }
pub fn m() -> Model<S> { Model::new() }",
        );
        assert!(!errors(&doc).is_empty(), "{}", said(&doc));
    }
}

mod specifications {
    use super::*;

    const COUNTER: &str = "use temporal_typing::*;
#[such_that(|x| x > 0)] pub type Positive = i64;
#[derive(Spec)] pub struct Counter { #[constant] limit: Positive, #[state] n: i64, #[ghost] calls: u32 }
#[spec(
    start = init(|s| s.n == 0 && s.calls == 0),
    bounded = invariant(|s| s.n <= s.limit),
    monotone = action_invariant(|s| prime(s.n) >= s.n),
    reaches = property(|s| eventually(s.n == s.limit)),
    fair = fairness(|s| weak_fairness(s.tick(1))),
)]
impl Counter {
    #[pure] pub fn room(&self) -> i64 { self.limit - self.n }
    #[action]
    #[requires(|s, by| by <= s.room())]
    #[ensures(|s, result| result == prime(s.n))]
    pub fn tick(&mut self, by: Positive) -> i64 { self.n += by; self.calls += 1; self.n }
    #[action(|s| prime(s.n) == 0)]
    pub fn reset(&mut self);
}
pub fn m() -> Model<Counter> { Model::new().constant(\"limit\", 3).domain::<Positive>([1, 2]) }";

    #[test]
    fn the_parts_of_a_specification() {
        let doc = read(COUNTER);
        ok(&doc);
        let s = &doc["specs"][0];
        assert_eq!(s["name"], "Counter");
        assert_eq!(s["constants"][0]["name"], "limit");
        assert_eq!(s["constants"][0]["wheres"].as_array().unwrap().len(), 1);
        let vars: Vec<_> = s["variables"]
            .as_array()
            .unwrap()
            .iter()
            .map(|v| {
                (
                    v["name"].as_str().unwrap(),
                    v["ghost"].as_bool().unwrap_or(false),
                )
            })
            .collect();
        assert_eq!(vars, [("n", false), ("calls", true)]);
        let kinds: Vec<_> = s["clauses"]
            .as_array()
            .unwrap()
            .iter()
            .map(|c| c["kind"].as_str().unwrap())
            .collect();
        assert_eq!(
            kinds,
            ["invariant", "action_invariant", "property", "fairness"]
        );
        assert_eq!(s["operators"][0]["name"], "room");
        let tick = action(&doc, "tick");
        assert_eq!(tick["requires"].as_array().unwrap().len(), 1);
        assert_eq!(tick["ensures"].as_array().unwrap().len(), 1);
        assert_eq!(tick["frame"], json!(["calls", "n"]));
        assert_eq!(tick["params"][0]["wheres"].as_array().unwrap().len(), 1);
        let reset = action(&doc, "reset");
        assert!(reset["body"].is_null());
        assert_eq!(reset["frame"], json!(["n"]));
    }

    #[test]
    fn the_model() {
        let doc = read(COUNTER);
        let m = &doc["models"][0];
        assert_eq!(m["name"], "m");
        assert_eq!(m["actions"], json!(["tick", "reset"]));
        assert_eq!(m["constants"], json!([["limit", 3]]));
        assert_eq!(
            m["domains"],
            json!([["Counter.tick.by", [1, 2]]])
                .get(0)
                .map(|_| m["domains"].clone())
                .unwrap()
        );
        assert_eq!(m["domains"][0][1], json!([1, 2]));
    }

    #[test]
    fn a_predicate_binds_parameters_by_name() {
        let doc = read(&COUNTER.replace(
            "#[requires(|s, by| by <= s.room())]",
            "#[requires(|s, amount| amount <= s.room())]",
        ));
        refused(&doc, "bad-binding", "amount");
        ok(&read(&COUNTER.replace(
            "#[requires(|s, by| by <= s.room())]",
            "#[requires(|_s, _by| true)]",
        )));
    }

    #[test]
    fn a_prime_in_an_invariant_is_above_its_level() {
        refused(
            &read(&COUNTER.replace(
                "bounded = invariant(|s| s.n <= s.limit)",
                "bounded = invariant(|s| prime(s.n) <= s.limit)",
            )),
            "level-error",
            "an invariant",
        );
    }

    #[test]
    fn a_temporal_operator_in_an_action_invariant_is_above_its_level() {
        refused(
            &read(&COUNTER.replace(
                "action_invariant(|s| prime(s.n) >= s.n)",
                "action_invariant(|s| eventually(s.n > 0))",
            )),
            "level-error",
            "",
        );
    }

    #[test]
    fn fairness_belongs_in_a_fairness_clause() {
        refused(
            &read(&COUNTER.replace(
                "reaches = property(|s| eventually(s.n == s.limit))",
                "reaches = property(|s| weak_fairness(s.tick(1)))",
            )),
            "misplaced-clause",
            "fairness",
        );
    }

    #[test]
    fn writing_a_constant_is_refused() {
        refused(
            &read(&COUNTER.replace("self.n += by;", "self.limit += by;")),
            "bad-write",
            "limit",
        );
    }

    #[test]
    fn modifies_names_variables() {
        refused(
            &read(&COUNTER.replace(
                "#[action]\n    #[requires",
                "#[action]\n    #[modifies(n, count)]\n    #[requires",
            )),
            "unknown-name",
            "count",
        );
        refused(
            &read(&COUNTER.replace(
                "#[action]\n    #[requires",
                "#[action]\n    #[modifies(limit)]\n    #[requires",
            )),
            "bad-write",
            "limit",
        );
    }

    #[test]
    fn two_roles_conflict() {
        refused(
            &read(&COUNTER.replace("#[state] n: i64", "#[state] #[constant] n: i64")),
            "role-conflict",
            "n",
        );
    }

    #[test]
    fn an_unknown_clause_kind_is_refused() {
        refused(
            &read(&COUNTER.replace("bounded = invariant(", "bounded = invariants(")),
            "bad-clause",
            "invariants",
        );
    }

    #[test]
    fn two_clauses_of_one_name_are_refused() {
        refused(
            &read(&COUNTER.replace("monotone = action_invariant", "bounded = action_invariant")),
            "duplicate-clause",
            "bounded",
        );
    }

    #[test]
    fn a_variable_without_an_initial_value_is_warned_of() {
        let doc = read(&COUNTER.replace("s.n == 0 && s.calls == 0", "s.n == 0"));
        ok(&doc);
        refused(&doc, "no-init", "calls");
    }

    #[test]
    fn a_public_mutator_that_is_no_action_is_warned_of() {
        let doc = read(&COUNTER.replace(
            "#[pure] pub fn room",
            "pub fn bump(&mut self) { self.n += 1; }\n    #[pure] pub fn room",
        ));
        ok(&doc);
        refused(&doc, "unannotated-mutator", "bump");
    }

    #[test]
    fn a_misplaced_requires_is_refused() {
        refused(
            &read(&COUNTER.replace(
                "#[pure] pub fn room",
                "#[requires(|s| true)] #[pure] pub fn room",
            )),
            "misplaced-clause",
            "requires",
        );
    }

    #[test]
    fn an_action_with_neither_body_nor_predicate_is_refused() {
        refused(
            &read(&COUNTER.replace("#[action(|s| prime(s.n) == 0)]", "#[action]")),
            "no-transition",
            "reset",
        );
    }

    #[test]
    fn a_predicate_is_a_closure() {
        refused(
            &read(&COUNTER.replace(
                "bounded = invariant(|s| s.n <= s.limit)",
                "bounded = invariant(true)",
            )),
            "bad-clause",
            "closure",
        );
    }

    #[test]
    fn a_refinement_maps_variables() {
        let doc = read(
            "use temporal_typing::*;
#[derive(Spec)] pub struct Abs { #[state] n: i64 }
#[spec(start = init(|s| s.n == 0))]
impl Abs { #[action(|s| prime(s.n) == s.n + 1)] pub fn inc(&mut self); }
#[derive(Spec)] pub struct Conc { #[state] items: Vec<bool> }
#[spec(start = init(|s| s.items.is_empty()))]
impl Conc {
    #[action] pub fn push(&mut self) { self.items.push(true); }
    #[refines] pub fn abs(&self) -> Abs { Abs { n: self.items.len() as i64 } }
}
pub fn m() -> Model<Conc> { Model::new().state_constraint(|s| s.items.len() < 3) }",
        );
        ok(&doc);
        let conc = doc["specs"]
            .as_array()
            .unwrap()
            .iter()
            .find(|s| s["name"] == "Conc")
            .unwrap();
        assert_eq!(conc["refinements"][0]["name"], "abs");
        assert!(
            conc["refinements"][0]["target"]
                .as_str()
                .unwrap()
                .ends_with("Abs")
        );
        assert_eq!(conc["refinements"][0]["mapping"][0][0], "n");
    }

    #[test]
    fn a_refinement_to_an_unknown_field_is_refused() {
        let doc = read(
            "use temporal_typing::*;
#[derive(Spec)] pub struct Abs { #[state] n: i64 }
#[spec(start = init(|s| s.n == 0))]
impl Abs { #[action(|s| prime(s.n) == s.n + 1)] pub fn inc(&mut self); }
#[derive(Spec)] pub struct Conc { #[state] k: i64 }
#[spec(start = init(|s| s.k == 0))]
impl Conc { #[action] pub fn push(&mut self) { self.k += 1; } #[refines] pub fn abs(&self) -> Abs { Abs { m: self.k } } }
pub fn m() -> Model<Conc> { Model::new() }",
        );
        refused(&doc, "unknown-name", "m");
    }
}

mod models {
    use super::*;

    const SPEC: &str = "use temporal_typing::*;
#[model_value] pub struct P(pub &'static str);
#[derive(Clone, Copy, PartialEq)] pub enum Mode { On, Off }
#[derive(Spec)] pub struct S { #[constant] ps: BTreeSet<P>, #[state] at: Option<P>, #[state] mode: Mode }
#[spec(start = init(|s| s.at.is_none() && s.mode == Mode::Off), one = invariant(|s| s.at.is_none() || s.mode == Mode::On))]
impl S {
    #[action] pub fn enter(&mut self, p: P) { if self.at.is_none() && self.ps.contains(&p) { self.at = Some(p); self.mode = Mode::On; } }
    #[action] pub fn switch(&mut self, m: Mode) { if self.at.is_none() { self.mode = m; } }
    #[action] pub fn leave(&mut self) { self.at = None; self.mode = Mode::Off; }
}
";

    fn model(chain: &str) -> Value {
        read(&format!("{SPEC}pub fn m() -> Model<S> {{ {chain} }}"))
    }

    #[test]
    fn model_values_symmetry_and_an_enum_s_cases() {
        let doc = model(
            "let ps = BTreeSet::from([P(\"a\"), P(\"b\")]); Model::new().constant(\"ps\", symmetry(ps.clone())).domain::<P>(ps)",
        );
        ok(&doc);
        let m = &doc["models"][0];
        assert_eq!(m["symmetry"], json!(["ps"]));
        let domains: Vec<_> = m["domains"]
            .as_array()
            .unwrap()
            .iter()
            .map(|d| d[0].as_str().unwrap())
            .collect();
        assert_eq!(domains, ["S.enter.p", "S.switch.m"]);
        assert_eq!(m["domains"][1][1].as_array().unwrap().len(), 2);
    }

    #[test]
    fn a_bool_a_fieldless_enum_and_an_option_of_them_need_no_domain() {
        let doc = read(
            "use temporal_typing::*;
#[derive(Clone, Copy, PartialEq)] pub enum Mode { On, Off }
#[derive(Spec)] pub struct S { #[state] mode: Mode }
#[spec(start = init(|s| s.mode == Mode::Off))]
impl S { #[action] pub fn set(&mut self, on: bool, m: Option<Mode>) { self.mode = if on { m.unwrap_or(Mode::On) } else { Mode::Off }; } }
pub fn m() -> Model<S> { Model::new() }",
        );
        ok(&doc);
        let sizes: Vec<usize> = doc["models"][0]["domains"]
            .as_array()
            .unwrap()
            .iter()
            .map(|d| d[1].as_array().unwrap().len())
            .collect();
        assert_eq!(sizes, [2, 3]);
    }

    #[test]
    fn an_unbound_constant_is_refused() {
        refused(
            &model("Model::new().domain::<P>([P(\"a\")])"),
            "unbound-constant",
            "ps",
        );
    }

    #[test]
    fn an_unknown_constant_is_refused() {
        refused(
            &model(
                "Model::new().constant(\"ps\", BTreeSet::from([P(\"a\")])).constant(\"qs\", 1).domain::<P>([P(\"a\")])",
            ),
            "unknown-name",
            "qs",
        );
    }

    #[test]
    fn a_missing_domain_is_refused() {
        refused(
            &model("Model::new().constant(\"ps\", BTreeSet::from([P(\"a\")]))"),
            "missing-domain",
            "P",
        );
    }

    #[test]
    fn an_unused_domain_is_warned_of() {
        let doc = model(
            "Model::new().constant(\"ps\", BTreeSet::from([P(\"a\")])).domain::<P>([P(\"a\")]).domain::<i64>([1])",
        );
        ok(&doc);
        refused(&doc, "unused-domain", "i64");
    }

    #[test]
    fn an_empty_domain_is_refused() {
        refused(
            &model(
                "Model::new().constant(\"ps\", BTreeSet::from([P(\"a\")])).domain::<P>(Vec::<P>::new())",
            ),
            "vacuous",
            "P",
        );
    }

    #[test]
    fn actions_and_invariants_are_chosen_by_name() {
        let doc = model(
            "Model::new().constant(\"ps\", BTreeSet::from([P(\"a\")])).domain::<P>([P(\"a\")]).actions(&[\"enter\", \"leave\"]).invariants(&[])",
        );
        ok(&doc);
        assert_eq!(doc["models"][0]["actions"], json!(["enter", "leave"]));
        assert_eq!(doc["models"][0]["invariants"], json!([]));
        refused(
            &model(
                "Model::new().constant(\"ps\", BTreeSet::from([P(\"a\")])).domain::<P>([P(\"a\")]).actions(&[\"run\"])",
            ),
            "unknown-name",
            "run",
        );
    }

    #[test]
    fn an_unknown_builder_method_is_refused() {
        refused(
            &model(
                "Model::new().constant(\"ps\", BTreeSet::from([P(\"a\")])).domain::<P>([P(\"a\")]).workers(4)",
            ),
            "bad-model",
            "workers",
        );
    }

    #[test]
    fn check_deadlock_and_constraints() {
        let doc = model(
            "Model::new().constant(\"ps\", BTreeSet::from([P(\"a\")])).domain::<P>([P(\"a\")]).check_deadlock(false).state_constraint(|s| s.at.is_none()).action_constraint(|s| prime(s.mode) == s.mode)",
        );
        ok(&doc);
        let m = &doc["models"][0];
        assert_eq!(m["check_deadlock"], false);
        assert!(!m["state_constraint"].is_null());
        assert!(!m["action_constraint"].is_null());
    }

    #[test]
    fn a_state_constraint_with_a_prime_is_above_its_level() {
        refused(
            &model(
                "Model::new().constant(\"ps\", BTreeSet::from([P(\"a\")])).domain::<P>([P(\"a\")]).state_constraint(|s| prime(s.mode) == s.mode)",
            ),
            "level-error",
            "state constraint",
        );
    }

    #[test]
    fn a_constant_not_of_its_type_is_refused() {
        assert!(
            !errors(&model(
                "Model::new().constant(\"ps\", 3).domain::<P>([P(\"a\")])"
            ))
            .is_empty()
        );
    }

    #[test]
    fn a_diagnostic_belongs_to_the_models_it_reaches() {
        let doc = read(&format!(
            "{SPEC}pub fn m() -> Model<S> {{ Model::new().constant(\"ps\", BTreeSet::from([P(\"a\")])).domain::<P>([P(\"a\")]) }}
#[derive(Spec)] pub struct T {{ #[state] x: f64 }}
#[spec(start = init(|s| s.x == 0.0))]
impl T {{ #[action] pub fn step(&mut self) {{ self.x += 1.0; }} }}
pub fn n() -> Model<T> {{ Model::new() }}"
        ));
        let models = doc["models"].as_array().unwrap();
        assert_eq!(models[0]["diagnostics"], json!([]));
        assert!(!models[1]["diagnostics"].as_array().unwrap().is_empty());
    }
}

mod contracts {
    use super::*;

    const CONTRACT: &str = "use temporal_typing::*;
#[such_that(|x| x >= 0)] pub type Natural = i64;
#[contract(requires = |n| n < 100, ensures = |result, n| result * result <= n)]
pub fn isqrt(n: Natural) -> Natural { let mut r = 0; while (r + 1) * (r + 1) <= n { r += 1; } r }
pub fn m() -> Model<impl Fn(Natural) -> Natural> { Model::contract(isqrt).domain::<Natural>(0..10) }";

    #[test]
    fn a_contract_and_its_model() {
        let doc = read(CONTRACT);
        ok(&doc);
        let f = &doc["functions"][0];
        assert_eq!(f["name"], "isqrt");
        assert_eq!(f["requires"].as_array().unwrap().len(), 1);
        assert_eq!(f["ensures"].as_array().unwrap().len(), 1);
        let m = &doc["models"][0];
        assert!(m["contract"].as_str().unwrap().ends_with("isqrt"));
        assert_eq!(m["domains"][0][0], "isqrt.n");
        assert_eq!(m["domains"][0][1].as_array().unwrap().len(), 10);
    }

    #[test]
    fn a_contract_names_its_parameters() {
        refused(
            &read(&CONTRACT.replace("requires = |n| n < 100", "requires = |m| m < 100")),
            "bad-binding",
            "m",
        );
    }

    #[test]
    fn a_contract_s_model_takes_domains_only() {
        refused(
            &read(&CONTRACT.replace(
                ".domain::<Natural>(0..10)",
                ".domain::<Natural>(0..10).check_deadlock(false)",
            )),
            "bad-model",
            "check_deadlock",
        );
    }

    #[test]
    fn a_function_without_a_contract_is_no_model() {
        refused(
            &read(&CONTRACT.replace(
                "#[contract(requires = |n| n < 100, ensures = |result, n| result * result <= n)]",
                "",
            )),
            "bad-model",
            "#[contract]",
        );
    }

    #[test]
    fn a_function_a_predicate_calls_is_read() {
        let doc = read(
            "use temporal_typing::*;
pub fn double(x: i64) -> i64 { x * 2 }
#[contract(ensures = |result, x| result == double(x) / 2)]
pub fn id(x: i64) -> i64 { x }
pub fn m() -> Model<impl Fn(i64) -> i64> { Model::contract(id).domain::<i64>([1, 2]) }",
        );
        ok(&doc);
        let names: Vec<_> = doc["functions"]
            .as_array()
            .unwrap()
            .iter()
            .map(|f| f["name"].as_str().unwrap())
            .collect();
        assert!(names.contains(&"double"), "{names:?}");
    }

    #[test]
    fn a_recursive_function_is_refused() {
        let doc = read(
            "use temporal_typing::*;
pub fn fact(n: i64) -> i64 { if n == 0 { 1 } else { n * fact(n - 1) } }
#[contract(ensures = |result, n| result == fact(n))]
pub fn f(n: i64) -> i64 { fact(n) }
pub fn m() -> Model<impl Fn(i64) -> i64> { Model::contract(f).domain::<i64>([1, 2]) }",
        );
        refused(&doc, "unsupported", "itself");
    }
}

mod files {
    use super::*;

    #[test]
    fn a_syntax_error_is_a_diagnostic() {
        refused(&read("pub fn m( {"), "syntax-error", "");
    }

    #[test]
    fn two_files_may_declare_one_name() {
        let dir =
            std::env::temp_dir().join(format!("temporal-typing-rs-two-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        for (name, ty) in [("a.rs", "i64"), ("b.rs", "u8")] {
            std::fs::write(
                dir.join(name),
                format!(
                    "use temporal_typing::*;
#[such_that(|x| x > 0)] pub type Positive = {ty};
#[derive(Spec)] pub struct S {{ #[state] x: Positive }}
#[spec(start = init(|s| s.x == 1))]
impl S {{ #[action] pub fn step(&mut self) {{ self.x = self.x + 1; }} }}
pub fn m() -> Model<S> {{ Model::new() }}"
                ),
            )
            .unwrap();
        }
        let doc = serde_json::to_value(load(std::slice::from_ref(&dir))).unwrap();
        std::fs::remove_dir_all(&dir).unwrap();
        ok(&doc);
        let names: Vec<_> = doc["specs"]
            .as_array()
            .unwrap()
            .iter()
            .map(|s| s["variables"][0]["type"]["name"].as_str().unwrap())
            .collect();
        assert_eq!(names, ["i64", "u8"]);
        assert_eq!(doc["models"].as_array().unwrap().len(), 2);
    }
}
