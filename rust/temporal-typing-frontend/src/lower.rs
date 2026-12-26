//! Rust expressions and statements as the IR's, with Rust's meaning: an
//! integer that overflows is a failure, as a debug build panics; what the
//! IR has no operator for is refused as `unsupported`.

use std::collections::BTreeMap;

use syn::punctuated::Punctuated;
use syn::spanned::Spanned;
use syn::{BinOp, Expr as E, Pat, Token, UnOp};

use crate::ir::{Arm, Expr, Value};
use crate::program::{Program, R, Ty, at, int_bounds, refuse, text};

/// What a specification declares, as predicates and bodies read it.
#[derive(Clone, Default)]
pub struct Shape {
    pub name: String,
    pub variables: BTreeMap<String, (Ty, bool)>,
    pub constants: BTreeMap<String, Ty>,
    /// `#[pure]` methods: their parameters and what they return.
    pub operators: BTreeMap<String, (Vec<(String, Ty)>, Ty)>,
    pub actions: BTreeMap<String, Vec<(String, Ty)>>,
    pub generics: Vec<String>,
}

/// A name in scope: the IR's name for it, and its type.
#[derive(Clone)]
enum Bound {
    Param(String, Ty),
    Local(String, Ty),
    Result(Ty),
}

#[derive(Clone, Default)]
pub struct Scope<'a> {
    pub spec: Option<&'a Shape>,
    /// A predicate's state parameter.
    pub state: Option<String>,
    /// A body's: `self` is the state.
    pub self_: bool,
    names: Vec<(String, Bound)>,
    pub generics: Vec<String>,
}

impl<'a> Scope<'a> {
    pub fn new(spec: Option<&'a Shape>) -> Self {
        Scope {
            generics: spec.map(|s| s.generics.clone()).unwrap_or_default(),
            spec,
            ..Default::default()
        }
    }

    pub fn param(&mut self, name: &str, ir: &str, ty: Ty) {
        self.names
            .push((name.to_string(), Bound::Param(ir.to_string(), ty)));
    }

    pub fn local(&mut self, name: &str, ir: &str, ty: Ty) {
        self.names
            .push((name.to_string(), Bound::Local(ir.to_string(), ty)));
    }

    pub fn result(&mut self, name: &str, ty: Ty) {
        self.names.push((name.to_string(), Bound::Result(ty)));
    }

    fn lookup(&self, name: &str) -> Option<&Bound> {
        self.names
            .iter()
            .rev()
            .find(|(n, _)| n == name)
            .map(|(_, b)| b)
    }

    /// A local's IR name and type.
    pub fn lookup_local(&self, name: &str) -> Option<(String, Ty)> {
        match self.lookup(name)? {
            Bound::Local(ir, t) => Some((ir.clone(), t.clone())),
            _ => None,
        }
    }

    /// The IR names of the locals in scope.
    pub fn taken(&self) -> Vec<String> {
        self.names
            .iter()
            .filter_map(|(_, b)| match b {
                Bound::Local(n, _) | Bound::Param(n, _) => Some(n.clone()),
                Bound::Result(_) => None,
            })
            .collect()
    }
}

/// The elements an iterator gives, as a sequence.
struct Iter {
    seq: Expr,
    elem: Ty,
    /// Whether the order of `seq` is the order Rust gives; else it has none.
    ordered: bool,
    /// The set itself, while nothing has changed its elements.
    set: Option<Expr>,
    /// `set.iter().map(|k| (k, v))`: the set and the function of each key to its value.
    pairs: Option<(Expr, Expr)>,
}

/// Calls of the program's functions: their qualified names, read once.
pub trait Functions {
    fn function(&mut self, name: &str, node: &dyn Spanned) -> R<Option<(String, Vec<Ty>, Ty)>>;
}

const LIBRARY: &[&str] = &[
    "prime",
    "unchanged",
    "enabled",
    "weak_fairness",
    "strong_fairness",
    "always",
    "eventually",
    "leads_to",
    "implies",
    "choose",
    "symmetry",
];

pub struct Lower<'p> {
    pub p: &'p Program,
    pub functions: &'p mut dyn Functions,
    counter: usize,
}

fn op(name: &'static str, args: Vec<Expr>) -> Expr {
    Expr::op(name, args)
}

fn lit_bool(b: bool) -> Expr {
    Expr::lit(Value::Bool(b))
}

fn ranged(name: &'static str, args: Vec<Expr>, ty: &Ty) -> Expr {
    Expr::Op {
        op: name,
        args,
        range: ty.range(),
    }
}

/// The name a pattern binds, through `&x`, `mut x` and `x: T`.
fn pat_name(p: &Pat) -> Option<String> {
    match p {
        Pat::Ident(i) if i.subpat.is_none() => Some(i.ident.to_string()),
        Pat::Reference(r) => pat_name(&r.pat),
        Pat::Type(t) => pat_name(&t.pat),
        Pat::Paren(p) => pat_name(&p.pat),
        Pat::Wild(_) => Some("_".into()),
        _ => None,
    }
}

/// An arm's pattern and its guard: syn 3 keeps `p if g` as one `Pat::Guard`.
pub(crate) fn split_guard(p: &Pat) -> (&Pat, Option<&E>) {
    match p {
        Pat::Guard(g) => (&g.pat, Some(&g.guard)),
        _ => (p, None),
    }
}

fn strip(p: &Pat) -> &Pat {
    match p {
        Pat::Reference(r) => strip(&r.pat),
        Pat::Paren(p) => strip(&p.pat),
        Pat::Type(t) => strip(&t.pat),
        _ => p,
    }
}

/// The last segment of a path expression, and the one before it.
fn path_parts(e: &syn::ExprPath) -> (Option<String>, String) {
    let n = e.path.segments.len();
    let last = e.path.segments[n - 1].ident.to_string();
    let before = (n >= 2).then(|| e.path.segments[n - 2].ident.to_string());
    (before, last)
}

fn turbofish_type(t: &Option<syn::AngleBracketedGenericArguments>) -> Option<&syn::Type> {
    t.as_ref()?.args.iter().find_map(|a| match a {
        syn::GenericArgument::Type(t) => Some(t),
        _ => None,
    })
}

impl<'p> Lower<'p> {
    pub fn new(p: &'p Program, functions: &'p mut dyn Functions) -> Self {
        Lower {
            p,
            functions,
            counter: 0,
        }
    }

    /// A name no source name is: for a temporary.
    pub fn fresh(&mut self, base: &str) -> String {
        self.counter += 1;
        format!("{base}#{}", self.counter)
    }

    fn ty(&self, t: &syn::Type, sc: &Scope) -> R<Ty> {
        self.p.ty(t, &sc.generics)
    }

    fn is_state(&self, e: &E, sc: &Scope) -> bool {
        match e {
            E::Paren(p) => self.is_state(&p.expr, sc),
            E::Reference(r) => self.is_state(&r.expr, sc),
            E::Unary(u) if matches!(u.op, UnOp::Deref(_)) => self.is_state(&u.expr, sc),
            E::Path(p) => {
                let Some(id) = p.path.get_ident() else {
                    return false;
                };
                (sc.self_ && id == "self")
                    || sc
                        .state
                        .as_deref()
                        .is_some_and(|s| id == s && sc.lookup(s).is_none())
            }
            _ => false,
        }
    }

    // -----------------------------------------------------------------------
    // Expressions
    // -----------------------------------------------------------------------

    pub fn expr(&mut self, e: &E, sc: &Scope) -> R<(Expr, Ty)> {
        self.typed(e, sc, None)
    }

    /// An expression, where a value of `want` is wanted: it types an integer literal.
    pub fn typed(&mut self, e: &E, sc: &Scope, want: Option<&Ty>) -> R<(Expr, Ty)> {
        match e {
            E::Paren(p) => self.typed(&p.expr, sc, want),
            E::Group(g) => self.typed(&g.expr, sc, want),
            E::Reference(r) => {
                if r.mutability.is_some() {
                    return refuse(
                        "unsupported",
                        e,
                        "&mut is not supported: a checker gives every name a value of its own",
                    );
                }
                self.typed(&r.expr, sc, want)
            }
            E::Unary(u) => match u.op {
                UnOp::Deref(_) => self.typed(&u.expr, sc, want),
                UnOp::Not(_) => {
                    let (x, t) = self.typed(&u.expr, sc, Some(&Ty::Bool))?;
                    if t != Ty::Bool {
                        return refuse(
                            "unsupported",
                            e,
                            "! of an integer is bitwise, which is not supported",
                        );
                    }
                    Ok((Expr::negate(x), Ty::Bool))
                }
                UnOp::Neg(_) => {
                    if let E::Lit(l) = &*u.expr
                        && let syn::Lit::Int(i) = &l.lit
                    {
                        let t = self.int_type(i, want);
                        let v: i128 = i.base10_parse().map_err(|_| refused_int(e))?;
                        if let Ty::Int { lo, hi, name } = &t
                            && (-v < *lo || -v > *hi)
                        {
                            return refuse(
                                "unsupported",
                                e,
                                format!("-{v} is not a value of {name}"),
                            );
                        }
                        return Ok((Expr::int(-v), t));
                    }
                    let (x, t) = self.typed(&u.expr, sc, want)?;
                    if !t.is_int() {
                        return refuse("unsupported", e, "- is supported of integers only");
                    }
                    // as rustc: an unsigned integer has no negation
                    if let Ty::Int { lo: 0, name, .. } = &t {
                        return refuse(
                            "unsupported",
                            e,
                            format!("- of {name}: an unsigned integer cannot be negated"),
                        );
                    }
                    Ok((ranged("int.neg", vec![x], &t), t))
                }
                _ => refuse("unsupported", e, "this operator is not supported"),
            },
            E::Lit(l) => self.literal(&l.lit, want, e),
            E::Path(p) => self.path(p, sc),
            E::Field(f) => self.field(f, sc),
            E::Index(i) => self.index(i, sc),
            E::Binary(b) => self.binary(b, sc, want),
            E::MethodCall(m) => self.method(m, sc, want),
            E::Call(c) => self.call(c, sc, want),
            E::Macro(m) => self.macro_expr(&m.mac, sc, want),
            E::Tuple(t) if t.elems.is_empty() => Ok((Expr::lit(Value::None), Ty::Unit)),
            E::Tuple(t) => {
                let wants: Vec<Option<Ty>> = match want {
                    Some(Ty::Tuple(ts)) if ts.len() == t.elems.len() => {
                        ts.iter().cloned().map(Some).collect()
                    }
                    _ => vec![None; t.elems.len()],
                };
                let mut items = Vec::new();
                let mut tys = Vec::new();
                for (x, w) in t.elems.iter().zip(&wants) {
                    let (x, ty) = self.typed(x, sc, w.as_ref())?;
                    items.push(x);
                    tys.push(ty);
                }
                Ok((Expr::Tuple { items }, Ty::Tuple(tys)))
            }
            E::Array(a) => {
                let elem = want.and_then(|w| match w {
                    Ty::Seq(of, _) => Some((**of).clone()),
                    _ => None,
                });
                let (items, elem) = self.items(a.elems.iter(), sc, elem, e)?;
                Ok((Expr::Seq { items }, Ty::Seq(Box::new(elem), "array")))
            }
            E::Repeat(r) => {
                let elem = want.and_then(|w| match w {
                    Ty::Seq(of, _) => Some((**of).clone()),
                    _ => None,
                });
                let (x, t) = self.typed(&r.expr, sc, elem.as_ref())?;
                let (n, _) = self.typed(&r.len, sc, Some(&Ty::usize()))?;
                Ok((
                    op("seq.repeat", vec![Expr::Seq { items: vec![x] }, n]),
                    Ty::Seq(Box::new(t), "array"),
                ))
            }
            E::If(i) => self.if_expr(i, sc, want),
            E::Match(m) => self.match_expr(m, sc, want),
            E::Block(b) if b.label.is_none() => self.pure_block(&b.block, sc, want),
            E::Cast(c) => {
                let target = self.ty(&c.ty, sc)?;
                let (x, t) = self.typed(&c.expr, sc, None)?;
                match (&t, &target) {
                    (
                        Ty::Int { lo, hi, .. },
                        Ty::Int {
                            lo: tlo, hi: thi, ..
                        },
                    ) => {
                        if tlo <= lo && hi <= thi {
                            Ok((x, target))
                        } else {
                            Ok((ranged("int.wrap", vec![x], &target), target))
                        }
                    }
                    _ => refuse(
                        "unsupported",
                        e,
                        "as is supported between integer types only",
                    ),
                }
            }
            E::Range(_) => refuse(
                "unsupported",
                e,
                "a range is supported as what a loop or an iterator goes over",
            ),
            E::Closure(_) => refuse(
                "unsupported",
                e,
                "a closure is supported only as the argument of an iterator's or Option's method",
            ),
            E::Try(_) => refuse(
                "unsupported",
                e,
                "? is not supported: return Err(...) where the action is refused",
            ),
            E::Struct(_) => refuse(
                "unsupported",
                e,
                "a struct has no values a checker gives it, except in a refinement",
            ),
            _ => refuse(
                "unsupported",
                e,
                format!("{} is not supported here", text(e)),
            ),
        }
    }

    fn int_type(&self, i: &syn::LitInt, want: Option<&Ty>) -> Ty {
        let suffix = i.suffix();
        if !suffix.is_empty() && int_bounds(suffix).is_some() {
            return Ty::int(suffix);
        }
        match want {
            Some(t @ Ty::Int { .. }) => t.clone(),
            _ => Ty::int("i32"),
        }
    }

    fn literal(&mut self, l: &syn::Lit, want: Option<&Ty>, node: &E) -> R<(Expr, Ty)> {
        match l {
            syn::Lit::Int(i) => {
                let t = self.int_type(i, want);
                let v: i128 = i.base10_parse().map_err(|_| refused_int(node))?;
                if let Ty::Int { lo, hi, name } = &t
                    && (v < *lo || v > *hi)
                {
                    return refuse("unsupported", node, format!("{v} is not a value of {name}"));
                }
                Ok((Expr::int(v), t))
            }
            syn::Lit::Bool(b) => Ok((lit_bool(b.value), Ty::Bool)),
            syn::Lit::Str(s) => Ok((Expr::lit(Value::Str(s.value())), Ty::Str)),
            _ => refuse(
                "unsupported",
                node,
                format!("{} is not a value a checker holds", text(l)),
            ),
        }
    }

    fn items<'x>(
        &mut self,
        xs: impl Iterator<Item = &'x E>,
        sc: &Scope,
        mut elem: Option<Ty>,
        node: &E,
    ) -> R<(Vec<Expr>, Ty)> {
        let xs: Vec<&E> = xs.collect();
        // an untyped literal takes the type of a typed element
        if elem.is_none() {
            for x in &xs {
                if !matches!(x, E::Lit(_)) && !matches!(x, E::Unary(_)) {
                    elem = Some(self.typed(x, sc, None)?.1);
                    break;
                }
            }
        }
        let mut items = Vec::new();
        for x in xs {
            let (v, t) = self.typed(x, sc, elem.as_ref())?;
            elem.get_or_insert(t);
            items.push(v);
        }
        match elem {
            Some(t) => Ok((items, t)),
            None => refuse(
                "missing-type",
                node,
                "an empty collection says nothing of what it holds: give its type",
            ),
        }
    }

    fn path(&mut self, p: &syn::ExprPath, sc: &Scope) -> R<(Expr, Ty)> {
        if let Some(id) = p.path.get_ident() {
            let name = id.to_string();
            match sc.lookup(&name) {
                Some(Bound::Local(n, t)) => return Ok((Expr::local(n), t.clone())),
                Some(Bound::Param(n, t)) => {
                    return Ok((Expr::Param { name: n.clone() }, t.clone()));
                }
                Some(Bound::Result(t)) => return Ok((Expr::Result, t.clone())),
                None => {}
            }
            if self.is_state(&E::Path(p.clone()), sc) {
                return refuse("unsupported", p, "the state is read by its fields, as s.x");
            }
            if name == "None" {
                return Ok((
                    Expr::variant("None", vec![]),
                    Ty::Option(Box::new(Ty::Var("_".into()))),
                ));
            }
            if let Some(c) = self.p.consts.get(&name) {
                let ty = self.ty(&c.item.ty, sc)?;
                let expr = (*c.item.expr).clone();
                return crate::program::in_file(c.file, || {
                    self.typed(&expr, &Scope::new(None), Some(&ty))
                });
            }
            return refuse(
                "unknown-name",
                p,
                format!("{name} is not a name a checker can read here"),
            );
        }
        let (before, last) = path_parts(p);
        if let Some(ty) = before {
            if let Some((lo, hi)) = int_bounds(&ty) {
                match last.as_str() {
                    "MAX" => return Ok((Expr::int(hi), Ty::int(&ty))),
                    "MIN" => return Ok((Expr::int(lo), Ty::int(&ty))),
                    _ => {}
                }
            }
            if self.p.enums.contains_key(&ty) {
                return Ok((Expr::variant(&last, vec![]), Ty::Enum(ty)));
            }
            if ty == "Option" && last == "None" {
                return Ok((
                    Expr::variant("None", vec![]),
                    Ty::Option(Box::new(Ty::Var("_".into()))),
                ));
            }
        }
        refuse(
            "unknown-name",
            p,
            format!("{} is not a name a checker can read here", text(p)),
        )
    }

    fn field(&mut self, f: &syn::ExprField, sc: &Scope) -> R<(Expr, Ty)> {
        match &f.member {
            syn::Member::Named(name) => {
                let name = name.to_string();
                if !self.is_state(&f.base, sc) {
                    return refuse("unsupported", f, "a field is read of the state only");
                }
                let Some(spec) = sc.spec else {
                    return refuse("unknown-name", f, "no state here");
                };
                if let Some((t, _)) = spec.variables.get(&name) {
                    return Ok((Expr::var(&name), t.clone()));
                }
                if let Some(t) = spec.constants.get(&name) {
                    return Ok((Expr::Const { name }, t.clone()));
                }
                refuse(
                    "unknown-name",
                    f,
                    format!("{} declares no {name}", spec.name),
                )
            }
            syn::Member::Unnamed(i) => {
                let (base, t) = self.expr(&f.base, sc)?;
                let Ty::Tuple(ts) = &t else {
                    return refuse("unsupported", f, "a field by number is of a tuple");
                };
                let Some(ft) = ts.get(i.index as usize) else {
                    return refuse("unsupported", f, "the tuple has no such field");
                };
                Ok((
                    op("tuple.get", vec![base, Expr::int(i.index as i128)]),
                    ft.clone(),
                ))
            }
        }
    }

    fn index(&mut self, i: &syn::ExprIndex, sc: &Scope) -> R<(Expr, Ty)> {
        let (base, t) = self.expr(&i.expr, sc)?;
        match &t {
            Ty::Seq(of, name) => {
                if let E::Range(r) = &*i.index {
                    let lo = match &r.start {
                        Some(x) => self.typed(x, sc, Some(&Ty::usize()))?.0,
                        None => Expr::int(0),
                    };
                    let hi = match &r.end {
                        Some(x) => {
                            let (h, _) = self.typed(x, sc, Some(&Ty::usize()))?;
                            if matches!(r.limits, syn::RangeLimits::Closed(_)) {
                                op("int.add", vec![h, Expr::int(1)])
                            } else {
                                h
                            }
                        }
                        None => op("seq.len", vec![base.clone()]),
                    };
                    return Ok((
                        op("seq.slice", vec![base, lo, hi]),
                        Ty::Seq(of.clone(), name),
                    ));
                }
                let (ix, _) = self.typed(&i.index, sc, Some(&Ty::usize()))?;
                Ok((op("seq.at", vec![base, ix]), (**of).clone()))
            }
            Ty::Map(k, v, _) => {
                let (key, _) = self.typed(&i.index, sc, Some(k))?;
                Ok((op("map.get", vec![base, key]), (**v).clone()))
            }
            _ => refuse(
                "unsupported",
                i,
                "only a Vec, a slice and a map are indexed",
            ),
        }
    }

    /// Two operands of one type: an untyped literal takes the other's.
    fn pair(&mut self, a: &E, b: &E, sc: &Scope, want: Option<&Ty>) -> R<(Expr, Expr, Ty)> {
        let literal = |e: &E| {
            matches!(e, E::Lit(_)) || matches!(e, E::Unary(u) if matches!(&*u.expr, E::Lit(_)))
        };
        if literal(a) && !literal(b) {
            let (y, t) = self.typed(b, sc, want)?;
            let (x, _) = self.typed(a, sc, Some(&t))?;
            return Ok((x, y, t));
        }
        let (x, t) = self.typed(a, sc, want)?;
        let (y, _) = self.typed(b, sc, Some(&t))?;
        Ok((x, y, t))
    }

    fn binary(&mut self, b: &syn::ExprBinary, sc: &Scope, want: Option<&Ty>) -> R<(Expr, Ty)> {
        let arith = |o: &BinOp| -> Option<&'static str> {
            Some(match o {
                BinOp::Add(_) => "int.add",
                BinOp::Sub(_) => "int.sub",
                BinOp::Mul(_) => "int.mul",
                BinOp::Div(_) => "int.div_trunc",
                BinOp::Rem(_) => "int.rem_trunc",
                _ => return None,
            })
        };
        if let Some(name) = arith(&b.op) {
            let (x, y, t) = self.pair(&b.left, &b.right, sc, want)?;
            if let Ty::Set(..) = t
                && name == "int.sub"
            {
                return Ok((op("set.diff", vec![x, y]), t));
            }
            if !t.is_int() {
                return refuse(
                    "unsupported",
                    b,
                    format!("{} is supported of integers only", text(&b.op)),
                );
            }
            let e = if name == "int.rem_trunc" {
                op(name, vec![x, y])
            } else {
                ranged(name, vec![x, y], &t)
            };
            return Ok((e, t));
        }
        let set_op = match b.op {
            BinOp::BitOr(_) => Some("set.union"),
            BinOp::BitAnd(_) => Some("set.inter"),
            BinOp::BitXor(_) => Some("set.symdiff"),
            _ => None,
        };
        if let Some(name) = set_op {
            let (x, y, t) = self.pair(&b.left, &b.right, sc, want)?;
            if !matches!(t, Ty::Set(..)) {
                return refuse(
                    "unsupported",
                    b,
                    "a bitwise operator is supported of sets only",
                );
            }
            return Ok((op(name, vec![x, y]), t));
        }
        match b.op {
            BinOp::And(_) | BinOp::Or(_) => {
                let (x, _) = self.typed(&b.left, sc, Some(&Ty::Bool))?;
                let (y, _) = self.typed(&b.right, sc, Some(&Ty::Bool))?;
                Ok((
                    op(
                        if matches!(b.op, BinOp::And(_)) {
                            "and"
                        } else {
                            "or"
                        },
                        vec![x, y],
                    ),
                    Ty::Bool,
                ))
            }
            BinOp::Eq(_) | BinOp::Ne(_) => {
                let (x, y, _) = self.pair(&b.left, &b.right, sc, None)?;
                let (x, y) = left_var(x, y);
                Ok((
                    op(
                        if matches!(b.op, BinOp::Eq(_)) {
                            "eq"
                        } else {
                            "ne"
                        },
                        vec![x, y],
                    ),
                    Ty::Bool,
                ))
            }
            BinOp::Lt(_) | BinOp::Le(_) | BinOp::Gt(_) | BinOp::Ge(_) => {
                let (x, y, t) = self.pair(&b.left, &b.right, sc, None)?;
                if !t.is_int() {
                    return refuse(
                        "unsupported",
                        b,
                        "a comparison of order is supported of integers only",
                    );
                }
                let name = match b.op {
                    BinOp::Lt(_) => "int.lt",
                    BinOp::Le(_) => "int.le",
                    BinOp::Gt(_) => "int.gt",
                    _ => "int.ge",
                };
                Ok((op(name, vec![x, y]), Ty::Bool))
            }
            _ => refuse(
                "unsupported",
                b,
                format!("the operator {} is not supported here", text(&b.op)),
            ),
        }
    }

    // -----------------------------------------------------------------------
    // Calls
    // -----------------------------------------------------------------------

    fn call(&mut self, c: &syn::ExprCall, sc: &Scope, want: Option<&Ty>) -> R<(Expr, Ty)> {
        let E::Path(fp) = &*c.func else {
            return refuse("unsupported", c, "only a named function is called");
        };
        let (before, last) = path_parts(fp);
        let args: Vec<&E> = c.args.iter().collect();
        let one = |name: &str| -> R<&E> {
            match args[..] {
                [x] => Ok(x),
                _ => refuse("bad-arity", c, format!("{name} takes one argument")),
            }
        };
        if before.is_none() && LIBRARY.contains(&last.as_str()) && self.p.function(&last).is_none()
        {
            return self.library(c, &last, &args, sc);
        }
        // Some(x), and an enum's variant of fields
        if before.is_none() && last == "Some" {
            let inner = match want {
                Some(Ty::Option(t)) => Some((**t).clone()),
                _ => None,
            };
            let (x, t) = self.typed(one("Some")?, sc, inner.as_ref())?;
            return Ok((Expr::variant("Some", vec![x]), Ty::Option(Box::new(t))));
        }
        if let Some(e) = before.as_ref().filter(|b| self.p.enums.contains_key(b)) {
            let cases = crate::program::enum_cases(self.p, e);
            let Some((_, fields)) = cases.iter().find(|(t, _)| *t == last) else {
                return refuse("unknown-name", c, format!("{e} has no variant {last}"));
            };
            if fields.len() != args.len() {
                return refuse(
                    "bad-arity",
                    c,
                    format!("{e}::{last} has {} fields", fields.len()),
                );
            }
            let mut of = Vec::new();
            for (a, t) in args.iter().zip(fields) {
                of.push(self.typed(a, sc, Some(t))?.0);
            }
            return Ok((Expr::variant(&last, of), Ty::Enum(e.clone())));
        }
        // a model value: Proc("p1")
        if before.is_none()
            && let Some(s) = self.p.structs.get(&last)
            && crate::program::has_attr(&s.item.attrs, "model_value")
        {
            let E::Lit(syn::ExprLit {
                lit: syn::Lit::Str(name),
                ..
            }) = one(&last)?
            else {
                return refuse(
                    "bad-domain",
                    c,
                    format!("a model value is {last}(\"name\")"),
                );
            };
            return Ok((
                Expr::lit(Value::Model(last.clone(), name.value())),
                Ty::Sort(last),
            ));
        }
        // a collection's constructor
        if let Some(kind) = before.as_deref() {
            let collection = matches!(
                kind,
                "Vec" | "BTreeSet" | "HashSet" | "BTreeMap" | "HashMap" | "VecDeque" | "String"
            );
            if collection {
                return self.construct(c, kind, &last, &args, sc, want);
            }
        }
        if before.is_none()
            && let Some((qualname, params, ret)) = self.functions.function(&last, c)?
        {
            if params.len() != args.len() {
                return refuse(
                    "bad-arity",
                    c,
                    format!("{last} takes {} arguments", params.len()),
                );
            }
            let mut out = Vec::new();
            for (a, t) in args.iter().zip(&params) {
                out.push(self.typed(a, sc, Some(t))?.0);
            }
            return Ok((
                Expr::Apply {
                    operator: None,
                    function: Some(qualname),
                    args: out,
                },
                ret,
            ));
        }
        refuse(
            "unsupported",
            c,
            format!("calling {} is not supported", text(&c.func)),
        )
    }

    fn construct(
        &mut self,
        c: &syn::ExprCall,
        kind: &str,
        how: &str,
        args: &[&E],
        sc: &Scope,
        want: Option<&Ty>,
    ) -> R<(Expr, Ty)> {
        let ordered = kind.starts_with("BTree");
        let wanted = |of: fn(&Ty) -> Option<Ty>| want.and_then(of);
        match (kind, how, args) {
            ("String", "new", []) => Ok((Expr::lit(Value::Str(String::new())), Ty::Str)),
            ("String", "from", [x]) => {
                let (v, t) = self.typed(x, sc, Some(&Ty::Str))?;
                if t != Ty::Str {
                    return refuse("unsupported", x, "String::from takes a string");
                }
                Ok((v, t))
            }
            ("Vec" | "VecDeque", "new", []) => match want {
                Some(t @ Ty::Seq(..)) => Ok((Expr::Seq { items: vec![] }, t.clone())),
                _ => refuse(
                    "missing-type",
                    c,
                    "an empty Vec says nothing of what it holds: give its type",
                ),
            },
            ("BTreeSet" | "HashSet", "new", []) => match want {
                Some(t @ Ty::Set(..)) => Ok((Expr::Set { items: vec![] }, t.clone())),
                _ => refuse(
                    "missing-type",
                    c,
                    "an empty set says nothing of what it holds: give its type",
                ),
            },
            ("BTreeMap" | "HashMap", "new", []) => match want {
                Some(t @ Ty::Map(..)) => Ok((Expr::Map { entries: vec![] }, t.clone())),
                _ => refuse(
                    "missing-type",
                    c,
                    "an empty map says nothing of what it holds: give its type",
                ),
            },
            ("Vec" | "VecDeque", "from", [E::Array(a)]) => {
                let elem = wanted(|t| t.clone().into_elem());
                let (items, t) = self.items(a.elems.iter(), sc, elem, args[0])?;
                Ok((Expr::Seq { items }, Ty::Seq(Box::new(t), "Vec")))
            }
            ("BTreeSet" | "HashSet", "from", [E::Array(a)]) => {
                let elem = wanted(|t| t.clone().into_elem());
                let (items, t) = self.items(a.elems.iter(), sc, elem, args[0])?;
                Ok((Expr::Set { items }, Ty::Set(Box::new(t), ordered)))
            }
            ("BTreeMap" | "HashMap", "from", [E::Array(a)]) => {
                let mut entries = Vec::new();
                let (mut kt, mut vt) = match want {
                    Some(Ty::Map(k, v, _)) => (Some((**k).clone()), Some((**v).clone())),
                    _ => (None, None),
                };
                for x in &a.elems {
                    let E::Tuple(t) = x else {
                        return refuse("unsupported", x, "a map is made of (key, value) pairs");
                    };
                    let [k, v] = &t.elems.iter().collect::<Vec<_>>()[..] else {
                        return refuse("unsupported", x, "a map is made of (key, value) pairs");
                    };
                    let (k, ty) = self.typed(k, sc, kt.as_ref())?;
                    kt.get_or_insert(ty);
                    let (v, ty) = self.typed(v, sc, vt.as_ref())?;
                    vt.get_or_insert(ty);
                    entries.push((k, v));
                }
                match (kt, vt) {
                    (Some(k), Some(v)) => Ok((
                        Expr::Map { entries },
                        Ty::Map(Box::new(k), Box::new(v), ordered),
                    )),
                    _ => refuse(
                        "missing-type",
                        c,
                        "an empty map says nothing of what it holds: give its type",
                    ),
                }
            }
            _ => refuse(
                "unsupported",
                c,
                format!("{kind}::{how} is not supported here"),
            ),
        }
    }

    /// The library's primitives and helpers.
    fn library(&mut self, c: &syn::ExprCall, name: &str, args: &[&E], sc: &Scope) -> R<(Expr, Ty)> {
        let arity = |n: usize| -> R<()> {
            if args.len() == n {
                Ok(())
            } else {
                refuse(
                    "bad-arity",
                    c,
                    format!("{name} takes {n} argument{}", if n == 1 { "" } else { "s" }),
                )
            }
        };
        match name {
            "prime" => {
                arity(1)?;
                let (x, t) = self.expr(args[0], sc)?;
                Ok((
                    match x {
                        Expr::Var { name, .. } => Expr::Var { name, primed: true },
                        x => Expr::Prime { arg: Box::new(x) },
                    },
                    t,
                ))
            }
            "unchanged" => {
                arity(1)?;
                let parts: Vec<&E> = match args[0] {
                    E::Tuple(t) => t.elems.iter().collect(),
                    x => vec![x],
                };
                let mut out = Vec::new();
                for p in parts {
                    out.push(self.expr(p, sc)?.0);
                }
                Ok((Expr::Unchanged { args: out }, Ty::Bool))
            }
            "implies" => {
                arity(2)?;
                let (a, _) = self.typed(args[0], sc, Some(&Ty::Bool))?;
                let (b, _) = self.typed(args[1], sc, Some(&Ty::Bool))?;
                Ok((op("implies", vec![a, b]), Ty::Bool))
            }
            "always" | "eventually" => {
                arity(1)?;
                let (a, _) = self.typed(args[0], sc, Some(&Ty::Bool))?;
                let arg = Box::new(a);
                Ok((
                    if name == "always" {
                        Expr::Always { arg }
                    } else {
                        Expr::Eventually { arg }
                    },
                    Ty::Bool,
                ))
            }
            "leads_to" => {
                arity(2)?;
                let (a, _) = self.typed(args[0], sc, Some(&Ty::Bool))?;
                let (b, _) = self.typed(args[1], sc, Some(&Ty::Bool))?;
                Ok((Expr::LeadsTo { args: vec![a, b] }, Ty::Bool))
            }
            "enabled" | "weak_fairness" | "strong_fairness" => {
                arity(1)?;
                let (action, args) = self.step(args[0], sc)?;
                Ok((
                    if name == "enabled" {
                        Expr::Enabled { action, args }
                    } else {
                        Expr::Fair {
                            strong: name == "strong_fairness",
                            action,
                            args,
                        }
                    },
                    Ty::Bool,
                ))
            }
            "choose" => {
                arity(2)?;
                let it = self.iter(args[0], sc)?;
                let set = it
                    .set
                    .clone()
                    .unwrap_or_else(|| op("seq.elems", vec![it.seq.clone()]));
                let (f, _) = self.lambda(args[1], sc, std::slice::from_ref(&it.elem))?;
                Ok((op("set.choose", vec![set, f]), it.elem))
            }
            "symmetry" => {
                arity(1)?;
                let it = self.iter(args[0], sc)?;
                let set = it
                    .set
                    .clone()
                    .unwrap_or_else(|| op("seq.elems", vec![it.seq.clone()]));
                Ok((set, Ty::Set(Box::new(it.elem), true)))
            }
            _ => refuse(
                "misplaced-clause",
                c,
                format!("{name} does not belong in an expression"),
            ),
        }
    }

    /// `s.a(args)` in `enabled` or a fairness primitive: the action and its arguments.
    fn step(&mut self, e: &E, sc: &Scope) -> R<(String, Vec<Expr>)> {
        if let E::MethodCall(m) = e
            && self.is_state(&m.receiver, sc)
        {
            let name = m.method.to_string();
            let Some(params) = sc.spec.and_then(|s| s.actions.get(&name)) else {
                return refuse(
                    "unknown-name",
                    e,
                    format!(
                        "{} has no action {name}",
                        sc.spec.map_or("the state", |s| s.name.as_str())
                    ),
                );
            };
            if params.len() != m.args.len() {
                return refuse(
                    "bad-arity",
                    e,
                    format!("{name} takes {} arguments", params.len()),
                );
            }
            let mut args = Vec::new();
            for (a, (_, t)) in m.args.iter().zip(params.clone()) {
                args.push(self.typed(a, sc, Some(&t))?.0);
            }
            return Ok((name, args));
        }
        refuse(
            "bad-clause",
            e,
            "this takes an action of the state, called: s.tick()",
        )
    }

    /// A closure as an IR function, its parameters of the types given.
    fn lambda(&mut self, e: &E, sc: &Scope, params: &[Ty]) -> R<(Expr, Ty)> {
        let E::Closure(c) = e else {
            return refuse("unsupported", e, "a closure is taken here");
        };
        if c.inputs.len() != params.len() {
            return refuse(
                "bad-arity",
                c,
                format!(
                    "this closure takes {} parameter{} here",
                    params.len(),
                    if params.len() == 1 { "" } else { "s" }
                ),
            );
        }
        let mut inner = sc.clone();
        let mut names = Vec::new();
        let mut lets = Vec::new();
        for (p, t) in c.inputs.iter().zip(params) {
            let n = self.fresh("x");
            self.bind_pattern(p, &Expr::local(&n), t, &mut inner, &mut lets)?;
            names.push(n);
        }
        let (body, t) = self.typed(&c.body, &inner, None)?;
        let body = lets
            .into_iter()
            .rev()
            .fold(body, |b, (n, v)| Expr::let_(&n, v, b));
        Ok((Expr::func(names, body), t))
    }

    /// Bind a pattern of names and tuples to `value`, of the type `t`: the lets it needs.
    fn bind_pattern(
        &mut self,
        p: &Pat,
        value: &Expr,
        t: &Ty,
        sc: &mut Scope,
        lets: &mut Vec<(String, Expr)>,
    ) -> R<()> {
        let p = strip(p);
        match p {
            Pat::Ident(i) if i.subpat.is_none() => {
                let name = i.ident.to_string();
                match value {
                    Expr::Local { name: ir } => sc.local(&name, ir, t.clone()),
                    _ => {
                        let ir = self.fresh(&name);
                        lets.push((ir.clone(), value.clone()));
                        sc.local(&name, &ir, t.clone());
                    }
                }
                Ok(())
            }
            Pat::Wild(_) => Ok(()),
            Pat::Tuple(tp) => {
                let Ty::Tuple(ts) = t else {
                    return refuse(
                        "unsupported",
                        p,
                        "a tuple pattern of a value that is not a tuple",
                    );
                };
                if ts.len() != tp.elems.len() {
                    return refuse("unsupported", p, "the tuple has another number of fields");
                }
                for (i, (q, ft)) in tp.elems.iter().zip(ts).enumerate() {
                    let get = op("tuple.get", vec![value.clone(), Expr::int(i as i128)]);
                    self.bind_pattern(q, &get, ft, sc, lets)?;
                }
                Ok(())
            }
            _ => refuse("unsupported", p, "this pattern is not supported here"),
        }
    }

    fn macro_expr(&mut self, m: &syn::Macro, sc: &Scope, want: Option<&Ty>) -> R<(Expr, Ty)> {
        let name = m
            .path
            .segments
            .last()
            .map(|s| s.ident.to_string())
            .unwrap_or_default();
        match name.as_str() {
            "vec" => {
                let elem = want.and_then(|t| t.clone().into_elem());
                if let Ok(rep) = m.parse_body_with(|input: syn::parse::ParseStream| {
                    let x: E = input.parse()?;
                    input.parse::<Token![;]>()?;
                    let n: E = input.parse()?;
                    Ok((x, n))
                }) {
                    let (x, t) = self.typed(&rep.0, sc, elem.as_ref())?;
                    let (n, _) = self.typed(&rep.1, sc, Some(&Ty::usize()))?;
                    return Ok((
                        op("seq.repeat", vec![Expr::Seq { items: vec![x] }, n]),
                        Ty::Seq(Box::new(t), "Vec"),
                    ));
                }
                let xs = m
                    .parse_body_with(Punctuated::<E, Token![,]>::parse_terminated)
                    .map_err(syntax)?;
                if xs.is_empty() {
                    return match want {
                        Some(t @ Ty::Seq(..)) => Ok((Expr::Seq { items: vec![] }, t.clone())),
                        _ => refuse(
                            "missing-type",
                            m,
                            "an empty vec! says nothing of what it holds: give its type",
                        ),
                    };
                }
                let node = E::Macro(syn::ExprMacro {
                    attrs: vec![],
                    mac: m.clone(),
                });
                let (items, t) = self.items(xs.iter(), sc, elem, &node)?;
                Ok((Expr::Seq { items }, Ty::Seq(Box::new(t), "Vec")))
            }
            "matches" => {
                let (x, pat) = m
                    .parse_body_with(|input: syn::parse::ParseStream| {
                        let x: E = input.parse()?;
                        input.parse::<Token![,]>()?;
                        let p = Pat::parse_multi_with_leading_vert(input)?;
                        let guard = if input.peek(Token![if]) {
                            input.parse::<Token![if]>()?;
                            Some(input.parse::<E>()?)
                        } else {
                            None
                        };
                        input.parse::<Option<Token![,]>>()?;
                        Ok((x, (p, guard)))
                    })
                    .map_err(syntax)?;
                let (pat, guard) = pat;
                let (v, t) = self.expr(&x, sc)?;
                let arms = vec![(pat, guard, lit_bool(true))];
                self.case(v, &t, arms, Some(lit_bool(false)), sc, &x)
                    .map(|e| (e, Ty::Bool))
            }
            _ => refuse("unsupported", m, format!("{name}! is not supported here")),
        }
    }

    // -----------------------------------------------------------------------
    // Methods
    // -----------------------------------------------------------------------

    fn method(&mut self, m: &syn::ExprMethodCall, sc: &Scope, want: Option<&Ty>) -> R<(Expr, Ty)> {
        let name = m.method.to_string();
        let args: Vec<&E> = m.args.iter().collect();
        let arity = |n: usize| -> R<()> {
            if args.len() == n {
                Ok(())
            } else {
                refuse(
                    "bad-arity",
                    m,
                    format!(
                        "{name} takes {n} argument{} here",
                        if n == 1 { "" } else { "s" }
                    ),
                )
            }
        };
        if self.is_state(&m.receiver, sc) {
            return self.self_call(m, &name, sc);
        }
        // the consumers of an iterator
        const CONSUMERS: &[&str] = &[
            "all", "any", "count", "sum", "min", "max", "collect", "fold",
        ];
        if CONSUMERS.contains(&name.as_str()) && self.is_iterator(&m.receiver) {
            return self.consume(m, &name, &args, sc, want);
        }
        // (a..b).contains(&x)
        if let E::Paren(p) = &*m.receiver
            && let E::Range(r) = &*p.expr
            && name == "contains"
        {
            arity(1)?;
            let (x, t) = self.typed(args[0], sc, None)?;
            // x in lo..hi, as a checker best enumerates an initial value
            if let (Some(lo), Some(hi)) = (&r.start, &r.end) {
                let (lo, _) = self.typed(lo, sc, Some(&t))?;
                let (hi, _) = self.typed(hi, sc, Some(&t))?;
                let hi = if matches!(r.limits, syn::RangeLimits::Closed(_)) {
                    op("int.add", vec![hi, Expr::int(1)])
                } else {
                    hi
                };
                return Ok((
                    op("set.contains", vec![op("set.range", vec![lo, hi]), x]),
                    Ty::Bool,
                ));
            }
            let e = match (&r.start, &r.end) {
                (Some(lo), None) => op("int.le", vec![self.typed(lo, sc, Some(&t))?.0, x]),
                (None, Some(hi)) => {
                    let (h, _) = self.typed(hi, sc, Some(&t))?;
                    op(
                        if matches!(r.limits, syn::RangeLimits::Closed(_)) {
                            "int.le"
                        } else {
                            "int.lt"
                        },
                        vec![x, h],
                    )
                }
                _ => lit_bool(true),
            };
            return Ok((e, Ty::Bool));
        }
        let (base, t) = self.expr(&m.receiver, sc)?;
        let arg = |this: &mut Self, i: usize, w: Option<&Ty>| -> R<Expr> {
            Ok(this.typed(args[i], sc, w)?.0)
        };
        if matches!(
            name.as_str(),
            "clone"
                | "to_owned"
                | "to_vec"
                | "as_slice"
                | "as_ref"
                | "copied"
                | "cloned"
                | "to_string"
                | "as_str"
                | "into"
        ) {
            arity(0)?;
            return Ok((base, t));
        }
        match &t {
            Ty::Int { .. } => match name.as_str() {
                "min" | "max" => {
                    arity(1)?;
                    let y = arg(self, 0, Some(&t))?;
                    Ok((
                        op(
                            if name == "min" { "int.min" } else { "int.max" },
                            vec![base, y],
                        ),
                        t,
                    ))
                }
                "abs" => {
                    arity(0)?;
                    Ok((ranged("int.abs", vec![base], &t), t))
                }
                "pow" => {
                    arity(1)?;
                    let y = arg(self, 0, Some(&Ty::int("u32")))?;
                    Ok((ranged("int.pow", vec![base, y], &t), t))
                }
                "wrapping_add" | "wrapping_sub" | "wrapping_mul" => {
                    arity(1)?;
                    let y = arg(self, 0, Some(&t))?;
                    let inner = op(arith_of(&name), vec![base, y]);
                    Ok((ranged("int.wrap", vec![inner], &t), t))
                }
                "checked_add" | "checked_sub" | "checked_mul" | "checked_div" | "checked_rem" => {
                    arity(1)?;
                    let y = arg(self, 0, Some(&t))?;
                    let r = self.fresh("r");
                    let (lo, hi) = t.range().expect("an integer");
                    let zero = name.ends_with("div") || name.ends_with("rem");
                    let inner = op(arith_of(&name), vec![base, y.clone()]);
                    let local = Expr::local(&r);
                    let within = op(
                        "and",
                        vec![
                            op("int.le", vec![Expr::int(lo as i128), local.clone()]),
                            op("int.le", vec![local.clone(), Expr::int(hi as i128)]),
                        ],
                    );
                    let some = Expr::if_(
                        within,
                        Expr::variant("Some", vec![local]),
                        Expr::variant("None", vec![]),
                    );
                    let e = Expr::let_(&r, inner, some);
                    let e = if zero {
                        Expr::if_(
                            op("eq", vec![y, Expr::int(0)]),
                            Expr::variant("None", vec![]),
                            e,
                        )
                    } else {
                        e
                    };
                    Ok((e, Ty::Option(Box::new(t))))
                }
                "saturating_add" | "saturating_sub" | "saturating_mul" => {
                    arity(1)?;
                    let y = arg(self, 0, Some(&t))?;
                    let (lo, hi) = t.range().expect("an integer");
                    let inner = op(arith_of(&name), vec![base, y]);
                    Ok((
                        op(
                            "int.max",
                            vec![
                                Expr::int(lo as i128),
                                op("int.min", vec![Expr::int(hi as i128), inner]),
                            ],
                        ),
                        t,
                    ))
                }
                "rem_euclid" => {
                    arity(1)?;
                    let y = arg(self, 0, Some(&t))?;
                    Ok((op("int.mod_floor", vec![base, op("int.abs", vec![y])]), t))
                }
                "is_positive" | "is_negative" => {
                    arity(0)?;
                    Ok((
                        op(
                            if name == "is_positive" {
                                "int.gt"
                            } else {
                                "int.lt"
                            },
                            vec![base, Expr::int(0)],
                        ),
                        Ty::Bool,
                    ))
                }
                _ => refuse(
                    "unsupported",
                    m,
                    format!("{name} of an integer is not supported"),
                ),
            },
            Ty::Str => match name.as_str() {
                "is_empty" => {
                    arity(0)?;
                    Ok((
                        op("eq", vec![base, Expr::lit(Value::Str(String::new()))]),
                        Ty::Bool,
                    ))
                }
                _ => refuse(
                    "unsupported",
                    m,
                    format!(
                        "{name} of a string is not supported: a checker's strings have no characters"
                    ),
                ),
            },
            Ty::Seq(of, _) => match name.as_str() {
                "len" => {
                    arity(0)?;
                    Ok((op("seq.len", vec![base]), Ty::usize()))
                }
                "is_empty" => {
                    arity(0)?;
                    Ok((op("eq", vec![base, Expr::Seq { items: vec![] }]), Ty::Bool))
                }
                "contains" => {
                    arity(1)?;
                    let x = arg(self, 0, Some(of))?;
                    Ok((op("seq.contains", vec![base, x]), Ty::Bool))
                }
                "first" | "last" => {
                    arity(0)?;
                    let get = op(
                        if name == "first" {
                            "seq.first"
                        } else {
                            "seq.last"
                        },
                        vec![base.clone()],
                    );
                    let empty = op("eq", vec![op("seq.len", vec![base]), Expr::int(0)]);
                    Ok((
                        Expr::if_(
                            empty,
                            Expr::variant("None", vec![]),
                            Expr::variant("Some", vec![get]),
                        ),
                        Ty::Option(of.clone()),
                    ))
                }
                "get" => {
                    arity(1)?;
                    let i = arg(self, 0, Some(&Ty::usize()))?;
                    let (s, ix) = (self.fresh("s"), self.fresh("i"));
                    let (sl, il) = (Expr::local(&s), Expr::local(&ix));
                    let within = op(
                        "and",
                        vec![
                            op("int.le", vec![Expr::int(0), il.clone()]),
                            op("int.lt", vec![il.clone(), op("seq.len", vec![sl.clone()])]),
                        ],
                    );
                    let body = Expr::if_(
                        within,
                        Expr::variant("Some", vec![op("seq.at", vec![sl, il])]),
                        Expr::variant("None", vec![]),
                    );
                    Ok((
                        Expr::let_(&s, base, Expr::let_(&ix, i, body)),
                        Ty::Option(of.clone()),
                    ))
                }
                "starts_with" => {
                    arity(1)?;
                    let w = arg(self, 0, Some(&t))?;
                    let n = self.fresh("w");
                    let prefix = op(
                        "seq.slice_py",
                        vec![base, Expr::int(0), op("seq.len", vec![Expr::local(&n)])],
                    );
                    Ok((
                        Expr::let_(&n, w, op("eq", vec![prefix, Expr::local(&n)])),
                        Ty::Bool,
                    ))
                }
                "concat" => {
                    arity(0)?;
                    let Ty::Seq(inner, _) = &**of else {
                        return refuse("unsupported", m, "concat is of a sequence of sequences");
                    };
                    let parts = match &base {
                        Expr::Seq { items } => items.clone(),
                        _ => {
                            let (a, x) = (self.fresh("a"), self.fresh("x"));
                            let f = Expr::func(
                                vec![a.clone(), x.clone()],
                                op("seq.concat", vec![Expr::local(&a), Expr::local(&x)]),
                            );
                            return Ok((
                                op("seq.fold", vec![base, Expr::Seq { items: vec![] }, f]),
                                Ty::Seq(inner.clone(), "Vec"),
                            ));
                        }
                    };
                    let e = parts
                        .into_iter()
                        .reduce(|a, b| op("seq.concat", vec![a, b]))
                        .unwrap_or(Expr::Seq { items: vec![] });
                    Ok((e, Ty::Seq(inner.clone(), "Vec")))
                }
                _ => refuse(
                    "unsupported",
                    m,
                    format!("{name} of a Vec is not supported here"),
                ),
            },
            Ty::Set(of, _) => match name.as_str() {
                "len" => {
                    arity(0)?;
                    Ok((op("set.card", vec![base]), Ty::usize()))
                }
                "is_empty" => {
                    arity(0)?;
                    Ok((op("eq", vec![base, Expr::Set { items: vec![] }]), Ty::Bool))
                }
                "contains" => {
                    arity(1)?;
                    let x = arg(self, 0, Some(of))?;
                    Ok((op("set.contains", vec![base, x]), Ty::Bool))
                }
                "is_subset" | "is_superset" => {
                    arity(1)?;
                    let x = arg(self, 0, Some(&t))?;
                    let args = if name == "is_subset" {
                        vec![base, x]
                    } else {
                        vec![x, base]
                    };
                    Ok((op("set.subset", args), Ty::Bool))
                }
                "is_disjoint" => {
                    arity(1)?;
                    let x = arg(self, 0, Some(&t))?;
                    Ok((
                        op(
                            "eq",
                            vec![
                                op("set.card", vec![op("set.inter", vec![base, x])]),
                                Expr::int(0),
                            ],
                        ),
                        Ty::Bool,
                    ))
                }
                _ => refuse(
                    "unsupported",
                    m,
                    format!("{name} of a set is not supported here"),
                ),
            },
            Ty::Map(k, v, _) => match name.as_str() {
                "len" => {
                    arity(0)?;
                    Ok((op("map.len", vec![base]), Ty::usize()))
                }
                "is_empty" => {
                    arity(0)?;
                    Ok((
                        op("eq", vec![base, Expr::Map { entries: vec![] }]),
                        Ty::Bool,
                    ))
                }
                "contains_key" => {
                    arity(1)?;
                    let x = arg(self, 0, Some(k))?;
                    Ok((op("map.has", vec![base, x]), Ty::Bool))
                }
                "get" => {
                    arity(1)?;
                    let x = arg(self, 0, Some(k))?;
                    let (mn, kn) = (self.fresh("m"), self.fresh("k"));
                    let (ml, kl) = (Expr::local(&mn), Expr::local(&kn));
                    let body = Expr::if_(
                        op("map.has", vec![ml.clone(), kl.clone()]),
                        Expr::variant("Some", vec![op("map.get", vec![ml, kl])]),
                        Expr::variant("None", vec![]),
                    );
                    Ok((
                        Expr::let_(&mn, base, Expr::let_(&kn, x, body)),
                        Ty::Option(v.clone()),
                    ))
                }
                _ => refuse(
                    "unsupported",
                    m,
                    format!("{name} of a map is not supported here"),
                ),
            },
            Ty::Option(of) => self.option(m, &name, &args, base, of, sc, want),
            _ => refuse("unsupported", m, format!("{name} is not supported here")),
        }
    }

    #[allow(clippy::too_many_arguments)]
    fn option(
        &mut self,
        m: &syn::ExprMethodCall,
        name: &str,
        args: &[&E],
        base: Expr,
        of: &Ty,
        sc: &Scope,
        want: Option<&Ty>,
    ) -> R<(Expr, Ty)> {
        let arity = |n: usize| -> R<()> {
            if args.len() == n {
                Ok(())
            } else {
                refuse(
                    "bad-arity",
                    m,
                    format!(
                        "{name} takes {n} argument{} here",
                        if n == 1 { "" } else { "s" }
                    ),
                )
            }
        };
        match name {
            "is_some" | "is_none" => {
                arity(0)?;
                let none = Expr::variant("None", vec![]);
                Ok((
                    op(
                        if name == "is_none" { "eq" } else { "ne" },
                        vec![base, none],
                    ),
                    Ty::Bool,
                ))
            }
            "unwrap" | "expect" => {
                arity(if name == "expect" { 1 } else { 0 })?;
                let message = match args.first() {
                    Some(E::Lit(syn::ExprLit {
                        lit: syn::Lit::Str(s),
                        ..
                    })) => s.value(),
                    Some(x) => return refuse("unsupported", x, "expect takes a string literal"),
                    None => "called `Option::unwrap()` on a `None` value".into(),
                };
                let x = self.fresh("x");
                let e = Expr::Case {
                    of: Box::new(base),
                    arms: vec![Arm {
                        tag: "Some".into(),
                        binds: vec![x.clone()],
                        body: Expr::local(&x),
                    }],
                    otherwise: Some(Box::new(Expr::Fail { message })),
                };
                Ok((e, of.clone()))
            }
            "unwrap_or" => {
                arity(1)?;
                let (d, _) = self.typed(args[0], sc, Some(of))?;
                let x = self.fresh("x");
                let e = Expr::Case {
                    of: Box::new(base),
                    arms: vec![Arm {
                        tag: "Some".into(),
                        binds: vec![x.clone()],
                        body: Expr::local(&x),
                    }],
                    otherwise: Some(Box::new(d)),
                };
                Ok((e, of.clone()))
            }
            "is_some_and" | "is_none_or" | "map" => {
                arity(1)?;
                let (f, t) = self.lambda(args[0], sc, std::slice::from_ref(of))?;
                let Expr::Fn { params, body } = f else {
                    unreachable!("a lambda is a function")
                };
                let (body, otherwise, ty) = match name {
                    "is_some_and" => (*body, lit_bool(false), Ty::Bool),
                    "is_none_or" => (*body, lit_bool(true), Ty::Bool),
                    _ => (
                        Expr::variant("Some", vec![*body]),
                        Expr::variant("None", vec![]),
                        Ty::Option(Box::new(t)),
                    ),
                };
                let e = Expr::Case {
                    of: Box::new(base),
                    arms: vec![Arm {
                        tag: "Some".into(),
                        binds: params,
                        body,
                    }],
                    otherwise: Some(Box::new(otherwise)),
                };
                Ok((e, ty))
            }
            _ => {
                let _ = want;
                refuse(
                    "unsupported",
                    m,
                    format!("{name} of an Option is not supported"),
                )
            }
        }
    }

    /// `s.f(args)` or `self.f(args)`: an operator.
    fn self_call(&mut self, m: &syn::ExprMethodCall, name: &str, sc: &Scope) -> R<(Expr, Ty)> {
        let spec = sc.spec;
        if let Some((params, ret)) = spec.and_then(|s| s.operators.get(name)).cloned() {
            if params.len() != m.args.len() {
                return refuse(
                    "bad-arity",
                    m,
                    format!("{name} takes {} arguments", params.len()),
                );
            }
            let mut args = Vec::new();
            for (a, (_, t)) in m.args.iter().zip(&params) {
                args.push(self.typed(a, sc, Some(t))?.0);
            }
            return Ok((
                Expr::Apply {
                    operator: Some(name.to_string()),
                    function: None,
                    args,
                },
                ret,
            ));
        }
        if spec.is_some_and(|s| s.actions.contains_key(name)) {
            if sc.self_ {
                return refuse(
                    "unsupported",
                    m,
                    format!("calling {name} from a body is not supported yet"),
                );
            }
            return refuse(
                "misplaced-clause",
                m,
                format!(
                    "an action is named only in enabled, weak_fairness and strong_fairness: {name}"
                ),
            );
        }
        refuse(
            "unknown-name",
            m,
            format!(
                "{} has no #[pure] method {name}",
                spec.map_or("the state", |s| s.name.as_str())
            ),
        )
    }

    // -----------------------------------------------------------------------
    // Iterators
    // -----------------------------------------------------------------------

    fn is_iterator(&self, e: &E) -> bool {
        match e {
            E::MethodCall(m) => matches!(
                m.method.to_string().as_str(),
                "iter"
                    | "into_iter"
                    | "map"
                    | "filter"
                    | "enumerate"
                    | "rev"
                    | "zip"
                    | "windows"
                    | "keys"
                    | "values"
                    | "chain"
                    | "skip"
                    | "take"
                    | "cloned"
                    | "copied"
            ),
            E::Paren(p) => matches!(&*p.expr, E::Range(_)),
            E::Range(_) => true,
            _ => false,
        }
    }

    /// The elements an expression gives as an iterator.
    fn iter(&mut self, e: &E, sc: &Scope) -> R<Iter> {
        match e {
            E::Paren(p) => self.iter(&p.expr, sc),
            E::Reference(r) => self.iter(&r.expr, sc),
            E::Range(r) => {
                let (Some(lo), Some(hi)) = (&r.start, &r.end) else {
                    return refuse(
                        "unsupported",
                        e,
                        "a range without both ends is not supported",
                    );
                };
                let (lo, hi, t) = self.pair(lo, hi, sc, None)?;
                let hi = if matches!(r.limits, syn::RangeLimits::Closed(_)) {
                    op("int.add", vec![hi, Expr::int(1)])
                } else {
                    hi
                };
                Ok(Iter {
                    seq: op("seq.range", vec![lo, hi]),
                    elem: t,
                    ordered: true,
                    set: None,
                    pairs: None,
                })
            }
            E::MethodCall(m) if self.is_iterator(e) && !self.is_state(&m.receiver, sc) => {
                let name = m.method.to_string();
                let args: Vec<&E> = m.args.iter().collect();
                if matches!(name.as_str(), "iter" | "into_iter" | "cloned" | "copied") {
                    return self.iter(&m.receiver, sc);
                }
                if name == "windows" {
                    let (s, t) = self.expr(&m.receiver, sc)?;
                    let [n] = args[..] else {
                        return refuse("bad-arity", m, "windows takes 1 argument");
                    };
                    let (n, _) = self.typed(n, sc, Some(&Ty::usize()))?;
                    let (sn, nn, i) = (self.fresh("s"), self.fresh("n"), self.fresh("i"));
                    let (sl, nl, il) = (Expr::local(&sn), Expr::local(&nn), Expr::local(&i));
                    let count = op(
                        "int.add",
                        vec![
                            op("int.sub", vec![op("seq.len", vec![sl.clone()]), nl.clone()]),
                            Expr::int(1),
                        ],
                    );
                    let window = Expr::func(
                        vec![i.clone()],
                        op(
                            "seq.slice",
                            vec![sl, il.clone(), op("int.add", vec![il, nl])],
                        ),
                    );
                    let seq = Expr::let_(
                        &sn,
                        s,
                        Expr::let_(
                            &nn,
                            n,
                            op(
                                "seq.map",
                                vec![op("seq.range", vec![Expr::int(0), count]), window],
                            ),
                        ),
                    );
                    return Ok(Iter {
                        seq,
                        elem: t,
                        ordered: true,
                        set: None,
                        pairs: None,
                    });
                }
                if name == "keys" || name == "values" {
                    let (map, t) = self.expr(&m.receiver, sc)?;
                    let Ty::Map(k, v, ordered) = t else {
                        return refuse("unsupported", m, format!("{name} is of a map"));
                    };
                    if name == "keys" {
                        return Ok(self.over_set(op("map.keys", vec![map]), *k, ordered));
                    }
                    return Ok(Iter {
                        seq: op("map.values", vec![map]),
                        elem: *v,
                        ordered: false,
                        set: None,
                        pairs: None,
                    });
                }
                let it = self.iter(&m.receiver, sc)?;
                let need_order = |what: &str| -> R<()> {
                    if it.ordered {
                        Ok(())
                    } else {
                        refuse(
                            "unsupported",
                            m,
                            format!(
                                "{what} shows the order of a set's or map's elements, which a checker does not keep"
                            ),
                        )
                    }
                };
                match name.as_str() {
                    "map" => {
                        let [f] = args[..] else {
                            return refuse("bad-arity", m, "map takes 1 argument");
                        };
                        let (f, t) = self.lambda(f, sc, std::slice::from_ref(&it.elem))?;
                        // set.iter().map(|k| (k, v)): a map from the set
                        let pairs = match (&it.set, &f) {
                            (Some(set), Expr::Fn { params, body }) => match &**body {
                                Expr::Tuple { items }
                                    if items.len() == 2
                                        && matches!(&items[0], Expr::Local { name } if *name == params[0]) =>
                                {
                                    Some((
                                        set.clone(),
                                        Expr::func(params.clone(), items[1].clone()),
                                    ))
                                }
                                _ => None,
                            },
                            _ => None,
                        };
                        Ok(Iter {
                            seq: op("seq.map", vec![it.seq, f]),
                            elem: t,
                            ordered: it.ordered,
                            set: None,
                            pairs,
                        })
                    }
                    "filter" => {
                        let [f] = args[..] else {
                            return refuse("bad-arity", m, "filter takes 1 argument");
                        };
                        let (f, _) = self.lambda(f, sc, std::slice::from_ref(&it.elem))?;
                        Ok(Iter {
                            seq: op("seq.filter", vec![it.seq, f]),
                            elem: it.elem,
                            ordered: it.ordered,
                            set: None,
                            pairs: None,
                        })
                    }
                    "enumerate" => {
                        need_order("enumerate")?;
                        Ok(Iter {
                            seq: op("seq.enumerate", vec![it.seq]),
                            elem: Ty::Tuple(vec![Ty::usize(), it.elem]),
                            ordered: true,
                            set: None,
                            pairs: None,
                        })
                    }
                    "rev" => {
                        need_order("rev")?;
                        Ok(Iter {
                            seq: op("seq.reverse", vec![it.seq]),
                            ..it
                        })
                    }
                    "zip" | "chain" => {
                        need_order(&name)?;
                        let [o] = args[..] else {
                            return refuse("bad-arity", m, format!("{name} takes 1 argument"));
                        };
                        let other = self.iter(o, sc)?;
                        if !other.ordered {
                            return refuse(
                                "unsupported",
                                o,
                                format!(
                                    "{name} of a set's or map's elements shows their order, which a checker does not keep"
                                ),
                            );
                        }
                        if name == "zip" {
                            Ok(Iter {
                                seq: op("seq.zip", vec![it.seq, other.seq]),
                                elem: Ty::Tuple(vec![it.elem, other.elem]),
                                ordered: true,
                                set: None,
                                pairs: None,
                            })
                        } else {
                            Ok(Iter {
                                seq: op("seq.concat", vec![it.seq, other.seq]),
                                ..it
                            })
                        }
                    }
                    "skip" | "take" => {
                        need_order(&name)?;
                        let [n] = args[..] else {
                            return refuse("bad-arity", m, format!("{name} takes 1 argument"));
                        };
                        let (n, _) = self.typed(n, sc, Some(&Ty::usize()))?;
                        let (lo, hi) = if name == "skip" {
                            (n, Expr::lit(Value::None))
                        } else {
                            (Expr::int(0), n)
                        };
                        Ok(Iter {
                            seq: op("seq.slice_py", vec![it.seq, lo, hi]),
                            elem: it.elem,
                            ordered: true,
                            set: None,
                            pairs: None,
                        })
                    }
                    _ => refuse("unsupported", m, format!("{name} is not supported here")),
                }
            }
            _ => {
                let (x, t) = self.expr(e, sc)?;
                match t {
                    Ty::Seq(of, _) => Ok(Iter {
                        seq: x,
                        elem: *of,
                        ordered: true,
                        set: None,
                        pairs: None,
                    }),
                    Ty::Set(of, ordered) => Ok(self.over_set(x, *of, ordered)),
                    Ty::Map(k, v, _) => {
                        let items = op("map.items", vec![x]);
                        Ok(self.over_set(items, Ty::Tuple(vec![*k, *v]), false))
                    }
                    _ => refuse(
                        "unsupported",
                        e,
                        "this is not a collection a checker iterates",
                    ),
                }
            }
        }
    }

    /// What a `for` goes over: the sequence, its element type, and whether its order is Rust's.
    pub fn iterate(&mut self, e: &E, sc: &Scope) -> R<(Expr, Ty, bool)> {
        let it = self.iter(e, sc)?;
        Ok((it.seq, it.elem, it.ordered))
    }

    /// A set's elements: in order where Rust's order is the integers', else in none.
    fn over_set(&mut self, set: Expr, elem: Ty, ordered: bool) -> Iter {
        if ordered && elem.is_int() {
            return Iter {
                seq: op("set.sorted", vec![set.clone()]),
                elem,
                ordered: true,
                set: Some(set),
                pairs: None,
            };
        }
        let x = self.fresh("x");
        let seq = op(
            "map.values",
            vec![op(
                "map.from_set",
                vec![set.clone(), Expr::func(vec![x.clone()], Expr::local(&x))],
            )],
        );
        Iter {
            seq,
            elem,
            ordered: false,
            set: Some(set),
            pairs: None,
        }
    }

    fn consume(
        &mut self,
        m: &syn::ExprMethodCall,
        name: &str,
        args: &[&E],
        sc: &Scope,
        want: Option<&Ty>,
    ) -> R<(Expr, Ty)> {
        let it = self.iter(&m.receiver, sc)?;
        let arity = |n: usize| -> R<()> {
            if args.len() == n {
                Ok(())
            } else {
                refuse(
                    "bad-arity",
                    m,
                    format!(
                        "{name} takes {n} argument{} here",
                        if n == 1 { "" } else { "s" }
                    ),
                )
            }
        };
        match name {
            "all" | "any" => {
                arity(1)?;
                let (f, _) = self.lambda(args[0], sc, std::slice::from_ref(&it.elem))?;
                Ok(match it.set {
                    Some(set) => (
                        op(
                            if name == "all" { "set.all" } else { "set.any" },
                            vec![set, f],
                        ),
                        Ty::Bool,
                    ),
                    None => (
                        op(
                            if name == "all" { "seq.all" } else { "seq.any" },
                            vec![it.seq, f],
                        ),
                        Ty::Bool,
                    ),
                })
            }
            "count" => {
                arity(0)?;
                Ok(match it.set {
                    Some(set) => (op("set.card", vec![set]), Ty::usize()),
                    None => (op("seq.len", vec![it.seq]), Ty::usize()),
                })
            }
            "sum" => {
                arity(0)?;
                let t = match turbofish_type(&m.turbofish) {
                    Some(t) => self.ty(t, sc)?,
                    None => want.cloned().unwrap_or(it.elem.clone()),
                };
                if !t.is_int() {
                    return refuse("unsupported", m, "sum is of integers only");
                }
                Ok((ranged("seq.sum", vec![it.seq], &t), t))
            }
            "min" | "max" => {
                arity(0)?;
                if !it.elem.is_int() {
                    return refuse(
                        "unsupported",
                        m,
                        format!("{name} is supported of integers only"),
                    );
                }
                let s = self.fresh("s");
                let sl = Expr::local(&s);
                let get = op(
                    if name == "min" { "seq.min" } else { "seq.max" },
                    vec![sl.clone()],
                );
                let body = Expr::if_(
                    op("eq", vec![op("seq.len", vec![sl]), Expr::int(0)]),
                    Expr::variant("None", vec![]),
                    Expr::variant("Some", vec![get]),
                );
                Ok((Expr::let_(&s, it.seq, body), Ty::Option(Box::new(it.elem))))
            }
            "fold" => {
                arity(2)?;
                if !it.ordered {
                    return refuse(
                        "unsupported",
                        m,
                        "fold shows the order of a set's or map's elements, which a checker does not keep",
                    );
                }
                let (init, t) = self.typed(args[0], sc, want)?;
                let (f, _) = self.lambda(args[1], sc, &[t.clone(), it.elem.clone()])?;
                Ok((op("seq.fold", vec![it.seq, init, f]), t))
            }
            "collect" => {
                arity(0)?;
                let target = turbofish_type(&m.turbofish).cloned();
                let kind = match &target {
                    Some(syn::Type::Path(p)) => p.path.segments.last().map(|s| s.ident.to_string()),
                    _ => match want {
                        Some(Ty::Seq(..)) => Some("Vec".into()),
                        Some(Ty::Set(_, true)) => Some("BTreeSet".into()),
                        Some(Ty::Set(_, false)) => Some("HashSet".into()),
                        Some(Ty::Map(_, _, true)) => Some("BTreeMap".into()),
                        Some(Ty::Map(_, _, false)) => Some("HashMap".into()),
                        _ => None,
                    },
                };
                match kind.as_deref() {
                    Some("Vec" | "VecDeque") => {
                        if !it.ordered {
                            return refuse(
                                "unsupported",
                                m,
                                "collecting a set's or map's elements into a Vec shows their order, which a checker does not keep",
                            );
                        }
                        Ok((it.seq, Ty::Seq(Box::new(it.elem), "Vec")))
                    }
                    Some(k @ ("BTreeSet" | "HashSet")) => {
                        let set = it.set.unwrap_or_else(|| op("seq.elems", vec![it.seq]));
                        Ok((set, Ty::Set(Box::new(it.elem), k == "BTreeSet")))
                    }
                    Some(k @ ("BTreeMap" | "HashMap")) => {
                        let Some((set, f)) = it.pairs else {
                            return refuse(
                                "unsupported",
                                m,
                                "a map is collected from a set's elements, each mapped to (key, value) with the element as its key",
                            );
                        };
                        let Ty::Tuple(kv) = it.elem else {
                            unreachable!("pairs are tuples")
                        };
                        Ok((
                            op("map.from_set", vec![set, f]),
                            Ty::Map(
                                Box::new(kv[0].clone()),
                                Box::new(kv[1].clone()),
                                k == "BTreeMap",
                            ),
                        ))
                    }
                    _ => refuse(
                        "missing-type",
                        m,
                        "collect says nothing of what it makes: write collect::<Vec<_>>()",
                    ),
                }
            }
            _ => refuse("unsupported", m, format!("{name} is not supported here")),
        }
    }

    // -----------------------------------------------------------------------
    // if, match, blocks
    // -----------------------------------------------------------------------

    fn if_expr(&mut self, i: &syn::ExprIf, sc: &Scope, want: Option<&Ty>) -> R<(Expr, Ty)> {
        let Some((_, otherwise)) = &i.else_branch else {
            return refuse("unsupported", i, "an if with no else has no value");
        };
        if let E::Let(l) = &*i.cond {
            let (v, t) = self.expr(&l.expr, sc)?;
            let (then, tt) = self.pure_block_with(&i.then_branch, sc, want, &l.pat, &t, &v)?;
            let (e, _) = self.typed(otherwise, sc, Some(&tt))?;
            return Ok((then(e), tt));
        }
        let (cond, _) = self.typed(&i.cond, sc, Some(&Ty::Bool))?;
        let (then, t) = self.pure_block(&i.then_branch, sc, want)?;
        let (e, _) = self.typed(otherwise, sc, Some(&t))?;
        Ok((Expr::if_(cond, then, e), t))
    }

    /// `if let pat = v { block } else { ... }`: the block, as a function of the else.
    #[allow(clippy::type_complexity)]
    fn pure_block_with(
        &mut self,
        b: &syn::Block,
        sc: &Scope,
        want: Option<&Ty>,
        pat: &Pat,
        t: &Ty,
        v: &Expr,
    ) -> R<(Box<dyn FnOnce(Expr) -> Expr>, Ty)> {
        let mut arms = Vec::new();
        let body_expr = E::Block(syn::ExprBlock {
            attrs: vec![],
            label: None,
            block: b.clone(),
        });
        arms.push((pat.clone(), None, body_expr));
        let (arms, ty) = self.arms(t, arms, sc, want)?;
        let (v, t) = (v.clone(), t.clone());
        Ok((
            Box::new(move |otherwise: Expr| build_case(v, &t, arms, Some(otherwise))),
            ty,
        ))
    }

    fn match_expr(&mut self, m: &syn::ExprMatch, sc: &Scope, want: Option<&Ty>) -> R<(Expr, Ty)> {
        let (v, t) = self.expr(&m.expr, sc)?;
        let arms: Vec<(Pat, Option<E>, E)> = m
            .arms
            .iter()
            .map(|a| {
                let (pat, guard) = split_guard(&a.pat);
                (pat.clone(), guard.cloned(), (*a.body).clone())
            })
            .collect();
        let (lowered, ty) = self.arms(&t, arms, sc, want)?;
        Ok((build_case(v, &t, lowered, None), ty))
    }

    /// The arms of a match of a value of type `t`: each pattern and its body.
    #[allow(clippy::type_complexity)]
    fn arms(
        &mut self,
        t: &Ty,
        arms: Vec<(Pat, Option<E>, E)>,
        sc: &Scope,
        want: Option<&Ty>,
    ) -> R<(Vec<(Pattern, Expr)>, Ty)> {
        let mut out = Vec::new();
        let mut ty = want.cloned();
        for (pat, guard, body) in arms {
            for p in or_cases(&pat) {
                let (pattern, inner) = self.pattern(p, t, sc)?;
                let pattern = self.guard(pattern, guard.as_ref(), &inner)?;
                let (b, bt) = self.typed(&body, &inner, ty.as_ref())?;
                if ty.is_none()
                    || matches!(ty, Some(Ty::Option(ref x)) if matches!(**x, Ty::Var(_)))
                {
                    ty = Some(bt);
                }
                out.push((pattern, b));
            }
        }
        Ok((out, ty.unwrap_or(Ty::Unit)))
    }

    /// A pattern under a match guard, the guard read where the pattern binds.
    pub fn guard(&mut self, p: Pattern, guard: Option<&E>, inner: &Scope) -> R<Pattern> {
        let Some(g) = guard else { return Ok(p) };
        let (cond, t) = self.typed(g, inner, Some(&Ty::Bool))?;
        if t != Ty::Bool {
            return refuse("unsupported", g, "a match guard is a bool");
        }
        Ok(Pattern::Guarded(Box::new(p), cond))
    }

    /// A pattern of a value of type `t`, and the scope with what it binds.
    pub fn pattern<'s>(&mut self, p: &Pat, t: &Ty, sc: &Scope<'s>) -> R<(Pattern, Scope<'s>)> {
        let p = strip(p);
        let mut inner = sc.clone();
        match p {
            Pat::Wild(_) => Ok((Pattern::Any, inner)),
            Pat::Ident(i)
                if i.subpat.is_none() && !(i.ident == "None" && matches!(t, Ty::Option(_))) =>
            {
                if let Ty::Enum(e) = t
                    && crate::program::enum_cases(self.p, e)
                        .iter()
                        .any(|(tag, _)| i.ident == tag)
                {
                    return Ok((Pattern::Tag(i.ident.to_string(), vec![]), inner));
                }
                let n = self.fresh(&i.ident.to_string());
                inner.local(&i.ident.to_string(), &n, t.clone());
                Ok((Pattern::Bind(n), inner))
            }
            Pat::Ident(_) => Ok((Pattern::Tag("None".into(), vec![]), inner)),
            Pat::Path(pp) => {
                let (_, last) = path_parts(pp);
                Ok((Pattern::Tag(last, vec![]), inner))
            }
            Pat::TupleStruct(ts) => {
                let last = ts
                    .path
                    .segments
                    .last()
                    .map(|s| s.ident.to_string())
                    .unwrap_or_default();
                let fields: Vec<Ty> = match t {
                    Ty::Option(of) if last == "Some" => vec![(**of).clone()],
                    Ty::Enum(e) => crate::program::enum_cases(self.p, e)
                        .into_iter()
                        .find(|(tag, _)| *tag == last)
                        .map(|(_, f)| f)
                        .unwrap_or_default(),
                    _ => {
                        return refuse(
                            "unsupported",
                            p,
                            "this pattern does not match the value's type",
                        );
                    }
                };
                if fields.len() != ts.elems.len() {
                    return refuse(
                        "unsupported",
                        p,
                        format!("{last} has {} fields", fields.len()),
                    );
                }
                let mut binds = Vec::new();
                let mut conds = Vec::new();
                for (q, ft) in ts.elems.iter().zip(&fields) {
                    match pat_name(q) {
                        Some(n) if n == "_" => binds.push(self.fresh("_")),
                        Some(n) => {
                            let ir = self.fresh(&n);
                            inner.local(&n, &ir, ft.clone());
                            binds.push(ir);
                        }
                        // a literal or a variant without fields: a condition of the field
                        None => {
                            let ir = self.fresh("f");
                            let field = Expr::local(&ir);
                            binds.push(ir);
                            match self.pattern(q, ft, &inner)?.0 {
                                Pattern::Value(lit) => conds.push(op("eq", vec![field, lit])),
                                Pattern::Tag(tag, b) if b.is_empty() => {
                                    conds.push(op(
                                        "variant.is",
                                        vec![field, Expr::lit(Value::Str(tag))],
                                    ));
                                }
                                _ => {
                                    return refuse(
                                        "unsupported",
                                        q,
                                        "a pattern that binds inside a variant's field is not supported: match the field in the arm",
                                    );
                                }
                            }
                        }
                    }
                }
                let tag = Pattern::Tag(last, binds);
                match conds.into_iter().reduce(|a, b| op("and", vec![a, b])) {
                    Some(c) => Ok((Pattern::Guarded(Box::new(tag), c), inner)),
                    None => Ok((tag, inner)),
                }
            }
            Pat::Lit(l) => {
                let (v, _) = self.literal(&l.lit, Some(t), &E::Lit(l.clone()))?;
                Ok((Pattern::Value(v), inner))
            }
            _ => refuse("unsupported", p, "this pattern is not supported"),
        }
    }

    /// `matches!` and the like: a case of patterns.
    fn case(
        &mut self,
        v: Expr,
        t: &Ty,
        arms: Vec<(Pat, Option<E>, Expr)>,
        otherwise: Option<Expr>,
        sc: &Scope,
        _node: &E,
    ) -> R<Expr> {
        let mut out = Vec::new();
        for (pat, guard, body) in arms {
            for p in or_cases(&pat) {
                let (pattern, inner) = self.pattern(p, t, sc)?;
                let pattern = self.guard(pattern, guard.as_ref(), &inner)?;
                out.push((pattern, body.clone()));
            }
        }
        Ok(build_case(v, t, out, otherwise))
    }

    /// A block as an expression: its `let`s, changes in place of the locals
    /// it makes, and its value.
    pub fn pure_block(&mut self, b: &syn::Block, sc: &Scope, want: Option<&Ty>) -> R<(Expr, Ty)> {
        let mut inner = sc.clone();
        let mut lets: Vec<(String, Expr)> = Vec::new();
        let n = b.stmts.len();
        for (i, s) in b.stmts.iter().enumerate() {
            let last = i + 1 == n;
            match s {
                syn::Stmt::Expr(e, None) if last => {
                    let (v, t) = self.typed(e, &inner, want)?;
                    return Ok((
                        lets.into_iter()
                            .rev()
                            .fold(v, |b, (n, x)| Expr::let_(&n, x, b)),
                        t,
                    ));
                }
                syn::Stmt::Local(l) => {
                    let Some(init) = &l.init else {
                        return refuse(
                            "unsupported",
                            l,
                            "a let with no value is not supported here",
                        );
                    };
                    if init.diverge.is_some() {
                        return refuse("unsupported", l, "let ... else is not supported");
                    }
                    let declared = match &l.pat {
                        Pat::Type(pt) => Some(self.ty(&pt.ty, &inner)?),
                        _ => None,
                    };
                    let (v, t) = self.typed(&init.expr, &inner, declared.as_ref())?;
                    let mut more = Vec::new();
                    let fresh = self.fresh(&pat_name(&l.pat).unwrap_or_else(|| "t".into()));
                    lets.push((fresh.clone(), v));
                    self.bind_pattern(&l.pat, &Expr::local(&fresh), &t, &mut inner, &mut more)?;
                    lets.extend(more);
                }
                syn::Stmt::Expr(E::MethodCall(m), Some(_)) => {
                    let E::Path(p) = &*m.receiver else {
                        return refuse(
                            "unsupported",
                            m,
                            "only a local of the block changes in place here",
                        );
                    };
                    let Some(Bound::Local(ir, t)) = p
                        .path
                        .get_ident()
                        .and_then(|i| inner.lookup(&i.to_string()))
                        .cloned()
                    else {
                        return refuse(
                            "unsupported",
                            m,
                            "only a local of the block changes in place here",
                        );
                    };
                    let value = self.mutated(m, Expr::local(&ir), &t, &inner)?;
                    let fresh = self.fresh(&ir);
                    lets.push((fresh.clone(), value));
                    let name = p
                        .path
                        .get_ident()
                        .map(|i| i.to_string())
                        .unwrap_or_default();
                    inner.local(&name, &fresh, t);
                }
                _ => {
                    return refuse(
                        "unsupported",
                        s,
                        "a block as a value holds lets, changes of its own locals, and a value",
                    );
                }
            }
        }
        refuse("unsupported", b, "a block as a value ends with its value")
    }

    /// What a change in place, as `xs.push(v)`, makes of `place`'s value.
    pub fn mutated(&mut self, m: &syn::ExprMethodCall, place: Expr, t: &Ty, sc: &Scope) -> R<Expr> {
        let name = m.method.to_string();
        let args: Vec<&E> = m.args.iter().collect();
        let arity = |n: usize| -> R<()> {
            if args.len() == n {
                Ok(())
            } else {
                refuse(
                    "bad-arity",
                    m,
                    format!(
                        "{name} takes {n} argument{} here",
                        if n == 1 { "" } else { "s" }
                    ),
                )
            }
        };
        Ok(match t {
            Ty::Seq(of, _) => match name.as_str() {
                "push" => {
                    arity(1)?;
                    op(
                        "seq.append",
                        vec![place, self.typed(args[0], sc, Some(of))?.0],
                    )
                }
                "pop" => {
                    arity(0)?;
                    Expr::if_(
                        op("eq", vec![op("seq.len", vec![place.clone()]), Expr::int(0)]),
                        place.clone(),
                        op("seq.drop_last", vec![place]),
                    )
                }
                "clear" => {
                    arity(0)?;
                    Expr::Seq { items: vec![] }
                }
                "reverse" => {
                    arity(0)?;
                    op("seq.reverse", vec![place])
                }
                "sort" | "sort_unstable" => {
                    arity(0)?;
                    if !of.is_int() {
                        return refuse("unsupported", m, "sort is supported of integers only");
                    }
                    op("seq.sort", vec![place])
                }
                "extend" => {
                    arity(1)?;
                    let it = self.iter(args[0], sc)?;
                    if !it.ordered {
                        return refuse(
                            "unsupported",
                            m,
                            "extending a Vec from a set or map shows the order of its elements, which a checker does not keep",
                        );
                    }
                    op("seq.concat", vec![place, it.seq])
                }
                "retain" => {
                    arity(1)?;
                    let (f, _) = self.lambda(args[0], sc, std::slice::from_ref(of))?;
                    op("seq.filter", vec![place, f])
                }
                "truncate" => {
                    arity(1)?;
                    let (n, _) = self.typed(args[0], sc, Some(&Ty::usize()))?;
                    op("seq.slice_py", vec![place, Expr::int(0), n])
                }
                "insert" => {
                    arity(2)?;
                    let (i, _) = self.typed(args[0], sc, Some(&Ty::usize()))?;
                    let (v, _) = self.typed(args[1], sc, Some(of))?;
                    let (s, ix) = (self.fresh("s"), self.fresh("i"));
                    let (sl, il) = (Expr::local(&s), Expr::local(&ix));
                    let ok = op("int.le", vec![il.clone(), op("seq.len", vec![sl.clone()])]);
                    let joined = op(
                        "seq.concat",
                        vec![
                            op(
                                "seq.append",
                                vec![
                                    op("seq.slice", vec![sl.clone(), Expr::int(0), il.clone()]),
                                    v,
                                ],
                            ),
                            op("seq.slice", vec![sl.clone(), il, op("seq.len", vec![sl])]),
                        ],
                    );
                    let body = Expr::if_(
                        ok,
                        joined,
                        Expr::Fail {
                            message: "insertion index should be <= len".into(),
                        },
                    );
                    Expr::let_(&s, place, Expr::let_(&ix, i, body))
                }
                _ => {
                    return refuse(
                        "unsupported",
                        m,
                        format!("{name} of a Vec is not supported in a body"),
                    );
                }
            },
            Ty::Set(of, _) => match name.as_str() {
                "insert" => {
                    arity(1)?;
                    op(
                        "set.insert",
                        vec![place, self.typed(args[0], sc, Some(of))?.0],
                    )
                }
                "remove" => {
                    arity(1)?;
                    op(
                        "set.discard",
                        vec![place, self.typed(args[0], sc, Some(of))?.0],
                    )
                }
                "clear" => {
                    arity(0)?;
                    Expr::Set { items: vec![] }
                }
                "extend" => {
                    arity(1)?;
                    let it = self.iter(args[0], sc)?;
                    let other = it.set.unwrap_or_else(|| op("seq.elems", vec![it.seq]));
                    op("set.union", vec![place, other])
                }
                "retain" => {
                    arity(1)?;
                    let (f, _) = self.lambda(args[0], sc, std::slice::from_ref(of))?;
                    op("set.filter", vec![place, f])
                }
                _ => {
                    return refuse(
                        "unsupported",
                        m,
                        format!("{name} of a set is not supported in a body"),
                    );
                }
            },
            Ty::Map(k, v, _) => match name.as_str() {
                "insert" => {
                    arity(2)?;
                    let key = self.typed(args[0], sc, Some(k))?.0;
                    let value = self.typed(args[1], sc, Some(v))?.0;
                    op("map.put", vec![place, key, value])
                }
                "remove" => {
                    arity(1)?;
                    op(
                        "map.remove",
                        vec![place, self.typed(args[0], sc, Some(k))?.0],
                    )
                }
                "clear" => {
                    arity(0)?;
                    Expr::Map { entries: vec![] }
                }
                _ => {
                    return refuse(
                        "unsupported",
                        m,
                        format!("{name} of a map is not supported in a body"),
                    );
                }
            },
            _ => {
                return refuse(
                    "unsupported",
                    m,
                    format!("{name} changes nothing a checker holds"),
                );
            }
        })
    }
}

/// A pattern of a `match`.
#[derive(Clone, Debug)]
pub enum Pattern {
    Any,
    Bind(String),
    Tag(String, Vec<String>),
    Value(Expr),
    /// A pattern, then a condition of what it binds: a match guard, or a
    /// literal inside a variant's pattern, as `Some(0)`.
    Guarded(Box<Pattern>, Expr),
}

fn guarded<B>(arms: &[(Pattern, B)]) -> bool {
    arms.iter().any(|(p, _)| matches!(p, Pattern::Guarded(..)))
}

/// A match of arms some of which are guarded: each arm tried in turn, an arm
/// that does not hold falling through to the next.
fn chain_case(v: Expr, arms: Vec<(Pattern, Expr)>, otherwise: Option<Expr>) -> Expr {
    let x = format!("{}#g", arms.len());
    let local = Expr::local(&x);
    let mut out = otherwise.unwrap_or(Expr::Fail {
        message: "no arm of the match holds".into(),
    });
    for (p, body) in arms.into_iter().rev() {
        out = try_arm(&local, p, body, out);
    }
    Expr::let_(&x, v, out)
}

fn try_arm(v: &Expr, p: Pattern, then: Expr, otherwise: Expr) -> Expr {
    match p {
        Pattern::Any => then,
        Pattern::Bind(n) => Expr::let_(&n, v.clone(), then),
        Pattern::Value(lit) => Expr::if_(op("eq", vec![v.clone(), lit]), then, otherwise),
        Pattern::Tag(tag, binds) => Expr::Case {
            of: Box::new(v.clone()),
            arms: vec![Arm {
                tag,
                binds,
                body: then,
            }],
            otherwise: Some(Box::new(otherwise)),
        },
        Pattern::Guarded(p, cond) => {
            let then = Expr::if_(cond, then, otherwise.clone());
            try_arm(v, *p, then, otherwise)
        }
    }
}

fn or_cases(p: &Pat) -> Vec<&Pat> {
    match p {
        Pat::Or(o) => o.cases.iter().collect(),
        _ => vec![p],
    }
}

/// A `case` of variants, or a chain of `if`s of values, from the arms in order.
fn build_case(v: Expr, t: &Ty, arms: Vec<(Pattern, Expr)>, otherwise: Option<Expr>) -> Expr {
    if guarded(&arms) {
        return chain_case(v, arms, otherwise);
    }
    let variants = matches!(t, Ty::Option(_) | Ty::Enum(_));
    if variants {
        let mut out = Vec::new();
        let mut rest = otherwise;
        for (p, body) in arms {
            match p {
                Pattern::Tag(tag, binds) => {
                    if !out.iter().any(|a: &Arm<Expr>| a.tag == tag) {
                        out.push(Arm { tag, binds, body });
                    }
                }
                Pattern::Any => {
                    rest = Some(body);
                    break;
                }
                Pattern::Bind(n) => {
                    rest = Some(Expr::let_(&n, v.clone(), body));
                    break;
                }
                Pattern::Value(_) | Pattern::Guarded(..) => {}
            }
        }
        return Expr::Case {
            of: Box::new(v),
            arms: out,
            otherwise: rest.map(Box::new),
        };
    }
    let x = format!("{}#m", arms.len());
    let local = Expr::local(&x);
    let mut out = otherwise.unwrap_or(Expr::Fail {
        message: "no arm of the match holds".into(),
    });
    for (p, body) in arms.into_iter().rev() {
        out = match p {
            Pattern::Value(lit) => Expr::if_(op("eq", vec![local.clone(), lit]), body, out),
            Pattern::Any => body,
            Pattern::Bind(n) => Expr::let_(&n, local.clone(), body),
            Pattern::Tag(..) | Pattern::Guarded(..) => out,
        };
    }
    Expr::let_(&x, v, out)
}

fn arith_of(name: &str) -> &'static str {
    if name.ends_with("add") {
        "int.add"
    } else if name.ends_with("sub") {
        "int.sub"
    } else if name.ends_with("mul") {
        "int.mul"
    } else if name.ends_with("div") {
        "int.div_trunc"
    } else {
        "int.rem_trunc"
    }
}

/// A state variable on the left of `=`, as a checker enumerates it best.
fn left_var(x: Expr, y: Expr) -> (Expr, Expr) {
    match (&x, &y) {
        (Expr::Var { .. }, _) => (x, y),
        (_, Expr::Var { .. }) => (y, x),
        _ => (x, y),
    }
}

fn refused_int(node: &E) -> crate::program::Refused {
    crate::program::Refused {
        code: "unsupported",
        at: at(node.span()),
        message: format!("{} is not an integer a checker holds", text(node)),
    }
}

fn syntax(e: syn::Error) -> crate::program::Refused {
    crate::program::Refused {
        code: "syntax-error",
        at: at(e.span()),
        message: e.to_string(),
    }
}

impl Ty {
    fn into_elem(self) -> Option<Ty> {
        match self {
            Ty::Seq(of, _) | Ty::Set(of, _) => Some(*of),
            _ => None,
        }
    }
}
