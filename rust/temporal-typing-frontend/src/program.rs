//! Source files as one program: its items by name, places, diagnostics, and types.

use std::cell::Cell;
use std::collections::BTreeMap;
use std::path::{Path, PathBuf};

use proc_macro2::Span;
use quote::ToTokens;
use syn::spanned::Spanned;

use crate::ir::{self, At, Diagnostic};

/// The codes that are warnings (checker.md §9); every other is an error.
const WARNINGS: &[&str] = &[
    "unannotated-mutator",
    "unused-domain",
    "symmetry-dropped",
    "no-init",
];

/// What refuses a unit: a diagnostic at a place.
#[derive(Debug)]
pub struct Refused {
    pub code: &'static str,
    pub at: At,
    pub message: String,
}

pub type R<T> = Result<T, Refused>;

thread_local! {
    /// The file being read: what a span's line and column are in.
    static FILE: Cell<usize> = const { Cell::new(0) };
}

/// Run `f` with places in the file `file`.
pub fn in_file<T>(file: usize, f: impl FnOnce() -> T) -> T {
    let outer = FILE.with(|c| c.replace(file));
    let out = f();
    FILE.with(|c| c.set(outer));
    out
}

pub fn at(span: Span) -> At {
    let start = span.start();
    (FILE.with(Cell::get), start.line, start.column + 1)
}

pub fn refuse<T>(code: &'static str, node: &impl Spanned, message: impl Into<String>) -> R<T> {
    Err(Refused {
        code,
        at: at(node.span()),
        message: message.into(),
    })
}

/// The text of a node, without the spaces tokens print with.
pub fn text(node: &impl ToTokens) -> String {
    let s = node.to_token_stream().to_string();
    let mut out = String::new();
    let mut prev: Option<char> = None;
    for (i, c) in s.chars().enumerate() {
        if c == ' ' {
            let next = s[i + 1..].chars().next();
            let word = |x: Option<char>| x.is_some_and(|x| x.is_alphanumeric() || x == '_');
            if word(prev) && word(next) {
                out.push(' ');
            }
            continue;
        }
        out.push(c);
        prev = Some(c);
    }
    out
}

/// An item and the file it is in.
pub struct Item<T> {
    pub file: usize,
    pub module: String,
    pub item: T,
}

/// Items by name. Files are read as one program but each may be a crate of its
/// own, as examples are: a name is the current file's item first.
pub struct Named<T>(BTreeMap<String, Vec<Item<T>>>);

impl<T> Default for Named<T> {
    fn default() -> Self {
        Named(BTreeMap::new())
    }
}

impl<T> Named<T> {
    fn insert(&mut self, name: String, item: Item<T>) {
        self.0.entry(name).or_default().push(item);
    }

    pub fn get(&self, name: &str) -> Option<&Item<T>> {
        let all = self.0.get(name)?;
        let here = FILE.with(Cell::get);
        all.iter().find(|i| i.file == here).or_else(|| all.first())
    }

    pub fn contains_key(&self, name: &str) -> bool {
        self.0.contains_key(name)
    }

    /// Every item, each with its name.
    pub fn iter(&self) -> impl Iterator<Item = (&String, &Item<T>)> {
        self.0
            .iter()
            .flat_map(|(n, all)| all.iter().map(move |i| (n, i)))
    }
}

impl<T> std::ops::Index<&str> for Named<T> {
    type Output = Item<T>;
    fn index(&self, name: &str) -> &Item<T> {
        self.get(name).unwrap_or_else(|| panic!("no item {name}"))
    }
}

#[derive(Default)]
pub struct Program {
    pub files: Vec<String>,
    pub diagnostics: Vec<(Diagnostic, Option<String>)>,
    pub structs: Named<syn::ItemStruct>,
    pub enums: Named<syn::ItemEnum>,
    pub aliases: Named<syn::ItemType>,
    pub impls: Vec<Item<syn::ItemImpl>>,
    pub fns: Vec<Item<syn::ItemFn>>,
    pub consts: Named<syn::ItemConst>,
}

/// The `.rs` files the paths name, directories searched, in a stable order.
pub fn files(paths: &[PathBuf]) -> Vec<PathBuf> {
    fn walk(p: &Path, given: bool, out: &mut Vec<PathBuf>) {
        if p.is_dir() {
            let mut entries: Vec<_> = std::fs::read_dir(p)
                .map(|r| r.flatten().map(|e| e.path()).collect())
                .unwrap_or_default();
            entries.sort();
            for e in entries {
                let name = e.file_name().and_then(|n| n.to_str()).unwrap_or("");
                if name.starts_with('.') || name == "target" {
                    continue;
                }
                walk(&e, false, out);
            }
        } else if given || p.extension().is_some_and(|e| e == "rs") {
            out.push(p.to_path_buf());
        }
    }
    let mut out = Vec::new();
    for p in paths {
        walk(p, true, &mut out);
    }
    out.dedup();
    out
}

impl Program {
    pub fn read(paths: &[PathBuf]) -> Program {
        let mut p = Program::default();
        let found = files(paths);
        let absolute: Vec<PathBuf> = found
            .iter()
            .map(|f| std::path::absolute(f).unwrap_or_else(|_| f.clone()))
            .collect();
        let common = common_directory(&absolute);
        for (i, f) in found.iter().enumerate() {
            p.files.push(f.display().to_string());
            let module = absolute[i]
                .strip_prefix(&common)
                .unwrap_or(&absolute[i])
                .with_extension("")
                .components()
                .map(|c| c.as_os_str().to_string_lossy().into_owned())
                .collect::<Vec<_>>()
                .join(".");
            let source = match std::fs::read_to_string(f) {
                Ok(s) => s,
                Err(e) => {
                    p.add(
                        None,
                        "syntax-error",
                        (i, 1, 1),
                        format!("cannot read {}: {e}", f.display()),
                    );
                    continue;
                }
            };
            match syn::parse_file(&source) {
                Ok(file) => p.index(i, &module, file.items),
                Err(e) => in_file(i, || {
                    let at = at(e.span());
                    p.add(None, "syntax-error", at, e.to_string());
                }),
            }
        }
        p
    }

    fn index(&mut self, file: usize, module: &str, items: Vec<syn::Item>) {
        for item in items {
            let module = module.to_string();
            match item {
                syn::Item::Struct(s) => {
                    self.structs.insert(
                        s.ident.to_string(),
                        Item {
                            file,
                            module,
                            item: s,
                        },
                    );
                }
                syn::Item::Enum(e) => {
                    self.enums.insert(
                        e.ident.to_string(),
                        Item {
                            file,
                            module,
                            item: e,
                        },
                    );
                }
                syn::Item::Type(t) => {
                    self.aliases.insert(
                        t.ident.to_string(),
                        Item {
                            file,
                            module,
                            item: t,
                        },
                    );
                }
                syn::Item::Impl(i) => self.impls.push(Item {
                    file,
                    module,
                    item: i,
                }),
                syn::Item::Fn(f) => self.fns.push(Item {
                    file,
                    module,
                    item: f,
                }),
                syn::Item::Const(c) => {
                    self.consts.insert(
                        c.ident.to_string(),
                        Item {
                            file,
                            module,
                            item: c,
                        },
                    );
                }
                syn::Item::Mod(m) => {
                    if let Some((_, items)) = m.content {
                        self.index(file, &format!("{module}.{}", m.ident), items);
                    }
                }
                _ => {}
            }
        }
    }

    pub fn add(&mut self, unit: Option<&str>, code: &'static str, at: At, message: String) {
        let severity = if WARNINGS.contains(&code) {
            "warning"
        } else {
            "error"
        };
        let d = Diagnostic {
            code,
            severity,
            at,
            message,
        };
        let unit = unit.map(str::to_string);
        if !self.diagnostics.iter().any(|(x, u)| *x == d && *u == unit) {
            self.diagnostics.push((d, unit));
        }
    }

    pub fn function(&self, name: &str) -> Option<&Item<syn::ItemFn>> {
        let here = FILE.with(Cell::get);
        let mut all = self.fns.iter().filter(|f| f.item.sig.ident == name);
        let first = all.next()?;
        Some(
            std::iter::once(first)
                .chain(all)
                .find(|f| f.file == here)
                .unwrap_or(first),
        )
    }
}

fn common_directory(paths: &[PathBuf]) -> PathBuf {
    let Some(first) = paths.first() else {
        return PathBuf::from(".");
    };
    let mut common = first.parent().map(Path::to_path_buf).unwrap_or_default();
    for p in paths {
        while !p.starts_with(&common) {
            if !common.pop() {
                break;
            }
        }
    }
    common
}

/// Whether an attribute list has `#[name]` or `#[name(...)]`.
pub fn has_attr(attrs: &[syn::Attribute], name: &str) -> bool {
    attrs
        .iter()
        .any(|a| a.path().segments.last().is_some_and(|s| s.ident == name))
}

pub fn find_attr<'a>(attrs: &'a [syn::Attribute], name: &str) -> Option<&'a syn::Attribute> {
    attrs
        .iter()
        .find(|a| a.path().segments.last().is_some_and(|s| s.ident == name))
}

/// Whether a struct derives `Spec`.
pub fn derives_spec(s: &syn::ItemStruct) -> bool {
    s.attrs.iter().any(|a| {
        a.path().is_ident("derive")
            && a.parse_args_with(
                syn::punctuated::Punctuated::<syn::Path, syn::Token![,]>::parse_terminated,
            )
            .is_ok_and(|ps| {
                ps.iter()
                    .any(|p| p.segments.last().is_some_and(|s| s.ident == "Spec"))
            })
    })
}

// ---------------------------------------------------------------------------
// Types
// ---------------------------------------------------------------------------

/// A Rust type, as far as a checker needs it.
#[derive(Clone, Debug, PartialEq)]
pub enum Ty {
    Int {
        name: String,
        lo: i128,
        hi: i128,
    },
    Bool,
    Str,
    Unit,
    Seq(Box<Ty>, &'static str),
    Tuple(Vec<Ty>),
    /// A set; ordered for a `BTreeSet`, whose iteration is sorted.
    Set(Box<Ty>, bool),
    Map(Box<Ty>, Box<Ty>, bool),
    Option(Box<Ty>),
    Result(Box<Ty>),
    Enum(String),
    Sort(String),
    Var(String),
}

pub fn int_bounds(name: &str) -> Option<(i128, i128)> {
    Some(match name {
        "i8" => (i8::MIN as i128, i8::MAX as i128),
        "i16" => (i16::MIN as i128, i16::MAX as i128),
        "i32" => (i32::MIN as i128, i32::MAX as i128),
        "i64" | "isize" => (i64::MIN as i128, i64::MAX as i128),
        "i128" => (i128::MIN, i128::MAX),
        "u8" => (0, u8::MAX as i128),
        "u16" => (0, u16::MAX as i128),
        "u32" => (0, u32::MAX as i128),
        "u64" | "usize" => (0, u64::MAX as i128),
        "u128" => (0, i128::MAX),
        _ => return None,
    })
}

impl Ty {
    pub fn int(name: &str) -> Ty {
        let (lo, hi) = int_bounds(name).expect("an integer type");
        Ty::Int {
            name: name.to_string(),
            lo,
            hi,
        }
    }

    pub fn usize() -> Ty {
        Ty::int("usize")
    }

    pub fn is_int(&self) -> bool {
        matches!(self, Ty::Int { .. })
    }

    /// The bounds an operator of the type checks, as the IR's 64 bits hold them.
    pub fn range(&self) -> Option<(i64, i64)> {
        match self {
            Ty::Int { lo, hi, .. } => Some((
                i64::try_from(*lo).unwrap_or(i64::MIN),
                i64::try_from(*hi).unwrap_or(i64::MAX),
            )),
            _ => None,
        }
    }

    /// How a checker names a value of the type: the IR type (docs/ir.md §2).
    pub fn ir(&self, p: &Program) -> ir::Type {
        match self {
            Ty::Int { name, .. } => ir::Type::Int {
                name: Some(name.clone()),
            },
            Ty::Bool => ir::Type::Bool,
            Ty::Str => ir::Type::Str { name: None },
            Ty::Unit => ir::Type::None {
                name: Some("()".into()),
            },
            Ty::Seq(of, name) => ir::Type::Seq {
                of: Box::new(of.ir(p)),
                name: Some((*name).into()),
            },
            Ty::Tuple(of) => ir::Type::Tuple {
                of: of.iter().map(|t| t.ir(p)).collect(),
            },
            Ty::Set(of, ordered) => ir::Type::Set {
                of: Box::new(of.ir(p)),
                name: Some(if *ordered { "BTreeSet" } else { "HashSet" }.into()),
            },
            Ty::Map(k, v, ordered) => ir::Type::Map {
                key: Box::new(k.ir(p)),
                value: Box::new(v.ir(p)),
                name: Some(if *ordered { "BTreeMap" } else { "HashMap" }.into()),
            },
            Ty::Option(of) => ir::Type::Variants {
                name: "Option".into(),
                cases: vec![
                    ir::Case {
                        tag: "None".into(),
                        of: vec![],
                    },
                    ir::Case {
                        tag: "Some".into(),
                        of: vec![of.ir(p)],
                    },
                ],
            },
            Ty::Result(ok) => ok.ir(p),
            Ty::Enum(name) => ir::Type::Variants {
                name: name.clone(),
                cases: enum_cases(p, name)
                    .into_iter()
                    .map(|(tag, of)| ir::Case {
                        tag,
                        of: of.iter().map(|t| t.ir(p)).collect(),
                    })
                    .collect(),
            },
            Ty::Sort(name) => ir::Type::Sort { name: name.clone() },
            Ty::Var(name) => ir::Type::Var { name: name.clone() },
        }
    }
}

/// The variants of an enum the program declares: tag and field types.
pub fn enum_cases(p: &Program, name: &str) -> Vec<(String, Vec<Ty>)> {
    let Some(e) = p.enums.get(name) else {
        return vec![];
    };
    e.item
        .variants
        .iter()
        .map(|v| {
            let of = v
                .fields
                .iter()
                .filter_map(|f| p.ty(&f.ty, &[]).ok())
                .collect();
            (v.ident.to_string(), of)
        })
        .collect()
}

impl Program {
    /// The type a syn type stands for; `generics` are the type variables in scope.
    pub fn ty(&self, t: &syn::Type, generics: &[String]) -> R<Ty> {
        match t {
            syn::Type::Reference(r) => self.ty(&r.elem, generics),
            syn::Type::Paren(p) => self.ty(&p.elem, generics),
            syn::Type::Group(g) => self.ty(&g.elem, generics),
            syn::Type::Tuple(tu) if tu.elems.is_empty() => Ok(Ty::Unit),
            syn::Type::Tuple(tu) => Ok(Ty::Tuple(
                tu.elems
                    .iter()
                    .map(|e| self.ty(e, generics))
                    .collect::<R<_>>()?,
            )),
            syn::Type::Slice(s) => Ok(Ty::Seq(Box::new(self.ty(&s.elem, generics)?), "slice")),
            syn::Type::Array(a) => Ok(Ty::Seq(Box::new(self.ty(&a.elem, generics)?), "array")),
            syn::Type::Path(p) if p.qself.is_none() => {
                let last = p.path.segments.last().expect("a path has a segment");
                let name = last.ident.to_string();
                let args: Vec<&syn::Type> = match &last.arguments {
                    syn::PathArguments::AngleBracketed(a) => a
                        .args
                        .iter()
                        .filter_map(|x| match x {
                            syn::GenericArgument::Type(t) => Some(t),
                            _ => None,
                        })
                        .collect(),
                    _ => vec![],
                };
                let arg = |i: usize| -> R<Ty> {
                    match args.get(i) {
                        Some(t) => self.ty(t, generics),
                        None => refuse(
                            "missing-type",
                            t,
                            format!("{name} says nothing of what it holds"),
                        ),
                    }
                };
                if let Some((lo, hi)) = int_bounds(&name) {
                    return Ok(Ty::Int { name, lo, hi });
                }
                Ok(match name.as_str() {
                    "bool" => Ty::Bool,
                    "str" | "String" => Ty::Str,
                    "Vec" | "VecDeque" => Ty::Seq(Box::new(arg(0)?), "Vec"),
                    "Box" | "Rc" | "Arc" | "Cow" => arg(0)?,
                    "BTreeSet" => Ty::Set(Box::new(arg(0)?), true),
                    "HashSet" => Ty::Set(Box::new(arg(0)?), false),
                    "BTreeMap" => Ty::Map(Box::new(arg(0)?), Box::new(arg(1)?), true),
                    "HashMap" => Ty::Map(Box::new(arg(0)?), Box::new(arg(1)?), false),
                    "Option" => Ty::Option(Box::new(arg(0)?)),
                    "Result" => Ty::Result(Box::new(arg(0)?)),
                    "Self" => {
                        return refuse(
                            "unsupported",
                            t,
                            "Self is not supported here; name the type",
                        );
                    }
                    _ if generics.contains(&name) => Ty::Var(name),
                    _ => {
                        if let Some(a) = self.aliases.get(&name) {
                            return in_file(a.file, || self.ty(&a.item.ty, generics));
                        }
                        if self.enums.contains_key(&name) {
                            return Ok(Ty::Enum(name));
                        }
                        if let Some(s) = self.structs.get(&name)
                            && has_attr(&s.item.attrs, "model_value")
                        {
                            return Ok(Ty::Sort(name));
                        }
                        return refuse(
                            "unsupported",
                            t,
                            format!("{} has no values a checker can give it", text(t)),
                        );
                    }
                })
            }
            _ => refuse(
                "unsupported",
                t,
                format!("{} has no values a checker can give it", text(t)),
            ),
        }
    }

    /// The `such_that` predicates of a type: an alias's, and those of the aliases it names.
    pub fn wheres_of(&self, t: &syn::Type) -> Vec<(usize, syn::ExprClosure)> {
        let mut out = Vec::new();
        let mut t = t;
        while let syn::Type::Path(p) = strip_ref(t) {
            let Some(last) = p.path.segments.last() else {
                break;
            };
            let Some(a) = self.aliases.get(&last.ident.to_string()) else {
                break;
            };
            if let Some(attr) = find_attr(&a.item.attrs, "such_that")
                && let Ok(c) = attr.parse_args::<syn::ExprClosure>()
            {
                out.push((a.file, c));
            }
            t = &a.item.ty;
        }
        out
    }
}

pub fn strip_ref(t: &syn::Type) -> &syn::Type {
    match t {
        syn::Type::Reference(r) => strip_ref(&r.elem),
        syn::Type::Paren(p) => strip_ref(&p.elem),
        _ => t,
    }
}
