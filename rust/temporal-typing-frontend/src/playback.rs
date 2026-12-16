//! Concrete playback: a counterexample a checker found, as a Rust test that
//! replays it on the specification's own methods, as Kani's concrete
//! playback does.
//!
//! The test builds the first state, takes each step by calling the action's
//! method, and asserts each state is the one the checker gave. It ends by
//! asserting the failure: the invariant is false, or the failing action
//! panics with one of the arguments of its domain. A test that fails is a
//! counterexample the code does not have: the checker's model of it is
//! wrong.

use std::collections::BTreeMap;
use std::path::{Path, PathBuf};

use quote::ToTokens;
use serde_json::Value as Json;

use crate::ir::{Document, Model, Value};

/// The version of the trace (docs/ir.md §10) playback reads.
const TRACE: u64 = 0;

/// What playback writes: a module of tests for each file, keyed by the
/// file, and why each failure not replayed is not.
pub struct Playback {
    pub modules: BTreeMap<String, String>,
    pub skipped: Vec<String>,
}

/// The tests replaying each failure of `verdicts` (as `tanny check --json`
/// writes them) of the models in `paths`, as Rust source.
pub fn playback(paths: &[PathBuf], verdicts: &Json) -> Result<Playback, String> {
    let doc = crate::load(paths);
    let mut out: BTreeMap<String, String> = BTreeMap::new();
    let mut skipped = Vec::new();
    let verdicts = verdicts["verdicts"]
        .as_array()
        .ok_or("no verdicts: not the output of tanny check --json")?;
    for v in verdicts {
        if v["verdict"] != "FAIL" {
            continue;
        }
        let model = v["model"].as_str().unwrap_or_default();
        let file = v["file"].as_str().unwrap_or_default();
        let version = &v["temporal_trace"];
        if !version.is_null() && *version != TRACE {
            skipped.push(format!("{file}::{model}: its trace is of version {version}, and playback reads version {TRACE}"));
            continue;
        }
        if v["steps"].as_array().is_none_or(Vec::is_empty) {
            skipped.push(format!("{file}::{model}: no counterexample's steps"));
            continue;
        }
        let Some(m) = doc
            .models
            .iter()
            .find(|m| m.name == model && same(&doc.files[m.at.0], file))
        else {
            skipped.push(format!("{file}::{model}: no such model in the paths"));
            continue;
        };
        let path = &doc.files[m.at.0];
        let text = std::fs::read_to_string(path).map_err(|e| format!("{path}: {e}"))?;
        let src = syn::parse_file(&text).map_err(|e| format!("{path}: {e}"))?;
        match Replay::new(&src, &doc, m).and_then(|r| r.test(v)) {
            Ok(test) => out.entry(path.clone()).or_default().push_str(&test),
            Err(e) => skipped.push(format!("{path}::{model}: {e}")),
        }
    }
    let modules = out
        .into_iter()
        .map(|(file, tests)| {
            let module = format!(
                "\n/// Counterexamples a checker found, replayed on the code: written by\n/// `temporal-typing --playback`.\n#[cfg(test)]\nmod temporal_typing_playback {{\n    #![allow(unused_imports, unused_mut, clippy::all)]\n    use super::*;\n    use std::collections::*;\n{tests}}}\n"
            );
            (file, module)
        })
        .collect();
    Ok(Playback { modules, skipped })
}

fn same(a: &str, b: &str) -> bool {
    let (a, b) = (Path::new(a), Path::new(b));
    a == b || a.ends_with(b) || b.ends_with(a)
}

/// A model's specification as its source has it.
struct Replay<'a> {
    /// Every item of the file, inline modules' included, each with the path
    /// to it from the file's root: `m3::`.
    items: Vec<(String, &'a syn::Item)>,
    model: &'a Model,
    /// The type a test's state is of: the model's `Model<T>`.
    ty: String,
    /// The specification's struct's name.
    name: String,
    /// Its path from the file's root, for its literal.
    path: String,
    fields: Vec<(String, syn::Type)>,
    /// Each invariant's predicate.
    invariants: BTreeMap<String, syn::ExprClosure>,
    /// Each action's parameters' types.
    actions: BTreeMap<String, Vec<syn::Type>>,
}

impl<'a> Replay<'a> {
    fn new(src: &'a syn::File, doc: &Document, model: &'a Model) -> Result<Self, String> {
        let spec = model
            .spec
            .as_ref()
            .ok_or_else(|| format!("{}: a contract's failure is not replayed", model.name))?;
        let name = doc
            .specs
            .iter()
            .find(|s| &s.qualname == spec)
            .map(|s| s.name.clone())
            .ok_or_else(|| format!("{}: no specification {spec}", model.name))?;
        let mut fields = Vec::new();
        let mut invariants = BTreeMap::new();
        let mut actions = BTreeMap::new();
        let mut items = Vec::new();
        walk(&src.items, "", &mut items);
        let mut ty = None;
        let mut path = None;
        for (at, item) in &items {
            match item {
                syn::Item::Struct(s) if s.ident == name => {
                    path = Some(format!("{at}{name}"));
                    for f in &s.fields {
                        let Some(id) = &f.ident else {
                            return Err(format!("{name} has a field of no name"));
                        };
                        fields.push((id.to_string(), f.ty.clone()));
                    }
                }
                syn::Item::Impl(i) if type_name(&i.self_ty).as_deref() == Some(&name) => {
                    for a in i.attrs.iter().filter(|a| a.path().is_ident("spec")) {
                        invariants.extend(spec_invariants(a)?);
                    }
                    for it in &i.items {
                        let syn::ImplItem::Fn(f) = it else { continue };
                        if !f.attrs.iter().any(|a| a.path().is_ident("action")) {
                            continue;
                        }
                        let params = f
                            .sig
                            .inputs
                            .iter()
                            .filter_map(|a| match a {
                                syn::FnArg::Typed(t) => Some((*t.ty).clone()),
                                syn::FnArg::Receiver(_) => None,
                            })
                            .collect();
                        actions.insert(f.sig.ident.to_string(), params);
                    }
                }
                syn::Item::Fn(f) if f.sig.ident == model.name => {
                    if let syn::ReturnType::Type(_, t) = &f.sig.output
                        && let Some(arg) = first_arg(t)
                    {
                        ty = Some(format!("{at}{}", arg.to_token_stream()));
                    }
                }
                _ => {}
            }
        }
        let Some(path) = path else {
            return Err(format!("{}: no struct {name} in its file", model.name));
        };
        Ok(Replay {
            items,
            model,
            ty: ty.unwrap_or_else(|| path.clone()),
            name,
            path,
            fields,
            invariants,
            actions,
        })
    }

    /// The test replaying verdict `v`.
    fn test(&self, v: &Json) -> Result<String, String> {
        let steps = v["steps"].as_array().ok_or("no steps")?;
        let kind = v["kind"].as_str().unwrap_or_default();
        let failed = v["name"].as_str().unwrap_or_default();
        let mut body = String::new();
        let first = &steps[0]["state"];
        body.push_str(&format!(
            "        let mut s: {} = {};\n",
            self.ty,
            self.literal(first)?
        ));
        self.assert_state(&mut body, first, "the first state")?;
        for (i, step) in steps.iter().enumerate().skip(1) {
            let action = step["action"].as_str().ok_or("a step of no action")?;
            let params = self.actions.get(action).ok_or_else(|| {
                format!("{action} is not an action with a body: its step is not replayed")
            })?;
            let names: Vec<&String> = step["args"]
                .as_object()
                .map(|o| o.keys().collect())
                .unwrap_or_default();
            if names.len() != params.len() {
                return Err(format!(
                    "{action}: the step's arguments are not its parameters"
                ));
            }
            let args = self.args(action, &step["args"], params)?;
            body.push_str(&format!("        let _ = s.{action}({args});\n"));
            self.assert_state(
                &mut body,
                &step["state"],
                &format!("step {}, {action}", i + 1),
            )?;
        }
        match kind {
            "invariant" => match self.invariants.get(failed) {
                Some(p) if !primitive(p) => {
                    body.push_str(&format!(
                        "        let {failed} = {};\n        assert!(!{failed}(&s), \"the invariant {failed} holds where the checker says it fails\");\n",
                        typed(p, &self.ty)
                    ));
                }
                _ => body.push_str(&format!(
                    "        // the invariant {failed} uses a checker's primitive: the states are replayed\n"
                )),
            },
            // a failed assert! is a panic, as any other runtime failure
            "runtime" | "assertion" => {
                let params = self
                    .actions
                    .get(failed)
                    .ok_or_else(|| format!("{failed} is not an action with a body"))?;
                let calls = self.candidates(failed, params)?;
                let last = self.literal(&steps[steps.len() - 1]["state"])?;
                let tries: Vec<String> = calls
                    .iter()
                    .map(|a| format!("panics(&|t: &mut {}| {{ let _ = t.{failed}({a}); }})", self.ty))
                    .collect();
                body.push_str(&format!(
                    "        let panics = |call: &dyn Fn(&mut {ty})| {{\n            std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {{\n                let mut t: {ty} = {last};\n                call(&mut t);\n            }}))\n            .is_err()\n        }};\n        assert!(\n            {},\n            \"{failed} does not panic where the checker says it fails\"\n        );\n",
                    tries.join("\n                || "),
                    ty = self.ty,
                ));
            }
            _ => return Err(format!("a {kind} failure is not replayed")),
        }
        let file = Path::new(v["file"].as_str().unwrap_or_default())
            .file_stem()
            .map(|s| s.to_string_lossy().into_owned())
            .unwrap_or_default();
        Ok(format!(
            "\n    /// {file}::{}: FAIL {kind} {failed}, as the checker found it.\n    #[test]\n    fn {}_fails_{kind}_{failed}() {{\n{body}    }}\n",
            self.model.name, self.model.name
        ))
    }

    /// The specification's struct with the state's and the model's
    /// constants' values.
    fn literal(&self, state: &Json) -> Result<String, String> {
        let mut parts = Vec::new();
        for (f, ty) in &self.fields {
            let v = match state.get(f) {
                Some(v) => self.value(v, ty)?,
                None => match self.model.constants.iter().find(|(n, _)| n == f) {
                    Some((_, c)) => self.value(&ir_json(c), ty)?,
                    None => {
                        return Err(format!(
                            "{}: the field {f}, of no state or constant",
                            self.name
                        ));
                    }
                },
            };
            parts.push(format!("{f}: {v}"));
        }
        Ok(format!("{} {{ {} }}", self.path, parts.join(", ")))
    }

    fn assert_state(&self, body: &mut String, state: &Json, when: &str) -> Result<(), String> {
        let Some(o) = state.as_object() else {
            return Err("a state that is not a record".into());
        };
        for (f, v) in o {
            let ty = &self
                .fields
                .iter()
                .find(|(n, _)| n == f)
                .ok_or_else(|| format!("{}: no field {f}", self.name))?
                .1;
            let want = self.value(v, ty)?;
            body.push_str(&format!(
                "        assert!(s.{f} == {want}, \"{f} after {when}\");\n"
            ));
        }
        Ok(())
    }

    fn args(&self, action: &str, args: &Json, params: &[syn::Type]) -> Result<String, String> {
        // the arguments, in the order of the parameters
        let names = self.param_names(action);
        let mut out = Vec::new();
        for (n, ty) in names.iter().zip(params) {
            let v = args
                .get(n)
                .ok_or_else(|| format!("{action}: no argument {n}"))?;
            out.push(self.value(v, ty)?);
        }
        Ok(out.join(", "))
    }

    fn param_names(&self, action: &str) -> Vec<String> {
        for (_, item) in &self.items {
            let syn::Item::Impl(i) = item else { continue };
            if type_name(&i.self_ty).as_deref() != Some(&self.name) {
                continue;
            }
            for it in &i.items {
                if let syn::ImplItem::Fn(f) = it
                    && f.sig.ident == action
                {
                    return f
                        .sig
                        .inputs
                        .iter()
                        .filter_map(|a| match a {
                            syn::FnArg::Typed(t) => Some(t.pat.to_token_stream().to_string()),
                            syn::FnArg::Receiver(_) => None,
                        })
                        .collect();
                }
            }
        }
        Vec::new()
    }

    /// Each argument list of an action's parameters' domains.
    fn candidates(&self, action: &str, params: &[syn::Type]) -> Result<Vec<String>, String> {
        let mut lists = vec![Vec::new()];
        for (name, ty) in self.param_names(action).iter().zip(params) {
            let key = format!("{}.{action}.{name}", self.name);
            let values = self
                .model
                .domains
                .iter()
                .find(|(k, _)| *k == key)
                .map(|(_, vs)| vs.clone())
                .ok_or_else(|| format!("no domain of {key}"))?;
            let mut next = Vec::new();
            for l in &lists {
                for v in &values {
                    let mut l: Vec<String> = l.clone();
                    l.push(self.value(&ir_json(v), ty)?);
                    next.push(l);
                }
            }
            lists = next;
        }
        Ok(lists.into_iter().map(|l| l.join(", ")).collect())
    }

    /// A value, as `tanny check --json` writes it, as a Rust expression of
    /// type `ty`.
    fn value(&self, v: &Json, ty: &syn::Type) -> Result<String, String> {
        let ty = self.resolve(ty);
        let (outer, args) = path_args(&ty);
        let arg = |i: usize| -> Result<syn::Type, String> {
            args.get(i)
                .cloned()
                .ok_or_else(|| format!("{} has no type argument {i}", ty.to_token_stream()))
        };
        let items = |key: &str| v.get(key).and_then(Json::as_array);
        Ok(match v {
            Json::Null => "()".into(),
            Json::Bool(b) => b.to_string(),
            Json::Number(n) => {
                let s = n.to_string();
                if s.starts_with('-') {
                    format!("({s})")
                } else {
                    s
                }
            }
            Json::String(s) if outer.as_deref() == Some("String") => format!("{s:?}.to_string()"),
            Json::String(s) => format!("{s:?}"),
            _ if items("seq").is_some() => {
                let e = match &ty {
                    syn::Type::Array(a) => (*a.elem).clone(),
                    syn::Type::Slice(a) => (*a.elem).clone(),
                    syn::Type::Reference(r) => match &*r.elem {
                        syn::Type::Slice(a) => (*a.elem).clone(),
                        _ => arg(0)?,
                    },
                    _ => arg(0)?,
                };
                let xs = items("seq")
                    .unwrap()
                    .iter()
                    .map(|x| self.value(x, &e))
                    .collect::<Result<Vec<_>, _>>()?;
                match (outer.as_deref(), &ty) {
                    (_, syn::Type::Array(_)) => format!("[{}]", xs.join(", ")),
                    (Some("Vec"), _) => format!("vec![{}]", xs.join(", ")),
                    (Some(o), _) => format!("{o}::from(vec![{}])", xs.join(", ")),
                    _ => format!("vec![{}]", xs.join(", ")),
                }
            }
            _ if items("set").is_some() => {
                let e = arg(0)?;
                let xs = items("set")
                    .unwrap()
                    .iter()
                    .map(|x| self.value(x, &e))
                    .collect::<Result<Vec<_>, _>>()?;
                let o = outer.as_deref().unwrap_or("BTreeSet");
                if xs.is_empty() {
                    format!("{o}::new()")
                } else {
                    format!("{o}::from([{}])", xs.join(", "))
                }
            }
            _ if items("map").is_some() => {
                let (k, val) = (arg(0)?, arg(1)?);
                let mut xs = Vec::new();
                for e in items("map").unwrap() {
                    let kv = e.as_array().ok_or("a map entry that is not a pair")?;
                    xs.push(format!(
                        "({}, {})",
                        self.value(&kv[0], &k)?,
                        self.value(&kv[1], &val)?
                    ));
                }
                let o = outer.as_deref().unwrap_or("BTreeMap");
                if xs.is_empty() {
                    format!("{o}::new()")
                } else {
                    format!("{o}::from([{}])", xs.join(", "))
                }
            }
            _ if items("tuple").is_some() => {
                let syn::Type::Tuple(t) = &ty else {
                    return Err(format!("a tuple of type {}", ty.to_token_stream()));
                };
                let xs = items("tuple")
                    .unwrap()
                    .iter()
                    .zip(&t.elems)
                    .map(|(x, e)| self.value(x, e))
                    .collect::<Result<Vec<_>, _>>()?;
                format!("({},)", xs.join(", "))
            }
            _ if items("model").is_some() => {
                let m = items("model").unwrap();
                let (sort, name) = (
                    m[0].as_str().unwrap_or_default(),
                    m[1].as_str().unwrap_or_default(),
                );
                format!("{}({name:?})", self.qualified(sort))
            }
            _ if items("variant").is_some() => {
                let x = items("variant").unwrap();
                let tag = x[0].as_str().unwrap_or_default();
                let of = x[1].as_array().cloned().unwrap_or_default();
                let (enum_path, types): (String, Vec<syn::Type>) = match outer.as_deref() {
                    Some("Option") => (String::new(), vec![arg(0)?]),
                    Some("Result") => (
                        String::new(),
                        vec![if tag == "Ok" { arg(0)? } else { arg(1)? }],
                    ),
                    Some(e) => self.variant_fields(e, tag)?,
                    None => return Err(format!("a variant of type {}", ty.to_token_stream())),
                };
                let xs = of
                    .iter()
                    .zip(&types)
                    .map(|(x, t)| self.value(x, t))
                    .collect::<Result<Vec<_>, _>>()?;
                let head = match outer.as_deref() {
                    Some("Option" | "Result") => tag.to_string(),
                    _ => format!("{enum_path}::{tag}"),
                };
                if xs.is_empty() {
                    head
                } else {
                    format!("{head}({})", xs.join(", "))
                }
            }
            _ => return Err(format!("the value {v}")),
        })
    }

    /// A type alias of the file, resolved.
    fn resolve(&self, ty: &syn::Type) -> syn::Type {
        if let Some(n) = type_name(ty) {
            for (_, item) in &self.items {
                if let syn::Item::Type(t) = item
                    && t.ident == n
                    && t.generics.params.is_empty()
                {
                    return self.resolve(&t.ty);
                }
            }
        }
        ty.clone()
    }

    /// An enum's variant's fields, and the enum's path from the file's root.
    fn variant_fields(
        &self,
        enum_name: &str,
        tag: &str,
    ) -> Result<(String, Vec<syn::Type>), String> {
        for (at, item) in &self.items {
            if let syn::Item::Enum(e) = item
                && e.ident == enum_name
            {
                let v = e
                    .variants
                    .iter()
                    .find(|v| v.ident == tag)
                    .ok_or_else(|| format!("{enum_name} has no variant {tag}"))?;
                return Ok((
                    format!("{at}{enum_name}"),
                    v.fields.iter().map(|f| f.ty.clone()).collect(),
                ));
            }
        }
        Err(format!("no enum {enum_name} in the file"))
    }
}

/// The invariants of a `#[spec(...)]` attribute: `name = invariant(|s| ..)`.
fn spec_invariants(a: &syn::Attribute) -> Result<Vec<(String, syn::ExprClosure)>, String> {
    let args = a
        .parse_args_with(
            syn::punctuated::Punctuated::<syn::MetaNameValue, syn::Token![,]>::parse_terminated,
        )
        .map_err(|e| e.to_string())?;
    let mut out = Vec::new();
    for nv in args {
        if let syn::Expr::Call(c) = &nv.value
            && matches!(&*c.func, syn::Expr::Path(p) if p.path.is_ident("invariant"))
            && let Some(syn::Expr::Closure(cl)) = c.args.first()
            && let Some(name) = nv.path.get_ident()
        {
            out.push((name.to_string(), cl.clone()));
        }
    }
    Ok(out)
}

/// Whether a predicate calls a primitive only a checker gives a meaning.
fn primitive(p: &syn::ExprClosure) -> bool {
    let text = p.to_token_stream().to_string();
    [
        "enabled",
        "prime",
        "unchanged",
        "weak_fairness",
        "strong_fairness",
        "always",
        "eventually",
        "leads_to",
    ]
    .iter()
    .any(|w| {
        text.split(|c: char| !c.is_alphanumeric() && c != '_')
            .any(|t| t == *w)
    })
}

/// A predicate whose parameter is typed `&ty`.
fn typed(p: &syn::ExprClosure, ty: &str) -> String {
    let mut p = p.clone();
    if let Some(first) = p.inputs.first_mut()
        && !matches!(first, syn::Pat::Type(_))
    {
        let ty: syn::Type = syn::parse_str(&format!("&{ty}")).expect("a type");
        *first = syn::Pat::Type(syn::PatType {
            attrs: vec![],
            pat: Box::new(first.clone()),
            colon_token: Default::default(),
            ty: Box::new(ty),
        });
    }
    p.to_token_stream().to_string()
}

fn type_name(ty: &syn::Type) -> Option<String> {
    match ty {
        syn::Type::Path(p) => p.path.segments.last().map(|s| s.ident.to_string()),
        _ => None,
    }
}

fn path_args(ty: &syn::Type) -> (Option<String>, Vec<syn::Type>) {
    let syn::Type::Path(p) = ty else {
        return (None, Vec::new());
    };
    let Some(last) = p.path.segments.last() else {
        return (None, Vec::new());
    };
    let args = match &last.arguments {
        syn::PathArguments::AngleBracketed(a) => a
            .args
            .iter()
            .filter_map(|g| match g {
                syn::GenericArgument::Type(t) => Some(t.clone()),
                _ => None,
            })
            .collect(),
        _ => Vec::new(),
    };
    (Some(last.ident.to_string()), args)
}

fn first_arg(ty: &syn::Type) -> Option<syn::Type> {
    path_args(ty).1.into_iter().next()
}

/// An IR value as `tanny check --json` writes one.
fn ir_json(v: &Value) -> Json {
    serde_json::to_value(v).unwrap_or(Json::Null)
}

impl Replay<'_> {
    /// A struct's name, with its path from the file's root.
    fn qualified(&self, name: &str) -> String {
        self.items
            .iter()
            .find_map(|(at, item)| match item {
                syn::Item::Struct(s) if s.ident == name => Some(format!("{at}{name}")),
                _ => None,
            })
            .unwrap_or_else(|| name.to_string())
    }
}

/// The items of `items` and of their inline modules, each with its path.
fn walk<'a>(items: &'a [syn::Item], at: &str, out: &mut Vec<(String, &'a syn::Item)>) {
    for item in items {
        out.push((at.to_string(), item));
        if let syn::Item::Mod(m) = item
            && let Some((_, inner)) = &m.content
        {
            walk(inner, &format!("{at}{}::", m.ident), out);
        }
    }
}
