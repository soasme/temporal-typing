//! A method's or function's body as IR statements, with Rust's meaning.

use syn::punctuated::Punctuated;
use syn::spanned::Spanned;
use syn::{BinOp, Expr as E, Pat, Token};

use crate::ir::{Arm, Expr, Stmt, Value};
use crate::lower::{Lower, Pattern, Scope};
use crate::program::{R, Ty, at, refuse, text};

/// What a body returns.
pub struct Returns {
    pub ty: Ty,
    /// `Result<T, E>`: `Ok(v)` returns `v`, and `Err(e)` refuses the step.
    pub result: bool,
}

pub struct Body<'b, 'p, 's> {
    l: &'b mut Lower<'p>,
    sc: Scope<'s>,
    /// An action's body, where a refusal means the step is not taken.
    refuses: bool,
    returns: Returns,
    wrote: bool,
}

/// A step from a value into a part of it: an element, or a tuple's field of so many.
enum Step {
    At(Expr),
    Field(usize, usize),
}

fn read_at(v: Expr, path: &[Step]) -> Expr {
    path.iter().fold(v, |v, s| match s {
        Step::At(ix) => op("seq.at", vec![v, ix.clone()]),
        Step::Field(i, _) => op("tuple.get", vec![v, Expr::int(*i as i128)]),
    })
}

/// `v` with the part at `path` replaced by `value`.
fn write_at(v: Expr, path: &[Step], value: Expr) -> Expr {
    match path.split_first() {
        None => value,
        Some((Step::At(ix), rest)) => {
            let part = write_at(op("seq.at", vec![v.clone(), ix.clone()]), rest, value);
            op("seq.set", vec![v, ix.clone(), part])
        }
        Some((Step::Field(i, n), rest)) => {
            let get = |j: usize| op("tuple.get", vec![v.clone(), Expr::int(j as i128)]);
            let items = (0..*n)
                .map(|j| {
                    if j == *i {
                        write_at(get(j), rest, value.clone())
                    } else {
                        get(j)
                    }
                })
                .collect();
            Expr::Tuple { items }
        }
    }
}

/// What a write changes: a variable, a local, or an element of either.
#[derive(Clone)]
enum Place {
    Var(String, Ty),
    Local(String, Ty),
}

impl Place {
    fn read(&self) -> Expr {
        match self {
            Place::Var(n, _) => Expr::var(n),
            Place::Local(n, _) => Expr::local(n),
        }
    }

    fn ty(&self) -> &Ty {
        match self {
            Place::Var(_, t) | Place::Local(_, t) => t,
        }
    }
}

fn op(name: &'static str, args: Vec<Expr>) -> Expr {
    Expr::op(name, args)
}

impl<'b, 'p, 's> Body<'b, 'p, 's> {
    pub fn new(l: &'b mut Lower<'p>, sc: Scope<'s>, refuses: bool, returns: Returns) -> Self {
        Body {
            l,
            sc,
            refuses,
            returns,
            wrote: false,
        }
    }

    /// The statements of a function's block, its last expression returned.
    pub fn function(mut self, b: &syn::Block) -> R<Vec<Stmt>> {
        let tail = self.returns.ty != Ty::Unit || self.returns.result;
        self.block(b, tail)
    }

    fn write(&mut self, place: &Place, value: Expr) -> Stmt {
        match place {
            Place::Var(n, _) => {
                self.wrote = true;
                Stmt::Assign {
                    var: Some(n.clone()),
                    local: None,
                    value,
                }
            }
            Place::Local(n, _) => Stmt::Assign {
                var: None,
                local: Some(n.clone()),
                value,
            },
        }
    }

    /// A block's statements; with `tail`, its last expression is returned.
    fn block(&mut self, b: &syn::Block, tail: bool) -> R<Vec<Stmt>> {
        let mark = self.sc.clone();
        let mut out = Vec::new();
        let n = b.stmts.len();
        for (i, s) in b.stmts.iter().enumerate() {
            let last = i + 1 == n;
            match s {
                syn::Stmt::Expr(e, None) if last && tail => out.extend(self.ret(e)?),
                _ => out.extend(self.stmt(s)?),
            }
        }
        self.sc = mark;
        Ok(out)
    }

    fn stmt(&mut self, s: &syn::Stmt) -> R<Vec<Stmt>> {
        match s {
            syn::Stmt::Local(l) => self.local(l),
            syn::Stmt::Expr(e, _) => self.expr_stmt(e),
            syn::Stmt::Macro(m) => self.macro_stmt(&m.mac),
            syn::Stmt::Item(i) => refuse("unsupported", i, "an item in a body is not supported"),
        }
    }

    /// A new local for the source name `name`, named apart from those in scope.
    fn declare(&mut self, name: &str, t: Ty) -> String {
        let taken = self.sc.taken();
        let mut ir = name.to_string();
        let mut i = 2;
        while taken.contains(&ir) {
            ir = format!("{name}_{i}");
            i += 1;
        }
        self.sc.local(name, &ir, t);
        ir
    }

    fn local(&mut self, l: &syn::Local) -> R<Vec<Stmt>> {
        let Some(init) = &l.init else {
            return refuse(
                "unsupported",
                l,
                "a let with no value is not supported: give it one",
            );
        };
        if init.diverge.is_some() {
            return refuse("unsupported", l, "let ... else is not supported");
        }
        let declared = match &l.pat {
            Pat::Type(pt) => Some(self.l.p.ty(&pt.ty, &self.sc.generics)?),
            _ => None,
        };
        if let Some((mut out, v, t)) = self.effect(&init.expr)? {
            out.extend(self.bind(&l.pat, v, t)?);
            return Ok(out);
        }
        let (value, t) = self.l.typed(&init.expr, &self.sc, declared.as_ref())?;
        let t = declared.unwrap_or(t);
        self.bind(&l.pat, value, t)
    }

    /// `place.pop()` and the like, as a value: the statements that change the
    /// place, and a local holding the value the change gives.
    fn effect(&mut self, e: &E) -> R<Option<(Vec<Stmt>, Expr, Ty)>> {
        let E::MethodCall(m) = e else { return Ok(None) };
        let Ok(place) = self.place(&m.receiver) else {
            return Ok(None);
        };
        let Some((given, t)) = self.given(m, &place)? else {
            return Ok(None);
        };
        let value = self.l.mutated(m, place.read(), place.ty(), &self.sc)?;
        let tmp = self.l.fresh("v");
        let out = vec![
            Stmt::Assign {
                var: None,
                local: Some(tmp.clone()),
                value: given,
            },
            self.write(&place, value),
        ];
        Ok(Some((out, Expr::local(&tmp), t)))
    }

    /// The value an `if let` or `while let` matches, with what computing it changes.
    fn scrutinee(&mut self, e: &E) -> R<(Vec<Stmt>, Expr, Ty)> {
        if let Some(x) = self.effect(e)? {
            return Ok(x);
        }
        let (v, t) = self.l.typed(e, &self.sc, None)?;
        Ok((vec![], v, t))
    }

    /// Bind a pattern of names and tuples to a value.
    fn bind(&mut self, p: &Pat, value: Expr, t: Ty) -> R<Vec<Stmt>> {
        let p = match p {
            Pat::Type(pt) => &*pt.pat,
            _ => p,
        };
        match p {
            Pat::Ident(i) if i.subpat.is_none() && i.by_ref.is_none() => {
                let ir = self.declare(&i.ident.to_string(), t);
                Ok(vec![Stmt::Assign {
                    var: None,
                    local: Some(ir),
                    value,
                }])
            }
            Pat::Wild(_) => Ok(vec![]),
            Pat::Tuple(tp) => {
                let Ty::Tuple(ts) = &t else {
                    return refuse(
                        "unsupported",
                        p,
                        "a tuple pattern of a value that is not a tuple",
                    );
                };
                if ts.len() != tp.elems.len() {
                    return refuse("unsupported", p, "the tuple has another number of fields");
                }
                // (a, b) = (x, y): each from its own expression, as Rust evaluates them
                if let Expr::Tuple { items } = &value {
                    let mut out = Vec::new();
                    let mut tmps = Vec::new();
                    for item in items {
                        let tmp = self.l.fresh("t");
                        out.push(Stmt::Assign {
                            var: None,
                            local: Some(tmp.clone()),
                            value: item.clone(),
                        });
                        tmps.push(tmp);
                    }
                    for ((q, ft), tmp) in tp.elems.iter().zip(ts).zip(tmps) {
                        out.extend(self.bind(q, Expr::local(&tmp), ft.clone())?);
                    }
                    return Ok(out);
                }
                let tmp = self.l.fresh("t");
                let mut out = vec![Stmt::Assign {
                    var: None,
                    local: Some(tmp.clone()),
                    value,
                }];
                for (i, (q, ft)) in tp.elems.iter().zip(ts).enumerate() {
                    out.extend(self.bind(
                        q,
                        op("tuple.get", vec![Expr::local(&tmp), Expr::int(i as i128)]),
                        ft.clone(),
                    )?);
                }
                Ok(out)
            }
            _ => refuse("unsupported", p, "this pattern is not supported in a let"),
        }
    }

    /// What a place is: `self.x`, or a local.
    fn place(&self, e: &E) -> R<Place> {
        match e {
            E::Paren(p) => self.place(&p.expr),
            E::Field(f) => {
                let syn::Member::Named(name) = &f.member else {
                    return refuse(
                        "unsupported",
                        f,
                        "a tuple's field is assigned with the tuple",
                    );
                };
                let E::Path(p) = &*f.base else {
                    return refuse("unsupported", f, "only the state's fields are assigned");
                };
                if !(self.sc.self_ && p.path.is_ident("self")) {
                    return refuse("unsupported", f, "only the state's fields are assigned");
                }
                let name = name.to_string();
                let spec = self.sc.spec.expect("a body with self has a spec");
                if spec.constants.contains_key(&name) {
                    return refuse("bad-write", f, format!("{name} is a constant"));
                }
                match spec.variables.get(&name) {
                    Some((t, _)) => Ok(Place::Var(name, t.clone())),
                    None => refuse(
                        "unknown-name",
                        f,
                        format!("{} declares no variable {name}", spec.name),
                    ),
                }
            }
            E::Path(p) => {
                let Some(id) = p.path.get_ident() else {
                    return refuse("unsupported", p, "this is not a place");
                };
                match self.sc.lookup_local(&id.to_string()) {
                    Some((ir, t)) => Ok(Place::Local(ir, t)),
                    None => refuse(
                        "unsupported",
                        p,
                        format!("{id} is not a local of this body"),
                    ),
                }
            }
            _ => refuse("unsupported", e, "this assignment target is not supported"),
        }
    }

    /// The value a change in place gives: `pop`'s `Option`, `insert`'s `bool`.
    fn given(&mut self, m: &syn::ExprMethodCall, place: &Place) -> R<Option<(Expr, Ty)>> {
        let name = m.method.to_string();
        let read = place.read();
        let args: Vec<&E> = m.args.iter().collect();
        Ok(match (place.ty(), name.as_str()) {
            (Ty::Seq(of, _), "pop") => {
                let empty = op("eq", vec![op("seq.len", vec![read.clone()]), Expr::int(0)]);
                Some((
                    Expr::if_(
                        empty,
                        Expr::variant("None", vec![]),
                        Expr::variant("Some", vec![op("seq.last", vec![read])]),
                    ),
                    Ty::Option(of.clone()),
                ))
            }
            (Ty::Set(of, _), "insert" | "remove") if args.len() == 1 => {
                let (x, _) = self.l.typed(args[0], &self.sc, Some(of))?;
                let has = op("set.contains", vec![read, x]);
                Some((
                    if name == "insert" {
                        Expr::negate(has)
                    } else {
                        has
                    },
                    Ty::Bool,
                ))
            }
            (Ty::Map(k, v, _), "insert" | "remove") => {
                let (x, _) = self.l.typed(args[0], &self.sc, Some(k))?;
                let found = Expr::if_(
                    op("map.has", vec![read.clone(), x.clone()]),
                    Expr::variant("Some", vec![op("map.get", vec![read, x])]),
                    Expr::variant("None", vec![]),
                );
                Some((found, Ty::Option(v.clone())))
            }
            _ => None,
        })
    }

    fn expr_stmt(&mut self, e: &E) -> R<Vec<Stmt>> {
        match e {
            E::Assign(a) => self.assign(&a.left, &a.right),
            E::Binary(b) => {
                let name = match b.op {
                    BinOp::AddAssign(_) => "int.add",
                    BinOp::SubAssign(_) => "int.sub",
                    BinOp::MulAssign(_) => "int.mul",
                    BinOp::DivAssign(_) => "int.div_trunc",
                    BinOp::RemAssign(_) => "int.rem_trunc",
                    BinOp::BitOrAssign(_) | BinOp::BitAndAssign(_) | BinOp::BitXorAssign(_) => {
                        return self.set_assign(b);
                    }
                    _ => {
                        return refuse(
                            "unsupported",
                            e,
                            "a value computed and thrown away is not supported",
                        );
                    }
                };
                let (place, path, t) = self.target(&b.left)?;
                if !t.is_int() {
                    if let (Ty::Set(..), "int.sub") = (&t, name) {
                        return self.set_assign(b);
                    }
                    return refuse(
                        "unsupported",
                        e,
                        format!("{} is supported of integers only", text(&b.op)),
                    );
                }
                let (y, _) = self.l.typed(&b.right, &self.sc, Some(&t))?;
                let x = read_at(place.read(), &path);
                let value = if name == "int.rem_trunc" {
                    op(name, vec![x, y])
                } else {
                    Expr::Op {
                        op: name,
                        args: vec![x, y],
                        range: t.range(),
                    }
                };
                Ok(vec![self.write_at(&place, &path, value)])
            }
            E::MethodCall(m) => {
                if self.l_is_state(&m.receiver) {
                    return refuse(
                        "unsupported",
                        m,
                        format!("calling {} from a body is not supported yet", m.method),
                    );
                }
                let (place, path, t) = self.target(&m.receiver)?;
                let value = self
                    .l
                    .mutated(m, read_at(place.read(), &path), &t, &self.sc)?;
                Ok(vec![self.write_at(&place, &path, value)])
            }
            E::Macro(m) => self.macro_stmt(&m.mac),
            E::If(i) => self.if_stmt(i, false),
            E::Match(m) => self.match_stmt(m, false),
            E::While(w) => {
                if w.label.is_some() {
                    return refuse("unsupported", w, "a labelled loop is not supported");
                }
                // while let p = v { b }: loop { match v { p => b, _ => break } }
                if let E::Let(l) = &*w.cond {
                    let (mut out, v, t) = self.scrutinee(&l.expr)?;
                    let (pattern, inner) = self.l.pattern(&l.pat, &t, &self.sc)?;
                    let outer = std::mem::replace(&mut self.sc, inner);
                    let body = self.block(&w.body, false);
                    self.sc = outer;
                    out.push(case_stmt(
                        v,
                        &t,
                        vec![(pattern, body?)],
                        Some(vec![Stmt::Break]),
                    ));
                    return Ok(vec![Stmt::While {
                        cond: Expr::lit(Value::Bool(true)),
                        body: out,
                        at: at(w.span()),
                    }]);
                }
                let (cond, _) = self.l.typed(&w.cond, &self.sc, Some(&Ty::Bool))?;
                let body = self.block(&w.body, false)?;
                Ok(vec![Stmt::While {
                    cond,
                    body,
                    at: at(w.span()),
                }])
            }
            E::Loop(lp) => {
                if lp.label.is_some() {
                    return refuse("unsupported", lp, "a labelled loop is not supported");
                }
                let body = self.block(&lp.body, false)?;
                Ok(vec![Stmt::While {
                    cond: Expr::lit(Value::Bool(true)),
                    body,
                    at: at(lp.span()),
                }])
            }
            E::ForLoop(f) => self.for_loop(f),
            E::Block(b) if b.label.is_none() => self.block(&b.block, false),
            E::Break(b) => {
                if b.label.is_some() || b.expr.is_some() {
                    return refuse(
                        "unsupported",
                        b,
                        "a break with a label or a value is not supported",
                    );
                }
                Ok(vec![Stmt::Break])
            }
            E::Continue(c) => {
                if c.label.is_some() {
                    return refuse("unsupported", c, "a continue with a label is not supported");
                }
                Ok(vec![Stmt::Continue])
            }
            E::Return(r) => match &r.expr {
                None => Ok(vec![Stmt::Return { value: None }]),
                Some(x) => self.returned(x),
            },
            E::Paren(p) => self.expr_stmt(&p.expr),
            E::Tuple(t) if t.elems.is_empty() => Ok(vec![]),
            _ => refuse(
                "unsupported",
                e,
                "a value computed and thrown away is not supported",
            ),
        }
    }

    fn l_is_state(&self, e: &E) -> bool {
        matches!(e, E::Path(p) if self.sc.self_ && p.path.is_ident("self"))
    }

    /// `a |= b` and the like, of sets.
    fn set_assign(&mut self, b: &syn::ExprBinary) -> R<Vec<Stmt>> {
        let place = self.place(&b.left)?;
        if !matches!(place.ty(), Ty::Set(..)) {
            return refuse(
                "unsupported",
                b,
                "a bitwise assignment is supported of sets only",
            );
        }
        let (y, _) = self
            .l
            .typed(&b.right, &self.sc, Some(&place.ty().clone()))?;
        let name = match b.op {
            BinOp::BitOrAssign(_) => "set.union",
            BinOp::BitAndAssign(_) => "set.inter",
            BinOp::BitXorAssign(_) => "set.symdiff",
            _ => "set.diff",
        };
        Ok(vec![self.write(&place, op(name, vec![place.read(), y]))])
    }

    /// A place and the path into it a write goes by, as `self.x[i].0`, and
    /// the type of what is written.
    fn target(&mut self, e: &E) -> R<(Place, Vec<Step>, Ty)> {
        match e {
            E::Paren(p) => self.target(&p.expr),
            E::Index(i) => {
                let (place, mut path, t) = self.target(&i.expr)?;
                let Ty::Seq(of, _) = t else {
                    return refuse("unsupported", i, "only a Vec's element is assigned");
                };
                let (ix, _) = self.l.typed(&i.index, &self.sc, Some(&Ty::usize()))?;
                path.push(Step::At(ix));
                Ok((place, path, *of))
            }
            E::Field(f) => match &f.member {
                syn::Member::Unnamed(n) => {
                    let (place, mut path, t) = self.target(&f.base)?;
                    let Ty::Tuple(ts) = t else {
                        return refuse("unsupported", f, "a field by number is of a tuple");
                    };
                    let i = n.index as usize;
                    let Some(ft) = ts.get(i).cloned() else {
                        return refuse("unsupported", f, "the tuple has no such field");
                    };
                    path.push(Step::Field(i, ts.len()));
                    Ok((place, path, ft))
                }
                syn::Member::Named(_) => {
                    let p = self.place(e)?;
                    let t = p.ty().clone();
                    Ok((p, vec![], t))
                }
            },
            _ => {
                let p = self.place(e)?;
                let t = p.ty().clone();
                Ok((p, vec![], t))
            }
        }
    }

    /// Write `value` at the end of `path` into `place`.
    fn write_at(&mut self, place: &Place, path: &[Step], value: Expr) -> Stmt {
        let v = write_at(place.read(), path, value);
        self.write(place, v)
    }

    fn assign(&mut self, left: &E, right: &E) -> R<Vec<Stmt>> {
        if let E::Tuple(t) = left {
            // (a, b) = (b, a): each value before any is assigned
            let E::Tuple(r) = right else {
                return refuse("unsupported", left, "a tuple is assigned from a tuple");
            };
            if t.elems.len() != r.elems.len() {
                return refuse(
                    "unsupported",
                    left,
                    "the tuples have another number of fields",
                );
            }
            let mut out = Vec::new();
            let mut writes = Vec::new();
            for (l, x) in t.elems.iter().zip(&r.elems) {
                let place = self.place(l)?;
                let (v, _) = self.l.typed(x, &self.sc, Some(&place.ty().clone()))?;
                let tmp = self.l.fresh("t");
                out.push(Stmt::Assign {
                    var: None,
                    local: Some(tmp.clone()),
                    value: v,
                });
                writes.push((place, tmp));
            }
            for (place, tmp) in writes {
                out.push(self.write(&place, Expr::local(&tmp)));
            }
            return Ok(out);
        }
        let (place, path, t) = self.target(left)?;
        let (v, _) = self.l.typed(right, &self.sc, Some(&t))?;
        Ok(vec![self.write_at(&place, &path, v)])
    }

    fn macro_stmt(&mut self, m: &syn::Macro) -> R<Vec<Stmt>> {
        let name = m
            .path
            .segments
            .last()
            .map(|s| s.ident.to_string())
            .unwrap_or_default();
        let args = || m.parse_body_with(Punctuated::<E, Token![,]>::parse_terminated);
        let here = at(m.span());
        match name.as_str() {
            "assert" | "debug_assert" => {
                let args = args().map_err(|e| refused_syntax(&e))?;
                let Some(c) = args.first() else {
                    return refuse("bad-arity", m, "assert! takes a condition");
                };
                let (cond, _) = self.l.typed(c, &self.sc, Some(&Ty::Bool))?;
                Ok(vec![Stmt::Assert { cond, at: here }])
            }
            "assert_eq" | "assert_ne" | "debug_assert_eq" | "debug_assert_ne" => {
                let args = args().map_err(|e| refused_syntax(&e))?;
                let [a, b, ..] = &args.iter().collect::<Vec<_>>()[..] else {
                    return refuse("bad-arity", m, format!("{name}! takes two values"));
                };
                let (x, t) = self.l.typed(a, &self.sc, None)?;
                let (y, _) = self.l.typed(b, &self.sc, Some(&t))?;
                let cmp = if name.ends_with("eq") { "eq" } else { "ne" };
                Ok(vec![Stmt::Assert {
                    cond: op(cmp, vec![x, y]),
                    at: here,
                }])
            }
            "panic" | "unreachable" | "todo" | "unimplemented" => {
                let message = match args().ok().and_then(|a| a.into_iter().next()) {
                    Some(E::Lit(syn::ExprLit {
                        lit: syn::Lit::Str(s),
                        ..
                    })) => s.value(),
                    _ => format!("{name}!"),
                };
                Ok(vec![Stmt::Fail { message, at: here }])
            }
            _ => refuse(
                "unsupported",
                m,
                format!("{name}! is not supported in a body"),
            ),
        }
    }

    fn if_stmt(&mut self, i: &syn::ExprIf, tail: bool) -> R<Vec<Stmt>> {
        let otherwise = match &i.else_branch {
            None => vec![],
            Some((_, e)) => match &**e {
                E::If(inner) => self.if_stmt(inner, tail)?,
                E::Block(b) => self.block(&b.block, tail)?,
                other => return refuse("unsupported", other, "an else is a block"),
            },
        };
        if let E::Let(l) = &*i.cond {
            let (mut out, v, t) = self.scrutinee(&l.expr)?;
            let (pattern, inner) = self.l.pattern(&l.pat, &t, &self.sc)?;
            let outer = std::mem::replace(&mut self.sc, inner);
            let then = self.block(&i.then_branch, tail);
            self.sc = outer;
            out.push(case_stmt(v, &t, vec![(pattern, then?)], Some(otherwise)));
            return Ok(out);
        }
        let (cond, _) = self.l.typed(&i.cond, &self.sc, Some(&Ty::Bool))?;
        let then = self.block(&i.then_branch, tail)?;
        Ok(vec![Stmt::If {
            cond,
            then,
            otherwise,
        }])
    }

    fn match_stmt(&mut self, m: &syn::ExprMatch, tail: bool) -> R<Vec<Stmt>> {
        let (v, t) = self.l.typed(&m.expr, &self.sc, None)?;
        let mut arms = Vec::new();
        for a in &m.arms {
            let (arm_pat, arm_guard) = crate::lower::split_guard(&a.pat);
            let cases: Vec<&Pat> = match arm_pat {
                Pat::Or(o) => o.cases.iter().collect(),
                p => vec![p],
            };
            for p in cases {
                let (pattern, inner) = self.l.pattern(p, &t, &self.sc)?;
                let pattern = self.l.guard(pattern, arm_guard, &inner)?;
                let outer = std::mem::replace(&mut self.sc, inner);
                let body = self.arm_body(&a.body, tail)?;
                self.sc = outer;
                arms.push((pattern, body));
            }
        }
        Ok(vec![case_stmt(v, &t, arms, None)])
    }

    fn arm_body(&mut self, e: &E, tail: bool) -> R<Vec<Stmt>> {
        match e {
            E::Block(b) if b.label.is_none() => self.block(&b.block, tail),
            _ if tail => self.ret(e),
            _ => self.expr_stmt(e),
        }
    }

    /// An expression in return position.
    fn ret(&mut self, e: &E) -> R<Vec<Stmt>> {
        match e {
            E::If(i) if i.else_branch.is_some() && !self.is_value_if(i) => self.if_stmt(i, true),
            E::Match(m) => self.match_stmt(m, true),
            E::Block(b) if b.label.is_none() => self.block(&b.block, true),
            E::Return(r) => match &r.expr {
                None => Ok(vec![Stmt::Return { value: None }]),
                Some(x) => self.returned(x),
            },
            E::Macro(m) if !m.mac.path.is_ident("vec") && !m.mac.path.is_ident("matches") => {
                self.macro_stmt(&m.mac)
            }
            _ => self.returned(e),
        }
    }

    /// Whether an `if` has values in each branch and no statements: an expression.
    fn is_value_if(&self, i: &syn::ExprIf) -> bool {
        let pure =
            |b: &syn::Block| b.stmts.len() == 1 && matches!(b.stmts[0], syn::Stmt::Expr(_, None));
        if !pure(&i.then_branch) || matches!(&*i.cond, E::Let(_)) {
            return false;
        }
        match i.else_branch.as_ref().map(|(_, e)| &**e) {
            Some(E::Block(b)) => pure(&b.block),
            Some(E::If(inner)) => self.is_value_if(inner),
            _ => false,
        }
    }

    /// `return x`, or the last expression: `Ok(v)` and `Err(e)` of an action that may refuse.
    fn returned(&mut self, x: &E) -> R<Vec<Stmt>> {
        if self.returns.result
            && let E::Call(c) = x
            && let E::Path(p) = &*c.func
            && let Some(id) = p.path.get_ident()
        {
            if id == "Err" {
                if !self.refuses {
                    return refuse(
                        "unsupported",
                        x,
                        "Err is supported in an action's body only: nothing stands for it where a function is called",
                    );
                }
                if self.wrote {
                    return refuse(
                        "unsupported",
                        x,
                        "an Err after the state is changed leaves it changed; return Err before you change it",
                    );
                }
                return Ok(vec![Stmt::Refuse { at: at(x.span()) }]);
            }
            if id == "Ok" {
                let [v] = &c.args.iter().collect::<Vec<_>>()[..] else {
                    return refuse("bad-arity", c, "Ok takes one value");
                };
                if self.returns.ty == Ty::Unit {
                    return Ok(vec![Stmt::Return { value: None }]);
                }
                let (v, _) = self.l.typed(v, &self.sc, Some(&self.returns.ty.clone()))?;
                return Ok(vec![Stmt::Return { value: Some(v) }]);
            }
        }
        if self.returns.result {
            return refuse(
                "unsupported",
                x,
                "an action that returns a Result returns Ok(...) or Err(...)",
            );
        }
        if self.returns.ty == Ty::Unit {
            return self.expr_stmt(x);
        }
        let (v, _) = self.l.typed(x, &self.sc, Some(&self.returns.ty.clone()))?;
        Ok(vec![Stmt::Return { value: Some(v) }])
    }

    fn for_loop(&mut self, f: &syn::ExprForLoop) -> R<Vec<Stmt>> {
        if f.label.is_some() {
            return refuse("unsupported", f, "a labelled loop is not supported");
        }
        let (over, elem, ordered) = self.l.iterate(&f.expr, &self.sc)?;
        if !ordered {
            return refuse(
                "unsupported",
                f,
                "a for over a set or map shows the order of its elements, which a checker does not keep; loop over a BTreeSet of integers, or a Vec",
            );
        }
        let v = self.l.fresh("v");
        let mark = self.sc.clone();
        let mut body = self.bind(&f.pat, Expr::local(&v), elem)?;
        body.extend(self.block(&f.body, false)?);
        self.sc = mark;
        Ok(vec![Stmt::For { var: v, over, body }])
    }
}

/// A `case` statement of variants, or a chain of `if`s of values.
fn case_stmt(
    v: Expr,
    t: &Ty,
    arms: Vec<(Pattern, Vec<Stmt>)>,
    otherwise: Option<Vec<Stmt>>,
) -> Stmt {
    if arms.iter().any(|(p, _)| matches!(p, Pattern::Guarded(..))) {
        return chain_stmt(v, arms, otherwise);
    }
    if matches!(t, Ty::Option(_) | Ty::Enum(_)) {
        let mut out: Vec<Arm<Vec<Stmt>>> = Vec::new();
        let mut rest = otherwise;
        for (p, body) in arms {
            match p {
                Pattern::Tag(tag, binds) => {
                    if !out.iter().any(|a| a.tag == tag) {
                        out.push(Arm { tag, binds, body });
                    }
                }
                Pattern::Any => {
                    rest = Some(body);
                    break;
                }
                Pattern::Bind(n) => {
                    let mut b = vec![Stmt::Assign {
                        var: None,
                        local: Some(n),
                        value: v.clone(),
                    }];
                    b.extend(body);
                    rest = Some(b);
                    break;
                }
                Pattern::Value(_) | Pattern::Guarded(..) => {}
            }
        }
        return Stmt::Case {
            of: v,
            arms: out,
            otherwise: rest,
        };
    }
    let mut out = otherwise.unwrap_or_else(|| {
        vec![Stmt::Fail {
            message: "no arm of the match holds".into(),
            at: (0, 0, 0),
        }]
    });
    for (p, body) in arms.into_iter().rev() {
        out = match p {
            Pattern::Value(lit) => vec![Stmt::If {
                cond: op("eq", vec![v.clone(), lit]),
                then: body,
                otherwise: out,
            }],
            Pattern::Any => body,
            Pattern::Bind(n) => {
                let mut b = vec![Stmt::Assign {
                    var: None,
                    local: Some(n),
                    value: v.clone(),
                }];
                b.extend(body);
                b
            }
            Pattern::Tag(..) | Pattern::Guarded(..) => out,
        };
    }
    Stmt::If {
        cond: Expr::lit(Value::Bool(true)),
        then: out,
        otherwise: vec![],
    }
}

fn refused_syntax(e: &syn::Error) -> crate::program::Refused {
    crate::program::Refused {
        code: "syntax-error",
        at: at(e.span()),
        message: e.to_string(),
    }
}

/// A match some of whose arms are guarded: each arm tried in turn, an arm
/// that does not hold falling through to the next.
fn chain_stmt(v: Expr, arms: Vec<(Pattern, Vec<Stmt>)>, otherwise: Option<Vec<Stmt>>) -> Stmt {
    let x = format!("{}#g", arms.len());
    let local = Expr::local(&x);
    let mut out = otherwise.unwrap_or_else(|| {
        vec![Stmt::Fail {
            message: "no arm of the match holds".into(),
            at: (0, 0, 0),
        }]
    });
    for (p, body) in arms.into_iter().rev() {
        out = try_arm(&local, p, body, out);
    }
    let mut then = vec![Stmt::Assign {
        var: None,
        local: Some(x),
        value: v,
    }];
    then.extend(out);
    Stmt::If {
        cond: Expr::lit(Value::Bool(true)),
        then,
        otherwise: vec![],
    }
}

fn try_arm(v: &Expr, p: Pattern, then: Vec<Stmt>, otherwise: Vec<Stmt>) -> Vec<Stmt> {
    match p {
        Pattern::Any => then,
        Pattern::Bind(n) => {
            let mut out = vec![Stmt::Assign {
                var: None,
                local: Some(n),
                value: v.clone(),
            }];
            out.extend(then);
            out
        }
        Pattern::Value(lit) => vec![Stmt::If {
            cond: op("eq", vec![v.clone(), lit]),
            then,
            otherwise,
        }],
        Pattern::Tag(tag, binds) => vec![Stmt::Case {
            of: v.clone(),
            arms: vec![Arm {
                tag,
                binds,
                body: then,
            }],
            otherwise: Some(otherwise),
        }],
        Pattern::Guarded(p, cond) => {
            let then = vec![Stmt::If {
                cond,
                then,
                otherwise: otherwise.clone(),
            }];
            try_arm(v, *p, then, otherwise)
        }
    }
}
