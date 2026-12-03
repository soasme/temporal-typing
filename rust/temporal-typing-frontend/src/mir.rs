//! Bodies with the compiler's meaning: rustc's MIR of each action, operator
//! and function, as Charon writes it (llbc), lowered to IR statements.
//!
//! The specification is read from source (`read.rs`); what a body does is
//! what rustc made of it. Overflow checks, bounds checks, method resolution,
//! `match`, `?` and the like are rustc's, not this front-end's.
//!
//! A reference is the place it borrows: `&mut self.buf[i]` is the path
//! `buf[i]`, its index taken when it is borrowed. The borrow checker makes
//! that sound: while a reference lives, nothing else writes its place. The
//! standard library's functions are opaque, and each one a body calls has
//! its meaning here, as IR (`call`); any other is refused.

use std::collections::{HashMap, HashSet};
use std::path::Path as FsPath;

use charon_lib::ast::*;
use charon_lib::export::CrateData;
use charon_lib::formatter::{FmtCtx, IntoFormatter};
use charon_lib::pretty::FmtWithCtx;

use crate::ir::{self, Document, Expr, Stmt, Value};

/// Charon's options: the standard library opaque, and the checks rustc
/// inserts given back as the operations they check.
pub const CHARON_OPTIONS: &[&str] = &[
    "--opaque",
    "std",
    "--opaque",
    "core",
    "--opaque",
    "alloc",
    "--hide-marker-traits",
    "--reconstruct-fallible-operations",
    "--reconstruct-asserts",
    "--reconstruct-panic-calls",
];

/// rustc's MIR of the cargo package of the current directory, as Charon
/// (`CHARON`, else `charon`) writes it of `cargo build CARGO_ARGS`.
pub fn compile(cargo: &[String]) -> Result<CrateData, String> {
    let bin = std::env::var("CHARON").unwrap_or_else(|_| "charon".into());
    let file = std::env::temp_dir().join(format!("temporal-typing-{}.llbc", std::process::id()));
    let out = std::process::Command::new(&bin)
        .arg("cargo")
        .args(CHARON_OPTIONS)
        .arg("--dest-file")
        .arg(&file)
        .arg("--")
        .args(cargo)
        .output()
        .map_err(|e| format!("{bin}: {e}"))?;
    let data = if out.status.success() {
        read(&file)
    } else {
        Err(format!(
            "{bin} failed:\n{}",
            String::from_utf8_lossy(&out.stderr)
        ))
    };
    let _ = std::fs::remove_file(&file);
    data
}

/// Read an llbc file Charon wrote.
pub fn read(path: &FsPath) -> Result<CrateData, String> {
    CrateData::deserialize_from_file(path, charon_lib::options::SerializationFormat::Json)
        .map_err(|e| format!("{}: {e}", path.display()))
}

/// Replace each body of `doc` that `data` has rustc's MIR of with that MIR,
/// lowered; refuse, with a diagnostic, a body the lowering cannot give its
/// meaning. Returns how many bodies were replaced.
pub fn apply(doc: &mut Document, data: &CrateData) -> usize {
    replace(doc, data, false)
}

/// As `apply`, and a body of no MIR, which Charon did not compile, is
/// refused: no model is checked of the source's meaning of a body.
pub fn apply_all(doc: &mut Document, data: &CrateData) -> usize {
    replace(doc, data, true)
}

fn replace(doc: &mut Document, data: &CrateData, all: bool) -> usize {
    let k = &data.translated;
    let fmt = k.into_fmt();
    let decl = |file: &str, line: usize| -> Option<&FunDecl> {
        k.fun_decls.iter().find(|f| {
            let sp = f.item_meta.span.data();
            sp.beg.line as usize == line
                && matches!(&k.files[sp.file_id].name, FileName::Local(p) if same_file(p, file))
                && matches!(f.body, Body::Structured(_))
        })
    };
    let files = doc.files.clone();
    // the crate's own routines a body may call: an operator, or a function
    let mut callees = HashMap::new();
    for spec in &doc.specs {
        for o in &spec.operators {
            if let Some(f) = decl(&files[o.at.0], o.at.1) {
                callees.insert(f.def_id, Callee::Operator(o.name.clone()));
            }
        }
    }
    for g in &doc.functions {
        if let Some(f) = decl(&files[g.at.0], g.at.1) {
            callees.insert(f.def_id, Callee::Function(g.qualname.clone()));
        }
    }
    let callees = &callees;
    let mut replaced = 0;
    let mut diagnostics = Vec::new();
    for spec in &mut doc.specs {
        let fields = Fields {
            vars: spec.variables.iter().map(|f| f.name.clone()).collect(),
            consts: spec.constants.iter().map(|f| f.name.clone()).collect(),
        };
        for a in &mut spec.actions {
            if a.body.is_none() {
                continue;
            }
            let Some(f) = decl(&files[a.at.0], a.at.1) else {
                if all {
                    diagnostics.push(uncompiled(a.at, &a.name));
                }
                continue;
            };
            let params: Vec<String> = a.params.iter().map(|p| p.name.clone()).collect();
            match Lowering::new(k, &fmt, f, Some(&fields), &params, a.at)
                .calling(callees)
                .body()
            {
                Ok(b) => {
                    a.body = Some(b);
                    replaced += 1;
                }
                Err(e) => diagnostics.push(refusal(a.at, &a.name, e)),
            }
        }
        for o in &mut spec.operators {
            let Some(f) = decl(&files[o.at.0], o.at.1) else {
                if all {
                    diagnostics.push(uncompiled(o.at, &o.name));
                }
                continue;
            };
            let params: Vec<String> = o.params.iter().map(|p| p.name.clone()).collect();
            match Lowering::new(k, &fmt, f, Some(&fields), &params, o.at)
                .calling(callees)
                .body()
            {
                Ok(b) => {
                    o.body = b;
                    replaced += 1;
                }
                Err(e) => diagnostics.push(refusal(o.at, &o.name, e)),
            }
        }
    }
    for g in &mut doc.functions {
        let Some(f) = decl(&files[g.at.0], g.at.1) else {
            if all {
                diagnostics.push(uncompiled(g.at, &g.name));
            }
            continue;
        };
        let params: Vec<String> = g.params.iter().map(|p| p.name.clone()).collect();
        match Lowering::new(k, &fmt, f, None, &params, g.at)
            .calling(callees)
            .body()
        {
            Ok(b) => {
                g.body = b;
                replaced += 1;
            }
            Err(e) => diagnostics.push(refusal(g.at, &g.name, e)),
        }
    }
    for d in diagnostics {
        let i = doc.diagnostics.len();
        // the models of the routine's file are refused with it
        for m in doc.models.iter_mut().filter(|m| m.at.0 == d.at.0) {
            m.diagnostics.push(i);
        }
        doc.diagnostics.push(d);
    }
    replaced
}

fn uncompiled(at: ir::At, name: &str) -> ir::Diagnostic {
    ir::Diagnostic {
        code: "unsupported",
        severity: "error",
        at,
        message: format!("{name}: no MIR of it: the cargo build Charon ran did not compile it"),
    }
}

fn refusal(at: ir::At, name: &str, e: String) -> ir::Diagnostic {
    ir::Diagnostic {
        code: "unsupported",
        severity: "error",
        at,
        message: format!("{name}: rustc's MIR of it has {e}"),
    }
}

/// Whether two paths name one file: one ends with the other.
fn same_file(a: &FsPath, b: &str) -> bool {
    let b = FsPath::new(b);
    let (ca, cb): (Vec<_>, Vec<_>) = (a.components().collect(), b.components().collect());
    let n = ca.len().min(cb.len());
    n > 0 && ca[ca.len() - n..] == cb[cb.len() - n..]
}

/// The specification's fields: what `self.f` is.
struct Fields {
    vars: Vec<String>,
    consts: Vec<String>,
}

type R<T> = Result<T, String>;

/// Where a value is: a root, and steps into it.
#[derive(Clone, Debug)]
struct Path {
    root: Root,
    steps: Vec<Step>,
}

#[derive(Clone, Debug)]
enum Root {
    /// The specification itself, `*self`: a field of it is a variable.
    Spec,
    Var(String),
    Const(String),
    Local(String),
    /// A constant or a static: its value.
    Value(Expr),
}

#[derive(Clone, Debug)]
enum Step {
    /// A tuple's field `i` of `n`.
    Field(usize, usize),
    /// A sequence's element.
    At(Expr),
    /// A variant's field `i` of `n`, the variant `tag`.
    Down(String, usize, usize),
}

/// An operand: a value, or a reference to a place.
enum Arg {
    Value(Expr),
    Ref(Path),
}

struct Lowering<'a> {
    k: &'a TranslatedCrate,
    fmt: &'a FmtCtx<'a>,
    f: &'a FunDecl,
    fields: Option<&'a Fields>,
    params: &'a [String],
    at: ir::At,
    /// The IR name of each local.
    names: Vec<String>,
    /// Each reference local: the place it borrows.
    refs: HashMap<LocalId, Path>,
    fresh: usize,
    /// Each local holding a closure: the function it is, of IR.
    closures: HashMap<LocalId, Expr>,
    /// The locals holding an iterator over a set or a map's values, whose
    /// order a checker does not keep.
    unordered: HashSet<String>,
    /// Whether the call being lowered iterates in no kept order: of its
    /// arguments, then of its result.
    no_order: bool,
    /// A closure's body: the local of what it captured, which it may not
    /// change.
    captured: Option<String>,
    /// The crate's own routines a call may be of.
    callees: Option<&'a HashMap<FunDeclId, Callee>>,
}

/// A routine of the crate, as the IR names it.
#[derive(Clone, Debug)]
enum Callee {
    /// A method of the specification reading its state.
    Operator(String),
    /// A function, by its qualified name.
    Function(String),
}

fn op(name: &'static str, args: Vec<Expr>) -> Expr {
    Expr::op(name, args)
}

fn ranged(name: &'static str, args: Vec<Expr>, range: (i64, i64)) -> Expr {
    Expr::Op {
        op: name,
        args,
        range: Some(range),
    }
}

fn fail(message: &str, at: ir::At) -> Stmt {
    Stmt::Fail {
        message: message.to_string(),
        at,
    }
}

fn int_range(t: &IntegerTy) -> (i64, i64) {
    use IntTy::*;
    use UIntTy::*;
    match t {
        IntegerTy::Signed(I8) => (i8::MIN as i64, i8::MAX as i64),
        IntegerTy::Signed(I16) => (i16::MIN as i64, i16::MAX as i64),
        IntegerTy::Signed(I32) => (i32::MIN as i64, i32::MAX as i64),
        IntegerTy::Signed(_) => (i64::MIN, i64::MAX),
        IntegerTy::Unsigned(U8) => (0, u8::MAX as i64),
        IntegerTy::Unsigned(U16) => (0, u16::MAX as i64),
        IntegerTy::Unsigned(U32) => (0, u32::MAX as i64),
        IntegerTy::Unsigned(_) => (0, i64::MAX),
    }
}

/// A name without its generic arguments: `alloc::vec::{Vec}::push`.
///
/// A `[T]` that opens an impl's braces is the slice type, written `[T]`:
/// `core::slice::{[T]}::len`.
fn plain(name: &str) -> String {
    let mut out = String::new();
    let mut depth = 0;
    for c in name.chars() {
        match c {
            '[' if depth == 0 && (out.ends_with('{') || out.ends_with('&')) => {
                out.push_str("[T]");
                depth += 1;
            }
            '<' | '[' => depth += 1,
            '>' | ']' if depth > 0 => depth -= 1,
            _ if depth == 0 => out.push(c),
            _ => {}
        }
    }
    out
}

impl<'a> Lowering<'a> {
    fn new(
        k: &'a TranslatedCrate,
        fmt: &'a FmtCtx<'a>,
        f: &'a FunDecl,
        fields: Option<&'a Fields>,
        params: &'a [String],
        at: ir::At,
    ) -> Self {
        Lowering {
            k,
            fmt,
            f,
            fields,
            params,
            at,
            names: Vec::new(),
            refs: HashMap::new(),
            fresh: 0,
            closures: HashMap::new(),
            unordered: HashSet::new(),
            no_order: false,
            captured: None,
            callees: None,
        }
    }

    fn calling(mut self, callees: &'a HashMap<FunDeclId, Callee>) -> Self {
        self.callees = Some(callees);
        self
    }

    fn body(mut self) -> R<Vec<Stmt>> {
        let Body::Structured(body) = &self.f.body else {
            return Err("no body".into());
        };
        let locals = &body.locals;
        let mut seen: HashMap<String, usize> = HashMap::new();
        for l in locals.locals.iter() {
            *seen.entry(l.name.clone().unwrap_or_default()).or_default() += 1;
        }
        self.names = locals
            .locals
            .iter()
            .map(|l| match &l.name {
                Some(n) if seen[n] == 1 && l.index.index() != 0 => n.clone(),
                Some(n) => format!("{n}#{}", l.index.index()),
                None => format!("_{}", l.index.index()),
            })
            .collect();
        let mut out = Vec::new();
        // the arguments: `self` is the specification; the rest are the parameters
        let mut next_param = 0;
        for l in locals.locals.iter().skip(1).take(locals.arg_count) {
            let is_self = l.name.as_deref() == Some("self") && self.fields.is_some();
            if is_self {
                self.refs.insert(
                    l.index,
                    Path {
                        root: Root::Spec,
                        steps: vec![],
                    },
                );
                continue;
            }
            let p = self
                .params
                .get(next_param)
                .ok_or("an argument the specification does not name")?;
            next_param += 1;
            let name = self.names[l.index.index()].clone();
            out.push(Stmt::Assign {
                var: None,
                local: Some(name.clone()),
                value: Expr::Param { name: p.clone() },
            });
            // a shared reference passed in is the value it borrows; a write
            // through a mutable one would be the caller's
            if let TyKind::Ref(_, _, kind) = l.ty.kind() {
                if matches!(kind, RefKind::Mut) {
                    return Err(format!("the parameter {p}, a mutable reference"));
                }
                self.refs.insert(
                    l.index,
                    Path {
                        root: Root::Local(name),
                        steps: vec![],
                    },
                );
            }
        }
        out.extend(self.block(&body.body)?);
        Ok(out)
    }

    fn fresh(&mut self, base: &str) -> String {
        self.fresh += 1;
        format!("{base}#m{}", self.fresh)
    }

    fn block(&mut self, b: &llbc_ast::Block) -> R<Vec<Stmt>> {
        let mut out = Vec::new();
        for s in &b.statements {
            self.stmt(s, &mut out)?;
        }
        Ok(out)
    }

    fn stmt(&mut self, s: &llbc_ast::Statement, out: &mut Vec<Stmt>) -> R<()> {
        use llbc_ast::StatementKind as K;
        match &s.kind {
            K::Assign(place, rv) => self.assign(place, rv, out),
            K::Call { call, dest, .. } => self.call(call, dest, out),
            K::Switch { data, branches } => {
                let st = self.switch(data, branches)?;
                out.extend(st);
                Ok(())
            }
            K::Loop(body) => {
                let body = self.block(body)?;
                out.push(Stmt::While {
                    cond: Expr::lit(Value::Bool(true)),
                    body,
                    at: self.at,
                });
                Ok(())
            }
            K::Break(0) => {
                out.push(Stmt::Break);
                Ok(())
            }
            K::Continue(0) => {
                out.push(Stmt::Continue);
                Ok(())
            }
            K::Break(_) | K::Continue(_) => Err("a labelled break or continue".into()),
            K::Panic { .. } => {
                out.push(fail("panic", self.at));
                Ok(())
            }
            K::Assert { assert, .. } => {
                let cond = self.value(&assert.cond, out)?;
                let failed = if assert.expected {
                    Expr::negate(cond)
                } else {
                    cond
                };
                out.push(Stmt::If {
                    cond: failed,
                    then: vec![fail("a check rustc inserts fails", self.at)],
                    otherwise: vec![],
                });
                Ok(())
            }
            K::Return => {
                out.extend(self.ret()?);
                Ok(())
            }
            K::UndefinedBehavior => {
                out.push(fail("undefined behaviour", self.at));
                Ok(())
            }
            K::StorageLive(_)
            | K::StorageDead(_)
            | K::Drop { .. }
            | K::PlaceMention(_)
            | K::Borrowck(_)
            | K::Nop => Ok(()),
            K::DropEmptyBox { .. } => Ok(()),
            K::UnwindResume | K::UnwindTerminate(..) => Ok(()),
            K::SetDiscriminant(..) => Err("a variant set in place".into()),
            K::InlineAsm { .. } => Err("inline assembly".into()),
        }
    }

    /// The routine ends: an action or function returning `Result` refuses at `Err`.
    fn ret(&mut self) -> R<Vec<Stmt>> {
        let Body::Structured(body) = &self.f.body else {
            unreachable!()
        };
        let ty = &body.locals.locals[LocalId::ZERO].ty;
        // a reference returned is the value it borrows
        let value = match self.refs.get(&LocalId::ZERO).cloned() {
            Some(p) => self.read(&p),
            None => Expr::local(&self.names[0]),
        };
        if ty.is_unit() {
            return Ok(vec![Stmt::Return { value: None }]);
        }
        if self.captured.is_some() {
            return Ok(vec![Stmt::Return { value: Some(value) }]);
        }
        if let Some(tags) = self.variants(ty)
            && tags == ["Ok", "Err"]
            && self.adt_name(ty).as_deref() == Some("core::result::Result")
        {
            let v = self.fresh("ok");
            let ok = Expr::Case {
                of: Box::new(value.clone()),
                arms: vec![ir::Arm {
                    tag: "Ok".into(),
                    binds: vec![v.clone()],
                    body: Expr::local(&v),
                }],
                otherwise: None,
            };
            return Ok(vec![Stmt::If {
                cond: Expr::op(
                    "variant.is",
                    vec![value, Expr::lit(Value::Str("Err".into()))],
                ),
                then: vec![Stmt::Refuse { at: self.at }],
                otherwise: vec![Stmt::Return { value: Some(ok) }],
            }]);
        }
        Ok(vec![Stmt::Return { value: Some(value) }])
    }

    fn switch(
        &mut self,
        data: &SwitchData,
        branches: &charon_lib::ids::IndexVec<BranchId, llbc_ast::Block>,
    ) -> R<Vec<Stmt>> {
        let mut out = Vec::new();
        let (scrutinee, tags) = match &data.scrutinee {
            SwitchScrutinee::Value(o) => (self.value(o, &mut out)?, None),
            SwitchScrutinee::Discriminant(p) => {
                let path = self.place(p)?;
                let tags = self
                    .discriminated(&p.ty)
                    .ok_or("a match on what is not an enum")?;
                (self.read(&path), Some(tags))
            }
        };
        let cond = |c: &ConstantExpr| -> R<Expr> {
            Ok(match &tags {
                Some(tags) => {
                    let found = match c.kind() {
                        ConstantExprKind::Integer(v) => tags.iter().find(|t| t.2 == int_value(v)),
                        ConstantExprKind::Discriminant(_, v) => tags.get(v.index()),
                        _ => return Err("a match on a discriminant of no variant".into()),
                    };
                    let tag = &found.ok_or("a discriminant of no variant")?.0;
                    op(
                        "variant.is",
                        vec![scrutinee.clone(), Expr::lit(Value::Str(tag.clone()))],
                    )
                }
                None => op("eq", vec![scrutinee.clone(), constant(c)?]),
            })
        };
        let mut otherwise = match data.fallback {
            Some(b) => self.block(&branches[b])?,
            None => vec![fail("no arm matches the value", self.at)],
        };
        for (c, b) in data.branches.iter().rev() {
            let then = self.block(&branches[*b])?;
            otherwise = vec![Stmt::If {
                cond: cond(c)?,
                then,
                otherwise,
            }];
        }
        out.extend(otherwise);
        Ok(out)
    }

    /// The variants of an enum type, by discriminant order: each tag and
    /// how many fields it has. The standard library's are opaque, but
    /// `Option`'s and `Result`'s are Rust's.
    fn enum_of(&self, ty: &Ty) -> Option<Vec<(String, usize)>> {
        Some(
            self.discriminated(ty)?
                .into_iter()
                .map(|(t, n, _)| (t, n))
                .collect(),
        )
    }

    /// The variants of an enum type, by discriminant order: each tag, how
    /// many fields it has, and its discriminant.
    fn discriminated(&self, ty: &Ty) -> Option<Vec<(String, usize, i128)>> {
        let TyKind::Adt(r) = ty.kind() else {
            return None;
        };
        if r.builtin.is_some() {
            return None;
        }
        let decl = self.k.type_decls.get(r.id)?;
        match &decl.kind {
            TypeDeclKind::Enum(vs) => Some(
                vs.iter()
                    .map(|v| (v.name.clone(), v.fields.len(), int_value(&v.discriminant)))
                    .collect(),
            ),
            _ => match plain(&decl.item_meta.name.with_ctx(self.fmt).to_string()).as_str() {
                "core::option::Option" => Some(vec![("None".into(), 0, 0), ("Some".into(), 1, 1)]),
                "core::result::Result" => Some(vec![("Ok".into(), 1, 0), ("Err".into(), 1, 1)]),
                _ => None,
            },
        }
    }

    /// The tags of an enum type, by discriminant order.
    fn variants(&self, ty: &Ty) -> Option<Vec<String>> {
        Some(self.enum_of(ty)?.into_iter().map(|(t, _)| t).collect())
    }

    fn adt_name(&self, ty: &Ty) -> Option<String> {
        let TyKind::Adt(r) = ty.kind() else {
            return None;
        };
        if r.builtin.is_some() {
            return None;
        }
        let id = r.id;
        Some(plain(
            &self
                .k
                .type_decls
                .get(id)?
                .item_meta
                .name
                .with_ctx(self.fmt)
                .to_string(),
        ))
    }

    fn is_tuple(ty: &Ty) -> Option<usize> {
        match ty.kind() {
            TyKind::Adt(r) if r.builtin == Some(BuiltinAdt::Tuple) => Some(r.generics.types.len()),
            _ => None,
        }
    }

    /// The place `p` is: a path, through references.
    fn place(&mut self, p: &Place) -> R<Path> {
        match &p.kind {
            PlaceKind::Local(id) => {
                if let Some(r) = self.refs.get(id) {
                    return Ok(r.clone());
                }
                Ok(Path {
                    root: Root::Local(self.names[id.index()].clone()),
                    steps: vec![],
                })
            }
            PlaceKind::Projection(b) => {
                let (base, elem) = &**b;
                match elem {
                    ProjectionElem::Deref => {
                        // a reference is the place it borrows; so is a Box
                        let PlaceKind::Local(id) = &base.kind else {
                            return self.place(base);
                        };
                        self.refs
                            .get(id)
                            .cloned()
                            .ok_or_else(|| "a dereference of what is not a borrow".to_string())
                    }
                    ProjectionElem::Field(variant, field) => {
                        let mut path = self.place(base)?;
                        if matches!(path.root, Root::Spec)
                            && path.steps.is_empty()
                            && variant.is_none()
                        {
                            let name = self.field_name(&base.ty, field.index())?;
                            let fields = self.fields.ok_or("a field of no specification")?;
                            path.root = if fields.vars.contains(&name) {
                                Root::Var(name)
                            } else if fields.consts.contains(&name) {
                                Root::Const(name)
                            } else {
                                return Err(format!(
                                    "the field {name}, of no #[state] or #[constant]"
                                ));
                            };
                            return Ok(path);
                        }
                        match variant {
                            Some(v) => {
                                let (tag, n) = self.variant_of(&base.ty, v.index())?;
                                path.steps.push(Step::Down(tag, field.index(), n));
                            }
                            None => {
                                let n = Self::is_tuple(&base.ty)
                                    .or_else(|| self.closure_of(&base.ty).map(|(_, n)| n))
                                    .ok_or("a field of a struct as a value")?;
                                path.steps.push(Step::Field(field.index(), n));
                            }
                        }
                        Ok(path)
                    }
                    ProjectionElem::Index {
                        offset,
                        from_end: false,
                    } => {
                        let mut path = self.place(base)?;
                        let mut out = Vec::new();
                        let ix = self.value(offset, &mut out)?;
                        if !out.is_empty() {
                            return Err("an index that is not a value".into());
                        }
                        path.steps.push(Step::At(ix));
                        Ok(path)
                    }
                    _ => Err("a slice or pointer projection".into()),
                }
            }
            PlaceKind::Global(g) => Ok(Path {
                root: Root::Value(self.global(g.id)?),
                steps: vec![],
            }),
        }
    }

    fn field_name(&self, ty: &Ty, i: usize) -> R<String> {
        let TyKind::Adt(r) = ty.kind() else {
            return Err("a field of what is not a struct".into());
        };
        if r.builtin.is_some() {
            return Err("a field of what is not a struct".into());
        }
        let id = r.id;
        match &self.k.type_decls.get(id).ok_or("an unknown type")?.kind {
            TypeDeclKind::Struct(fs) => fs
                .iter()
                .nth(i)
                .map(|f| f.name.clone())
                .filter(|n| !n.is_empty())
                .ok_or_else(|| "a field with no name".to_string()),
            _ => Err("a field of what is not a struct".into()),
        }
    }

    fn variant_of(&self, ty: &Ty, v: usize) -> R<(String, usize)> {
        let vs = self.enum_of(ty).ok_or("a variant of what is not an enum")?;
        vs.get(v)
            .cloned()
            .ok_or_else(|| "no such variant".to_string())
    }

    fn root(r: &Root) -> R<Expr> {
        Ok(match r {
            Root::Var(n) => Expr::var(n),
            Root::Const(n) => Expr::Const { name: n.clone() },
            Root::Local(n) => Expr::local(n),
            Root::Value(v) => v.clone(),
            Root::Spec => return Err("the specification as a value".into()),
        })
    }

    fn read(&mut self, p: &Path) -> Expr {
        let mut v = match Self::root(&p.root) {
            Ok(v) => v,
            Err(_) => return Expr::lit(Value::None),
        };
        for s in &p.steps {
            v = match s {
                Step::Field(i, _) => op("tuple.get", vec![v, Expr::int(*i as i128)]),
                Step::At(ix) => op("seq.at", vec![v, ix.clone()]),
                Step::Down(tag, i, n) => {
                    let binds: Vec<String> = (0..*n).map(|_| self.fresh("f")).collect();
                    Expr::Case {
                        of: Box::new(v),
                        arms: vec![ir::Arm {
                            tag: tag.clone(),
                            binds: binds.clone(),
                            body: Expr::local(&binds[*i]),
                        }],
                        otherwise: None,
                    }
                }
            };
        }
        v
    }

    /// `v` with the part at `steps` replaced by `value`.
    fn write_at(&mut self, v: Expr, steps: &[Step], value: Expr) -> Expr {
        match steps.split_first() {
            None => value,
            Some((Step::At(ix), rest)) => {
                let part = self.write_at(op("seq.at", vec![v.clone(), ix.clone()]), rest, value);
                op("seq.set", vec![v, ix.clone(), part])
            }
            Some((Step::Field(i, n), rest)) => {
                let items = (0..*n)
                    .map(|j| {
                        let get = op("tuple.get", vec![v.clone(), Expr::int(j as i128)]);
                        if j == *i {
                            self.write_at(get, rest, value.clone())
                        } else {
                            get
                        }
                    })
                    .collect();
                Expr::Tuple { items }
            }
            Some((Step::Down(tag, i, n), rest)) => {
                let binds: Vec<String> = (0..*n).map(|_| self.fresh("f")).collect();
                let part = self.write_at(Expr::local(&binds[*i]), rest, value);
                let of = (0..*n)
                    .map(|j| {
                        if j == *i {
                            part.clone()
                        } else {
                            Expr::local(&binds[j])
                        }
                    })
                    .collect();
                Expr::Case {
                    of: Box::new(v),
                    arms: vec![ir::Arm {
                        tag: tag.clone(),
                        binds,
                        body: Expr::variant(tag, of),
                    }],
                    otherwise: None,
                }
            }
        }
    }

    fn write(&mut self, p: &Path, value: Expr) -> R<Stmt> {
        if let Root::Local(n) = &p.root
            && self.captured.as_ref() == Some(n)
        {
            return Err("a closure that changes what it captures".into());
        }
        let whole = Self::root(&p.root)?;
        let value = self.write_at(whole, &p.steps, value);
        Ok(match &p.root {
            Root::Var(n) => Stmt::Assign {
                var: Some(n.clone()),
                local: None,
                value,
            },
            Root::Local(n) => Stmt::Assign {
                var: None,
                local: Some(n.clone()),
                value,
            },
            Root::Const(n) => return Err(format!("a write of the constant {n}")),
            Root::Value(_) => return Err("a write of a constant".into()),
            Root::Spec => return Err("a write of the whole specification".into()),
        })
    }

    /// A path whose indexes are taken now, so that a later write of the
    /// index's local does not move the reference.
    fn pinned(&mut self, mut p: Path, out: &mut Vec<Stmt>) -> Path {
        for s in &mut p.steps {
            if let Step::At(ix) = s
                && !matches!(ix, Expr::Lit { .. })
            {
                let n = self.fresh("ix");
                out.push(Stmt::Assign {
                    var: None,
                    local: Some(n.clone()),
                    value: ix.clone(),
                });
                *ix = Expr::local(&n);
            }
        }
        p
    }

    fn is_ref(ty: &Ty) -> bool {
        matches!(ty.kind(), TyKind::Ref(..))
    }

    fn arg(&mut self, o: &Operand, out: &mut Vec<Stmt>) -> R<Arg> {
        if let Operand::Copy(p, ..) | Operand::Move(p) | Operand::Read(p) = o
            && let PlaceKind::Local(id) = &p.kind
            && let Some(f) = self.closures.get(id)
        {
            return Ok(Arg::Value(f.clone()));
        }
        match o {
            Operand::Copy(p, ..) | Operand::Move(p) | Operand::Read(p) if Self::is_ref(&p.ty) => {
                if let PlaceKind::Local(id) = &p.kind
                    && let Some(r) = self.refs.get(id)
                {
                    return Ok(Arg::Ref(r.clone()));
                }
                // a reference read from a place: its value, as a shared one is
                let target = Place {
                    kind: PlaceKind::Projection(Box::new((p.clone(), ProjectionElem::Deref))),
                    ty: p.ty.clone(),
                };
                let path = self.place(&target)?;
                Ok(Arg::Ref(path))
            }
            _ => Ok(Arg::Value(self.value(o, out)?)),
        }
    }

    /// An operand's value; a reference's is the value it borrows.
    fn value(&mut self, o: &Operand, out: &mut Vec<Stmt>) -> R<Expr> {
        match o {
            Operand::Const(c) => constant(c),
            Operand::Copy(p, ..) | Operand::Move(p) | Operand::Read(p) => {
                if Self::is_ref(&p.ty) {
                    return match self.arg(o, out)? {
                        Arg::Ref(path) => Ok(self.read(&path)),
                        Arg::Value(v) => Ok(v),
                    };
                }
                let path = self.place(p)?;
                Ok(self.read(&path))
            }
        }
    }

    fn assign(&mut self, place: &Place, rv: &Rvalue, out: &mut Vec<Stmt>) -> R<()> {
        // a reference local is the place it borrows
        if let PlaceKind::Local(id) = &place.kind
            && Self::is_ref(&place.ty)
        {
            let path = match rv {
                Rvalue::Ref { place: p, .. } => self.place(p)?,
                Rvalue::Use(o, _) => match self.arg(o, out)? {
                    Arg::Ref(p) => p,
                    Arg::Value(_) => return Err("a reference that is not a borrow".into()),
                },
                _ => return Err("a reference made of what is not a borrow".into()),
            };
            let path = self.pinned(path, out);
            self.refs.insert(*id, path);
            return Ok(());
        }
        if let (PlaceKind::Local(id), Rvalue::Aggregate(AggregateKind::Adt(..), ops)) =
            (&place.kind, rv)
            && let Some((body, _)) = self.closure_of(&place.ty)
        {
            let mut captures = Vec::new();
            for o in ops {
                captures.push(self.value(o, out)?);
            }
            let f = self.closure(body, captures)?;
            self.closures.insert(*id, f);
            return Ok(());
        }
        let value = self.rvalue(rv, &place.ty, out)?;
        let path = self.place(place)?;
        let st = self.write(&path, value)?;
        out.push(st);
        Ok(())
    }

    /// A closure type's body and how many captures it has.
    fn closure_of(&self, ty: &Ty) -> Option<(FunDeclId, usize)> {
        let TyKind::Adt(r) = ty.kind() else {
            return None;
        };
        if r.builtin.is_some() {
            return None;
        }
        let decl = self.k.type_decls.get(r.id)?;
        let TypeSource::Closure { info } = &decl.src else {
            return None;
        };
        let n = match &decl.kind {
            TypeDeclKind::Struct(fs) => fs.len(),
            _ => 0,
        };
        Some((info.closure_body.id, n))
    }

    /// The closure of body `body` that captured `captures`, as a function:
    /// rustc's MIR of its body, made an expression.
    fn closure(&mut self, body: FunDeclId, captures: Vec<Expr>) -> R<Expr> {
        let f = self.k.fun_decls.get(body).ok_or("a closure of no body")?;
        let mut inner = Lowering::new(self.k, self.fmt, f, None, &[], self.at);
        inner.fresh = self.fresh;
        inner.callees = self.callees;
        let (params, stmts, fresh) = inner.closure_body(captures)?;
        self.fresh = fresh;
        Ok(Expr::func(params, expression(&stmts)?))
    }

    /// A closure's body, `call(&self, (args...))`: its parameters and its
    /// statements, each local named apart from the caller's.
    fn closure_body(mut self, captures: Vec<Expr>) -> R<(Vec<String>, Vec<Stmt>, usize)> {
        let Body::Structured(body) = &self.f.body else {
            return Err("a closure of no body".into());
        };
        let locals = &body.locals;
        if locals.arg_count != 2 {
            return Err("a closure not called with a tuple".into());
        }
        self.fresh += 1;
        let tag = self.fresh;
        self.names = locals
            .locals
            .iter()
            .map(|l| match &l.name {
                Some(n) => format!("{n}#c{tag}_{}", l.index.index()),
                None => format!("_{}#c{tag}", l.index.index()),
            })
            .collect();
        let state = &locals.locals[LocalId::new(1)];
        let args = &locals.locals[LocalId::new(2)];
        let n = Self::is_tuple(&args.ty).ok_or("a closure not called with a tuple")?;
        let params: Vec<String> = (0..n).map(|_| self.fresh("a")).collect();
        let captured = self.fresh("captured");
        let mut out = vec![
            Stmt::Assign {
                var: None,
                local: Some(captured.clone()),
                value: Expr::Tuple { items: captures },
            },
            Stmt::Assign {
                var: None,
                local: Some(self.names[2].clone()),
                value: Expr::Tuple {
                    items: params.iter().map(|p| Expr::local(p)).collect(),
                },
            },
        ];
        let captures = Path {
            root: Root::Local(captured.clone()),
            steps: vec![],
        };
        if Self::is_ref(&state.ty) {
            self.refs.insert(state.index, captures);
        } else {
            out.push(Stmt::Assign {
                var: None,
                local: Some(self.names[1].clone()),
                value: Expr::local(&captured),
            });
        }
        self.captured = Some(captured);
        out.extend(self.block(&body.body)?);
        Ok((params, out, self.fresh))
    }

    fn rvalue(&mut self, rv: &Rvalue, ty: &Ty, out: &mut Vec<Stmt>) -> R<Expr> {
        match rv {
            Rvalue::Use(o, _) => self.value(o, out),
            Rvalue::BinaryOp(b, x, y) => {
                let xt = operand_ty(x);
                let (a, c) = (self.value(x, out)?, self.value(y, out)?);
                binary(b, a, c, xt)
            }
            Rvalue::UnaryOp(u, x) => {
                let xt = operand_ty(x);
                let a = self.value(x, out)?;
                match u {
                    UnOp::Not if matches!(xt.kind(), TyKind::Scalar(ScalarTy::Bool)) => {
                        Ok(Expr::negate(a))
                    }
                    UnOp::Neg(m) => {
                        let r = int_ty(xt)
                            .map(|t| int_range(&t))
                            .ok_or("- of what is not an integer")?;
                        Ok(overflowing("int.neg", vec![a], r, *m))
                    }
                    UnOp::Cast(CastKind::Scalar(to)) => cast(a, xt, to),
                    _ => Err("a bitwise not or a cast of no integer".into()),
                }
            }
            Rvalue::Aggregate(kind, ops) => {
                let mut items = Vec::new();
                for o in ops {
                    items.push(self.value(o, out)?);
                }
                match kind {
                    AggregateKind::Adt(r, variant, _) => match (r.builtin, variant) {
                        (Some(BuiltinAdt::Tuple), _) => {
                            if items.is_empty() {
                                Ok(Expr::lit(Value::None))
                            } else {
                                Ok(Expr::Tuple { items })
                            }
                        }
                        (None, Some(v)) => {
                            let (tag, _) = self.variant_of(ty, v.index())?;
                            Ok(Expr::variant(&tag, items))
                        }
                        _ => Err("a struct as a value".into()),
                    },
                    AggregateKind::Array(..) => Ok(Expr::Seq { items }),
                    AggregateKind::RawPtr(..) => Err("a raw pointer".into()),
                }
            }
            Rvalue::Repeat { operand, count, .. } => {
                let v = self.value(operand, out)?;
                Ok(op(
                    "seq.repeat",
                    vec![Expr::Seq { items: vec![v] }, constant(count)?],
                ))
            }
            Rvalue::Ref { .. } => Err("a borrow kept in a value".into()),
            Rvalue::Discriminant(p) => {
                // the variant's discriminant, which a switch then compares
                let tags = self
                    .discriminated(&p.ty)
                    .ok_or("a discriminant of what is not an enum")?;
                let path = self.place(p)?;
                let x = self.read(&path);
                let mut e = Expr::int(tags.last().ok_or("an enum of no variant")?.2);
                for (tag, _, d) in tags.iter().rev().skip(1) {
                    e = Expr::If {
                        cond: Box::new(op(
                            "variant.is",
                            vec![x.clone(), Expr::lit(Value::Str(tag.clone()))],
                        )),
                        then: Box::new(Expr::int(*d)),
                        otherwise: Box::new(e),
                    };
                }
                Ok(e)
            }
            _ => Err("a raw pointer or a nullary operation".into()),
        }
    }

    fn call(&mut self, call: &Call, dest: &Place, out: &mut Vec<Stmt>) -> R<()> {
        let FnOperand::Regular(ptr) = &call.func else {
            return Err("a call of a function pointer".into());
        };
        let name = plain(&ptr.with_ctx(self.fmt).to_string());
        let callee = match &*ptr.kind {
            FnPtrKind::Fun(id) => self.k.fun_decls.get(*id),
            FnPtrKind::Trait(..) => None,
        };
        let full = callee
            .map(|f| plain(&f.item_meta.name.with_ctx(self.fmt).to_string()))
            .unwrap_or(name.clone());
        let mut args = Vec::new();
        let mut tys = Vec::new();
        for a in &call.args {
            args.push(self.arg(a, out)?);
            tys.push(operand_ty(a).clone());
        }
        if std::env::var_os("TEMPORAL_TYPING_MIR_DEBUG").is_some() {
            eprintln!("call {full} ({name})");
        }
        if let FnPtrKind::Fun(id) = &*ptr.kind
            && let Some(c) = self.callees.and_then(|m| m.get(id)).cloned()
        {
            let v = self.apply_callee(&c, &args)?;
            let path = self.place(dest)?;
            let st = self.write(&path, v)?;
            out.push(st);
            return Ok(());
        }
        self.no_order = call.args.iter().any(|a| match a {
            Operand::Copy(p, ..) | Operand::Move(p) | Operand::Read(p) => self.unordered_place(p),
            Operand::Const(_) => false,
        });
        let result = self.std_call(&full, args, &tys, &dest.ty, out)?;
        if let Ok(Path {
            root: Root::Local(n),
            ..
        }) = self.place(dest)
        {
            if self.no_order {
                self.unordered.insert(n);
            } else {
                self.unordered.remove(&n);
            }
        }
        match result {
            Called::Value(v) => {
                if Self::is_ref(&dest.ty) {
                    return Err(format!("{full}, which returns a reference"));
                }
                let path = self.place(dest)?;
                let st = self.write(&path, v)?;
                out.push(st);
            }
            Called::Ref(p) => {
                let PlaceKind::Local(id) = &dest.kind else {
                    return Err("a reference returned into a place".into());
                };
                let p = self.pinned(p, out);
                self.refs.insert(*id, p);
            }
            Called::Nothing => {}
        }
        Ok(())
    }
}

/// What a call gives: a value, a reference to a place, or nothing.
enum Called {
    Value(Expr),
    Ref(Path),
    Nothing,
}

fn operand_ty(o: &Operand) -> &Ty {
    match o {
        Operand::Copy(p, ..) | Operand::Move(p) | Operand::Read(p) => &p.ty,
        Operand::Const(c) => c.ty(),
    }
}

fn int_ty(ty: &Ty) -> Option<IntegerTy> {
    match ty.kind() {
        TyKind::Scalar(ScalarTy::Integer(t)) => Some(*t),
        TyKind::Ref(_, t, _) => int_ty(t),
        _ => None,
    }
}

fn int_value(v: &IntegerValue) -> i128 {
    match v {
        IntegerValue::Unsigned(_, u) => *u as i128,
        IntegerValue::Signed(_, i) => *i,
    }
}

fn constant(c: &ConstantExpr) -> R<Expr> {
    Ok(match c.kind() {
        ConstantExprKind::Bool(b) => Expr::lit(Value::Bool(*b)),
        ConstantExprKind::Integer(v) => Expr::int(int_value(v)),
        ConstantExprKind::Str(s) => Expr::lit(Value::Str(s.clone())),
        ConstantExprKind::Adt(None, fs) if fs.is_empty() => Expr::lit(Value::None),
        _ => return Err("a constant of no IR value".into()),
    })
}

/// An integer operation as `mode` checks it: a failure past the range, or
/// a wrap into it.
fn overflowing(name: &'static str, args: Vec<Expr>, range: (i64, i64), mode: OverflowMode) -> Expr {
    match mode {
        OverflowMode::Wrap => ranged("int.wrap", vec![op(name, args)], range),
        // UB past the range is a failure, as a debug build's check
        OverflowMode::Panic | OverflowMode::UB => ranged(name, args, range),
    }
}

fn binary(b: &BinOp, a: Expr, c: Expr, ty: &Ty) -> R<Expr> {
    let int = int_ty(ty);
    let range = int.map(|t| int_range(&t));
    let is_bool = matches!(ty.kind(), TyKind::Scalar(ScalarTy::Bool));
    let need =
        |r: Option<(i64, i64)>| r.ok_or_else(|| "arithmetic of what is not an integer".to_string());
    Ok(match b {
        BinOp::Eq => op("eq", vec![a, c]),
        BinOp::Ne => op("ne", vec![a, c]),
        BinOp::Lt => op("int.lt", vec![a, c]),
        BinOp::Le => op("int.le", vec![a, c]),
        BinOp::Gt => op("int.gt", vec![a, c]),
        BinOp::Ge => op("int.ge", vec![a, c]),
        BinOp::BitAnd if is_bool => op("and", vec![a, c]),
        BinOp::BitOr if is_bool => op("or", vec![a, c]),
        BinOp::BitXor if is_bool => op("ne", vec![a, c]),
        BinOp::Add(m) => overflowing("int.add", vec![a, c], need(range)?, *m),
        BinOp::Sub(m) => overflowing("int.sub", vec![a, c], need(range)?, *m),
        BinOp::Mul(m) => overflowing("int.mul", vec![a, c], need(range)?, *m),
        BinOp::Div(m) => overflowing("int.div_trunc", vec![a, c], need(range)?, *m),
        BinOp::Rem(m) => overflowing("int.rem_trunc", vec![a, c], need(range)?, *m),
        _ => return Err("a bitwise operation, a shift or a three-way comparison".into()),
    })
}

/// `as` between integers wraps; a bool is 0 or 1.
fn cast(a: Expr, from: &Ty, to: &ScalarTy) -> R<Expr> {
    match (from.kind(), to) {
        (TyKind::Scalar(ScalarTy::Integer(f)), ScalarTy::Integer(t)) => {
            let (fr, tr) = (int_range(f), int_range(t));
            if tr.0 <= fr.0 && fr.1 <= tr.1 {
                Ok(a)
            } else {
                Ok(ranged("int.wrap", vec![a], tr))
            }
        }
        (TyKind::Scalar(ScalarTy::Bool), ScalarTy::Integer(_)) => {
            Ok(Expr::if_(a, Expr::int(1), Expr::int(0)))
        }
        _ => Err("a cast of no integer".into()),
    }
}

/// The value of an IR expression of `Option`'s `Some(v)`, `None`.
fn some(v: Expr) -> Expr {
    Expr::variant("Some", vec![v])
}

fn none() -> Expr {
    Expr::variant("None", vec![])
}

fn is_some(o: Expr) -> Expr {
    op("variant.is", vec![o, Expr::lit(Value::Str("Some".into()))])
}

impl Lowering<'_> {
    fn val(&mut self, a: &Arg) -> Expr {
        match a {
            Arg::Value(v) => v.clone(),
            Arg::Ref(p) => self.read(p),
        }
    }

    fn path_of(a: &Arg, what: &str) -> R<Path> {
        match a {
            Arg::Ref(p) => Ok(p.clone()),
            Arg::Value(_) => Err(format!("{what} of what is not a place")),
        }
    }

    /// `Some`'s field of `o`, or a failure with `message`.
    fn unwrap(&mut self, o: Expr, otherwise: Option<Expr>) -> Expr {
        let x = self.fresh("x");
        Expr::Case {
            of: Box::new(o),
            arms: vec![ir::Arm {
                tag: "Some".into(),
                binds: vec![x.clone()],
                body: Expr::local(&x),
            }],
            otherwise: Some(Box::new(otherwise.unwrap_or(Expr::Fail {
                message: "unwrap of None".into(),
            }))),
        }
    }

    /// A value computed now, before a write that changes what it reads.
    fn now(&mut self, v: Expr, out: &mut Vec<Stmt>) -> Expr {
        let n = self.fresh("r");
        out.push(Stmt::Assign {
            var: None,
            local: Some(n.clone()),
            value: v,
        });
        Expr::local(&n)
    }

    fn mutate(&mut self, p: &Path, f: impl FnOnce(Expr) -> Expr, out: &mut Vec<Stmt>) -> R<()> {
        let old = self.read(p);
        let st = self.write(p, f(old))?;
        out.push(st);
        Ok(())
    }

    /// A call of the standard library, given the meaning Rust's documentation
    /// gives it; `name` is the callee's, without generic arguments.
    fn std_call(
        &mut self,
        name: &str,
        args: Vec<Arg>,
        tys: &[Ty],
        dest: &Ty,
        out: &mut Vec<Stmt>,
    ) -> R<Called> {
        let method = name.rsplit("::").next().unwrap_or(name);
        let owner = name.rsplit_once("::").map(|(o, _)| o).unwrap_or("");
        let at = self.at;
        let n = args.len();
        let v = |this: &mut Self, i: usize| -> Expr { this.val(&args[i]) };
        let range_of = |ty: &Ty| int_ty(ty).map(|t| int_range(&t));
        let subject = subject(owner);
        let is = |kinds: &[&str]| kinds.contains(&subject.as_str());
        let seq = is(&["Vec", "[T]", "VecDeque", "slice"]);
        let set = is(&["BTreeSet", "HashSet"]);
        let map = is(&["BTreeMap", "HashMap"]);
        let option = subject == "Option";
        let iter = owner.contains("Iterator") || owner.contains("iter::");
        let int = owner.starts_with("core::num::{");
        Ok(match (method, n) {
            // values: a clone is the value; a deref is the place
            ("clone", 1)
            | ("to_owned", 1)
            | ("copied", 1)
            | ("cloned", 1)
            | ("as_slice", 1)
            | ("as_ref", 1) => Called::Value(v(self, 0)),
            ("deref" | "deref_mut" | "as_mut_slice" | "borrow" | "borrow_mut", 1) => {
                Called::Ref(Self::path_of(&args[0], method)?)
            }
            ("eq", 2) => Called::Value(op("eq", vec![v(self, 0), v(self, 1)])),
            ("ne", 2) => Called::Value(op("ne", vec![v(self, 0), v(self, 1)])),
            ("lt" | "le" | "gt" | "ge", 2) if range_of(&tys[0]).is_some() => {
                let o = match method {
                    "lt" => "int.lt",
                    "le" => "int.le",
                    "gt" => "int.gt",
                    _ => "int.ge",
                };
                Called::Value(op(o, vec![v(self, 0), v(self, 1)]))
            }
            ("min" | "max", 2) if range_of(&tys[0]).is_some() => {
                let o = if method == "min" {
                    "int.min"
                } else {
                    "int.max"
                };
                Called::Value(op(o, vec![v(self, 0), v(self, 1)]))
            }
            // integers
            (m, 2) if int && m.starts_with("wrapping_") => {
                let r = range_of(dest).ok_or("a wrapping operation of no integer")?;
                let o = arith(&m["wrapping_".len()..])?;
                Called::Value(ranged(
                    "int.wrap",
                    vec![op(o, vec![v(self, 0), v(self, 1)])],
                    r,
                ))
            }
            ("wrapping_neg", 1) if int => {
                let r = range_of(dest).ok_or("a wrapping operation of no integer")?;
                Called::Value(ranged("int.wrap", vec![op("int.neg", vec![v(self, 0)])], r))
            }
            (m, 2) if int && m.starts_with("checked_") => {
                let r = range_of(&tys[0]).ok_or("a checked operation of no integer")?;
                let o = arith(&m["checked_".len()..])?;
                let (a, b) = (v(self, 0), v(self, 1));
                let x = self.fresh("c");
                let fits = op(
                    "and",
                    vec![
                        op("int.le", vec![Expr::int(r.0 as i128), Expr::local(&x)]),
                        op("int.le", vec![Expr::local(&x), Expr::int(r.1 as i128)]),
                    ],
                );
                let value = Expr::let_(
                    &x,
                    op(o, vec![a, b.clone()]),
                    Expr::if_(fits, some(Expr::local(&x)), none()),
                );
                // a checked division or remainder by zero is None
                let value = if matches!(o, "int.div_trunc" | "int.rem_trunc") {
                    Expr::if_(op("eq", vec![b, Expr::int(0)]), none(), value)
                } else {
                    value
                };
                Called::Value(value)
            }
            (m, 2) if int && m.starts_with("saturating_") => {
                let r = range_of(dest).ok_or("a saturating operation of no integer")?;
                let o = arith(&m["saturating_".len()..])?;
                let clamp = op(
                    "int.max",
                    vec![
                        Expr::int(r.0 as i128),
                        op(
                            "int.min",
                            vec![Expr::int(r.1 as i128), op(o, vec![v(self, 0), v(self, 1)])],
                        ),
                    ],
                );
                Called::Value(clamp)
            }
            ("abs", 1) if int => Called::Value(ranged(
                "int.abs",
                vec![v(self, 0)],
                range_of(dest).ok_or("abs")?,
            )),
            ("pow", 2) if int => Called::Value(ranged(
                "int.pow",
                vec![v(self, 0), v(self, 1)],
                range_of(dest).ok_or("pow")?,
            )),
            ("rem_euclid", 2) if int => {
                let r = range_of(dest).ok_or("rem_euclid")?;
                Called::Value(ranged(
                    "int.mod_floor",
                    vec![v(self, 0), op("int.abs", vec![v(self, 1)])],
                    r,
                ))
            }
            ("min" | "max", 2) if name.starts_with("core::cmp::") => {
                let o = if method == "min" {
                    "int.min"
                } else {
                    "int.max"
                };
                Called::Value(op(o, vec![v(self, 0), v(self, 1)]))
            }
            // sequences
            ("new" | "with_capacity", _) if seq => Called::Value(Expr::Seq { items: vec![] }),
            ("len", 1) if seq => Called::Value(op("seq.len", vec![v(self, 0)])),
            ("is_empty", 1) if seq => Called::Value(op(
                "eq",
                vec![op("seq.len", vec![v(self, 0)]), Expr::int(0)],
            )),
            ("push" | "push_back", 2) if seq => {
                let (p, x) = (Self::path_of(&args[0], method)?, v(self, 1));
                self.mutate(&p, |s| op("seq.append", vec![s, x]), out)?;
                Called::Nothing
            }
            ("pop" | "pop_back", 1) if seq => {
                let p = Self::path_of(&args[0], method)?;
                let s = self.read(&p);
                let empty = op("eq", vec![op("seq.len", vec![s.clone()]), Expr::int(0)]);
                let r = self.now(
                    Expr::if_(empty.clone(), none(), some(op("seq.last", vec![s.clone()]))),
                    out,
                );
                self.mutate(
                    &p,
                    |s| Expr::if_(empty, s.clone(), op("seq.drop_last", vec![s])),
                    out,
                )?;
                Called::Value(r)
            }
            ("clear", 1) if seq || set || map => {
                let p = Self::path_of(&args[0], method)?;
                let empty = if seq {
                    Expr::Seq { items: vec![] }
                } else if set {
                    Expr::Set { items: vec![] }
                } else {
                    Expr::Map { entries: vec![] }
                };
                self.mutate(&p, |_| empty, out)?;
                Called::Nothing
            }
            ("first" | "last", 1) if seq => {
                let s = v(self, 0);
                let o = if method == "first" {
                    "seq.first"
                } else {
                    "seq.last"
                };
                let empty = op("eq", vec![op("seq.len", vec![s.clone()]), Expr::int(0)]);
                Called::Value(Expr::if_(empty, none(), some(op(o, vec![s]))))
            }
            ("get", 2) if seq => {
                let (s, i) = (v(self, 0), v(self, 1));
                let inside = op("int.lt", vec![i.clone(), op("seq.len", vec![s.clone()])]);
                Called::Value(Expr::if_(inside, some(op("seq.at", vec![s, i])), none()))
            }
            ("contains", 2) if seq => {
                Called::Value(op("seq.contains", vec![v(self, 0), v(self, 1)]))
            }
            ("reverse" | "sort" | "sort_unstable", 1) if seq => {
                let p = Self::path_of(&args[0], method)?;
                let o = if method == "reverse" {
                    "seq.reverse"
                } else {
                    "seq.sort"
                };
                self.mutate(&p, |s| op(o, vec![s]), out)?;
                Called::Nothing
            }
            ("swap", 3) if seq => {
                let (p, i, j) = (Self::path_of(&args[0], method)?, v(self, 1), v(self, 2));
                let cur = self.read(&p);
                let s = self.now(cur, out);
                let swapped = op(
                    "seq.set",
                    vec![
                        op(
                            "seq.set",
                            vec![
                                s.clone(),
                                i.clone(),
                                op("seq.at", vec![s.clone(), j.clone()]),
                            ],
                        ),
                        j,
                        op("seq.at", vec![s, i]),
                    ],
                );
                let st = self.write(&p, swapped)?;
                out.push(st);
                Called::Nothing
            }
            ("insert", 3) if seq => {
                let (p, i, x) = (Self::path_of(&args[0], method)?, v(self, 1), v(self, 2));
                let cur = self.read(&p);
                let s = self.now(cur, out);
                let len = op("seq.len", vec![s.clone()]);
                out.push(Stmt::If {
                    cond: op("int.gt", vec![i.clone(), len.clone()]),
                    then: vec![fail("insertion index past the length", at)],
                    otherwise: vec![],
                });
                let head = op("seq.slice", vec![s.clone(), Expr::int(0), i.clone()]);
                let tail = op("seq.slice", vec![s, i, len]);
                let st = self.write(
                    &p,
                    op("seq.concat", vec![op("seq.append", vec![head, x]), tail]),
                )?;
                out.push(st);
                Called::Nothing
            }
            ("remove", 2) if seq => {
                let (p, i) = (Self::path_of(&args[0], method)?, v(self, 1));
                let cur = self.read(&p);
                let s = self.now(cur, out);
                let len = op("seq.len", vec![s.clone()]);
                out.push(Stmt::If {
                    cond: op("int.ge", vec![i.clone(), len.clone()]),
                    then: vec![fail("removal index past the length", at)],
                    otherwise: vec![],
                });
                let r = self.now(op("seq.at", vec![s.clone(), i.clone()]), out);
                let head = op("seq.slice", vec![s.clone(), Expr::int(0), i.clone()]);
                let tail = op(
                    "seq.slice",
                    vec![s, op("int.add", vec![i, Expr::int(1)]), len],
                );
                let st = self.write(&p, op("seq.concat", vec![head, tail]))?;
                out.push(st);
                Called::Value(r)
            }
            ("truncate", 2) if seq => {
                let (p, k) = (Self::path_of(&args[0], method)?, v(self, 1));
                self.mutate(
                    &p,
                    |s| {
                        Expr::if_(
                            op("int.lt", vec![k.clone(), op("seq.len", vec![s.clone()])]),
                            op("seq.slice", vec![s.clone(), Expr::int(0), k]),
                            s,
                        )
                    },
                    out,
                )?;
                Called::Nothing
            }
            ("index" | "index_mut", 2) if seq => {
                let (p, i) = (Self::path_of(&args[0], method)?, v(self, 1));
                let len = op("seq.len", vec![self.read(&p)]);
                out.push(Stmt::If {
                    cond: op("int.ge", vec![i.clone(), len]),
                    then: vec![fail("index out of bounds", at)],
                    otherwise: vec![],
                });
                let mut q = p;
                q.steps.push(Step::At(i));
                Called::Ref(q)
            }
            // sets
            ("new", 0) if set => Called::Value(Expr::Set { items: vec![] }),
            ("len", 1) if set => Called::Value(op("set.card", vec![v(self, 0)])),
            ("is_empty", 1) if set => Called::Value(op(
                "eq",
                vec![op("set.card", vec![v(self, 0)]), Expr::int(0)],
            )),
            ("contains", 2) if set => {
                Called::Value(op("set.contains", vec![v(self, 0), v(self, 1)]))
            }
            ("insert" | "remove", 2) if set => {
                let (p, x) = (Self::path_of(&args[0], method)?, v(self, 1));
                let cur = self.read(&p);
                let had = self.now(op("set.contains", vec![cur, x.clone()]), out);
                let (o, r) = if method == "insert" {
                    ("set.insert", Expr::negate(had))
                } else {
                    ("set.discard", had)
                };
                self.mutate(&p, |s| op(o, vec![s, x]), out)?;
                Called::Value(r)
            }
            // maps
            ("new", 0) if map => Called::Value(Expr::Map { entries: vec![] }),
            ("len", 1) if map => Called::Value(op("map.len", vec![v(self, 0)])),
            ("is_empty", 1) if map => Called::Value(op(
                "eq",
                vec![op("map.len", vec![v(self, 0)]), Expr::int(0)],
            )),
            ("contains_key", 2) if map => {
                Called::Value(op("map.has", vec![v(self, 0), v(self, 1)]))
            }
            ("get", 2) if map => {
                let (m, k) = (v(self, 0), v(self, 1));
                Called::Value(Expr::if_(
                    op("map.has", vec![m.clone(), k.clone()]),
                    some(op("map.get", vec![m, k])),
                    none(),
                ))
            }
            ("insert", 3) | ("remove", 2) if map => {
                let (p, k) = (Self::path_of(&args[0], method)?, v(self, 1));
                let m = self.read(&p);
                let old = self.now(
                    Expr::if_(
                        op("map.has", vec![m.clone(), k.clone()]),
                        some(op("map.get", vec![m, k.clone()])),
                        none(),
                    ),
                    out,
                );
                if method == "insert" {
                    let x = v(self, 2);
                    self.mutate(&p, |m| op("map.put", vec![m, k, x]), out)?;
                } else {
                    self.mutate(&p, |m| op("map.remove", vec![m, k]), out)?;
                }
                Called::Value(old)
            }
            // options
            ("is_some", 1) if option => Called::Value(is_some(v(self, 0))),
            ("is_none", 1) if option => Called::Value(Expr::negate(is_some(v(self, 0)))),
            ("unwrap" | "expect", _) if option => {
                let o = v(self, 0);
                Called::Value(self.unwrap(o, None))
            }
            ("unwrap_or", 2) if option => {
                let (o, d) = (v(self, 0), v(self, 1));
                Called::Value(self.unwrap(o, Some(d)))
            }
            // an Option and a closure: the closure applied to Some's field
            ("map" | "and_then" | "is_some_and" | "is_none_or" | "filter", 2) if option => {
                let (o, f) = (v(self, 0), v(self, 1));
                let x = self.fresh("x");
                let fx = called(&f, vec![Expr::local(&x)])?;
                let (some_arm, otherwise) = match method {
                    "map" => (some(fx), none()),
                    "and_then" => (fx, none()),
                    "is_some_and" => (fx, Expr::lit(Value::Bool(false))),
                    "is_none_or" => (fx, Expr::lit(Value::Bool(true))),
                    _ => (Expr::if_(fx, some(Expr::local(&x)), none()), none()),
                };
                Called::Value(Expr::Case {
                    of: Box::new(o),
                    arms: vec![ir::Arm {
                        tag: "Some".into(),
                        binds: vec![x],
                        body: some_arm,
                    }],
                    otherwise: Some(Box::new(otherwise)),
                })
            }
            ("map_or", 3) if option => {
                let (o, d, f) = (v(self, 0), v(self, 1), v(self, 2));
                let x = self.fresh("x");
                let fx = called(&f, vec![Expr::local(&x)])?;
                Called::Value(Expr::Case {
                    of: Box::new(o),
                    arms: vec![ir::Arm {
                        tag: "Some".into(),
                        binds: vec![x],
                        body: fx,
                    }],
                    otherwise: Some(Box::new(d)),
                })
            }
            ("unwrap_or_else", 2) if option => {
                let (o, f) = (v(self, 0), v(self, 1));
                let d = called(&f, vec![])?;
                Called::Value(self.unwrap(o, Some(d)))
            }
            ("take", 1) if option => {
                let p = Self::path_of(&args[0], method)?;
                let cur = self.read(&p);
                let r = self.now(cur, out);
                self.mutate(&p, |_| none(), out)?;
                Called::Value(r)
            }
            // iterators: an iterator is the sequence of what it yields; over
            // a set of other than integers, or a map's values, in no order
            // a checker keeps
            ("iter" | "into_iter", 1) if seq => Called::Value(v(self, 0)),
            ("iter" | "into_iter", 1) if set => {
                let elem_int = generic(&tys[0], 0).and_then(int_ty).is_some();
                let s = v(self, 0);
                Called::Value(self.over_set(s, subject == "BTreeSet" && elem_int))
            }
            ("keys", 1) if map => {
                let key_int = generic(&tys[0], 0).and_then(int_ty).is_some();
                let k = op("map.keys", vec![v(self, 0)]);
                Called::Value(self.over_set(k, subject == "BTreeMap" && key_int))
            }
            ("values", 1) if map => {
                self.no_order = true;
                Called::Value(op("map.values", vec![v(self, 0)]))
            }
            ("map", 2) if iter => Called::Value(op("seq.map", vec![v(self, 0), v(self, 1)])),
            ("filter", 2) if iter => Called::Value(op("seq.filter", vec![v(self, 0), v(self, 1)])),
            ("count", 1) if iter => {
                self.no_order = false;
                Called::Value(op("seq.len", vec![v(self, 0)]))
            }
            ("sum", 1) if iter => {
                self.no_order = false;
                let r = range_of(dest).ok_or("a sum of no integers")?;
                Called::Value(ranged("seq.sum", vec![v(self, 0)], r))
            }
            ("max" | "min", 1) if iter => {
                self.no_order = false;
                if generic(dest, 0).and_then(int_ty).is_none() {
                    return Err(format!("{method} of what are not integers"));
                }
                let s = self.fresh("s");
                let sl = Expr::local(&s);
                let o = if method == "max" {
                    "seq.max"
                } else {
                    "seq.min"
                };
                let body = Expr::if_(
                    op("eq", vec![op("seq.len", vec![sl.clone()]), Expr::int(0)]),
                    none(),
                    some(op(o, vec![sl])),
                );
                Called::Value(Expr::let_(&s, v(self, 0), body))
            }
            ("all" | "any", 2) if iter => {
                self.no_order = false;
                let o = if method == "all" {
                    "seq.all"
                } else {
                    "seq.any"
                };
                Called::Value(op(o, vec![v(self, 0), v(self, 1)]))
            }
            ("fold", 3) if iter => {
                if self.no_order {
                    return Err(UNORDERED.replace("{}", "fold"));
                }
                Called::Value(op("seq.fold", vec![v(self, 0), v(self, 1), v(self, 2)]))
            }
            ("collect", 1) if iter => {
                let to = subject_of_ty(self, dest);
                let it = v(self, 0);
                let no_order = std::mem::take(&mut self.no_order);
                match to.as_str() {
                    "Vec" | "VecDeque" if !no_order => Called::Value(it),
                    "Vec" | "VecDeque" => return Err(UNORDERED.replace("{}", "collect into a Vec")),
                    "BTreeSet" | "HashSet" => Called::Value(op("seq.elems", vec![it])),
                    _ => return Err(format!("a collect into {to}")),
                }
            }
            ("next", 1) if iter => {
                if self.no_order {
                    return Err(UNORDERED.replace("{}", "a for loop"));
                }
                let p = Self::path_of(&args[0], method)?;
                let s = self.read(&p);
                let empty = op("eq", vec![op("seq.len", vec![s.clone()]), Expr::int(0)]);
                let r = self.now(
                    Expr::if_(
                        empty.clone(),
                        none(),
                        some(op("seq.at", vec![s.clone(), Expr::int(0)])),
                    ),
                    out,
                );
                self.mutate(
                    &p,
                    |s| {
                        let len = op("seq.len", vec![s.clone()]);
                        Expr::if_(
                            empty,
                            s.clone(),
                            op("seq.slice", vec![s, Expr::int(1), len]),
                        )
                    },
                    out,
                )?;
                Called::Value(r)
            }
            ("retain", 2) if seq => {
                let (p, f) = (Self::path_of(&args[0], method)?, v(self, 1));
                self.mutate(&p, |s| op("seq.filter", vec![s, f]), out)?;
                Called::Nothing
            }
            _ => return Err(format!("a call of {name}, which has no meaning here")),
        })
    }
}

fn arith(m: &str) -> R<&'static str> {
    Ok(match m {
        "add" => "int.add",
        "sub" => "int.sub",
        "mul" => "int.mul",
        "div" => "int.div_trunc",
        "rem" => "int.rem_trunc",
        "pow" => "int.pow",
        _ => return Err(format!("the operation {m}")),
    })
}

/// The type a method is of, from its owner's name: `alloc::vec::{Vec}` and
/// `alloc::vec::{impl Index for Vec}` are of `Vec`, as is Charon's short
/// `alloc::vec::impl_Index_for_Vec`.
fn subject(owner: &str) -> String {
    let last = owner.rsplit("::").next().unwrap_or(owner);
    let inner = last
        .strip_prefix('{')
        .and_then(|l| l.strip_suffix('}'))
        .unwrap_or(last);
    let ty = inner.rsplit(" for ").next().unwrap_or(inner);
    let ty = if ty.starts_with("impl_") {
        ty.rsplit("_for_").next().unwrap_or(ty)
    } else {
        ty
    };
    ty.trim_start_matches('&').trim().to_string()
}

impl Lowering<'_> {
    /// Whether a place holds an iterator in no kept order.
    fn unordered_place(&mut self, p: &Place) -> bool {
        match self.place(p) {
            Ok(Path {
                root: Root::Local(n),
                ..
            }) => self.unordered.contains(&n),
            _ => false,
        }
    }
}

/// A closure's statements as the expression of what they return: each
/// assignment a `let`, each branch the rest of the body after it.
fn expression(body: &[Stmt]) -> R<Expr> {
    let Some((first, rest)) = body.split_first() else {
        return Err("a closure that returns no value".into());
    };
    let then = |b: &[Stmt]| -> R<Expr> {
        let mut all = b.to_vec();
        all.extend_from_slice(rest);
        expression(&all)
    };
    Ok(match first {
        Stmt::Assign {
            var: None,
            local: Some(l),
            value,
        } => Expr::let_(l, value.clone(), expression(rest)?),
        Stmt::If {
            cond,
            then: t,
            otherwise,
        } => Expr::if_(cond.clone(), then(t)?, then(otherwise)?),
        Stmt::Case {
            of,
            arms,
            otherwise,
        } => Expr::Case {
            of: Box::new(of.clone()),
            arms: arms
                .iter()
                .map(|a| {
                    Ok(ir::Arm {
                        tag: a.tag.clone(),
                        binds: a.binds.clone(),
                        body: then(&a.body)?,
                    })
                })
                .collect::<R<_>>()?,
            otherwise: match otherwise {
                Some(o) => Some(Box::new(then(o)?)),
                None => None,
            },
        },
        Stmt::Return { value: Some(v) } => v.clone(),
        Stmt::Return { value: None } => Expr::lit(Value::None),
        Stmt::Fail { message, .. } => Expr::Fail {
            message: message.clone(),
        },
        Stmt::Assert { cond, .. } => Expr::if_(
            cond.clone(),
            expression(rest)?,
            Expr::Fail {
                message: "assertion failed".into(),
            },
        ),
        Stmt::Assign { .. } => return Err("a closure that changes a variable".into()),
        Stmt::While { .. } | Stmt::For { .. } | Stmt::Break | Stmt::Continue => {
            return Err("a loop in a closure".into());
        }
        Stmt::Refuse { .. } => return Err("a closure that refuses".into()),
    })
}

const UNORDERED: &str = "{} of a set's or map's elements, whose order a checker does not keep";

/// The `i`th type argument of an ADT, through references.
fn generic(ty: &Ty, i: usize) -> Option<&Ty> {
    match ty.kind() {
        TyKind::Ref(_, t, _) => generic(t, i),
        TyKind::Adt(r) => r.generics.types.iter().nth(i),
        _ => None,
    }
}

/// The last segment of an ADT's name: `Vec` of `alloc::vec::Vec<u8>`.
fn subject_of_ty(l: &Lowering<'_>, ty: &Ty) -> String {
    l.adt_name(ty)
        .map(|n| n.rsplit("::").next().unwrap_or(&n).to_string())
        .unwrap_or_default()
}

impl Lowering<'_> {
    /// A set's elements as a sequence: in order, of a `BTreeSet` of
    /// integers; else in no order a checker keeps.
    fn over_set(&mut self, set: Expr, ordered: bool) -> Expr {
        if ordered {
            return op("set.sorted", vec![set]);
        }
        self.no_order = true;
        let x = self.fresh("x");
        op(
            "map.values",
            vec![op(
                "map.from_set",
                vec![set, Expr::func(vec![x.clone()], Expr::local(&x))],
            )],
        )
    }
}

/// A closure's function applied to `args`: its body, each parameter bound.
fn called(f: &Expr, args: Vec<Expr>) -> R<Expr> {
    let Expr::Fn { params, body } = f else {
        return Err("a call of what is not a closure".into());
    };
    if params.len() != args.len() {
        return Err("a closure given another number of arguments".into());
    }
    let mut e = (**body).clone();
    for (p, a) in params.iter().zip(args).rev() {
        e = Expr::let_(p, a, e);
    }
    Ok(e)
}

impl Lowering<'_> {
    /// A constant's or a static's value: an integer type's `MAX` and
    /// `MIN`, a crate's own of the MIR of its initializer, a string's
    /// opaque.
    fn global(&mut self, id: GlobalDeclId) -> R<Expr> {
        let decl = self
            .k
            .global_decls
            .get(id)
            .ok_or("a static of no declaration")?;
        let name = plain(&decl.item_meta.name.with_ctx(self.fmt).to_string());
        match decl.value.kind() {
            ConstantExprKind::Integer(_) | ConstantExprKind::Bool(_) | ConstantExprKind::Str(_) => {
                return constant(&decl.value);
            }
            ConstantExprKind::Call(f, args) if args.is_empty() => {
                if let FnPtrKind::Fun(fid) = &*f.kind
                    && let Some(init) = self.k.fun_decls.get(*fid)
                    && matches!(init.body, Body::Structured(_))
                {
                    let mut inner = Lowering::new(self.k, self.fmt, init, None, &[], self.at);
                    inner.fresh = self.fresh;
                    inner.callees = self.callees;
                    inner.captured = Some(String::new());
                    let stmts = inner.body()?;
                    return expression(&stmts);
                }
            }
            _ => {}
        }
        let last = name.rsplit("::").next().unwrap_or("");
        if let (Some(t), "MAX" | "MIN") = (int_ty(&decl.ty), last) {
            let (lo, hi) = int_range(&t);
            return Ok(Expr::int(if last == "MAX" { hi } else { lo } as i128));
        }
        if let TyKind::Ref(_, t, _) = decl.ty.kind()
            && matches!(t.kind(), TyKind::Adt(r) if r.builtin == Some(BuiltinAdt::Str))
        {
            return Ok(Expr::lit(Value::Str(format!("<{name}>"))));
        }
        Err(format!("the constant {name}"))
    }
}

impl Lowering<'_> {
    /// A call of the crate's own routine: an operator is of the state its
    /// `&self` borrows, which must be the specification.
    fn apply_callee(&mut self, c: &Callee, args: &[Arg]) -> R<Expr> {
        Ok(match c {
            Callee::Operator(name) => {
                let Some((
                    Arg::Ref(Path {
                        root: Root::Spec,
                        steps,
                    }),
                    rest,
                )) = args.split_first()
                else {
                    return Err(format!("a call of {name} of what is not the specification"));
                };
                if !steps.is_empty() {
                    return Err(format!("a call of {name} of what is not the specification"));
                }
                Expr::Apply {
                    operator: Some(name.clone()),
                    function: None,
                    args: rest.iter().map(|a| self.val(a)).collect(),
                }
            }
            Callee::Function(q) => Expr::Apply {
                operator: None,
                function: Some(q.clone()),
                args: args.iter().map(|a| self.val(a)).collect(),
            },
        })
    }
}
