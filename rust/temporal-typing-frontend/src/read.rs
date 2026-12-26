//! Specifications, contracts and models, read from a program into a document.

use std::collections::{BTreeMap, BTreeSet};

use syn::punctuated::Punctuated;
use syn::spanned::Spanned;
use syn::visit_mut::VisitMut;
use syn::{Expr as E, Pat, Token};

use crate::body::{Body, Returns};
use crate::ir::{self, Expr, Pred, Stmt, Value};
use crate::lower::{Functions, Lower, Scope, Shape};
use crate::program::{
    Item, Program, R, Refused, Ty, at, derives_spec, find_attr, has_attr, in_file, refuse,
    strip_ref, text,
};

const KINDS: &[(&str, &str)] = &[
    ("assume", "assume"),
    ("init", "init"),
    ("invariant", "invariant"),
    ("action_invariant", "action_invariant"),
    ("property", "property"),
    ("fairness", "fairness"),
];

/// The level each place allows: 0 constant, 1 state, 2 action, 3 temporal (semantics.md §2).
fn allowed(clause: &str) -> u8 {
    match clause {
        "assume" => 0,
        "init" | "invariant" | "requires" | "where" | "state_constraint" => 1,
        "action_invariant" | "action" | "ensures" | "action_constraint" => 2,
        _ => 3,
    }
}

pub struct Reader<'p> {
    p: &'p Program,
    diagnostics: Vec<(ir::Diagnostic, Option<String>)>,
    specs: Vec<ir::Spec>,
    /// Each spec struct read: its index in `specs`, or none where it was refused.
    read_specs: BTreeMap<String, Option<usize>>,
    shapes: BTreeMap<String, Shape>,
    functions: Vec<ir::Function>,
    read_functions: BTreeMap<String, Option<(String, Vec<Ty>, Ty)>>,
    /// The units each unit reads.
    deps: BTreeMap<String, BTreeSet<String>>,
    current: Option<String>,
}

impl Functions for Reader<'_> {
    fn function(&mut self, name: &str, node: &dyn Spanned) -> R<Option<(String, Vec<Ty>, Ty)>> {
        let Some(f) = self.p.function(name) else {
            return Ok(None);
        };
        let qualname = format!("{}.{name}", f.module);
        self.depend(&qualname);
        if let Some(known) = self.read_functions.get(name) {
            return match known {
                Some(k) => Ok(Some(k.clone())),
                None => refuse(
                    "unsupported",
                    &node.span(),
                    format!("{name} could not be read, or calls itself"),
                ),
            };
        }
        self.read_functions.insert(name.to_string(), None);
        let outer = self.current.replace(qualname.clone());
        let read = in_file(f.file, || self.read_function(f, &qualname));
        self.current = outer;
        match read {
            Ok(func) => {
                let sig = (qualname.clone(), func.1.clone(), func.2.clone());
                self.functions.push(func.0);
                self.read_functions
                    .insert(name.to_string(), Some(sig.clone()));
                Ok(Some(sig))
            }
            Err(e) => {
                self.diagnostics.push(diag(e, &qualname));
                Ok(Some((qualname, vec![], Ty::Unit)))
            }
        }
    }
}

fn diag(e: Refused, unit: &str) -> (ir::Diagnostic, Option<String>) {
    let severity = if [
        "unannotated-mutator",
        "unused-domain",
        "symmetry-dropped",
        "no-init",
    ]
    .contains(&e.code)
    {
        "warning"
    } else {
        "error"
    };
    (
        ir::Diagnostic {
            code: e.code,
            severity,
            at: e.at,
            message: e.message,
        },
        Some(unit.to_string()),
    )
}

/// The closure of an attribute's single argument, or a clause's.
fn closure(e: &E) -> R<&syn::ExprClosure> {
    match e {
        E::Closure(c) => Ok(c),
        _ => refuse("bad-clause", e, "a predicate is a closure, as |s| ..."),
    }
}

fn param_name(p: &Pat) -> Option<String> {
    match p {
        Pat::Ident(i) => Some(i.ident.to_string()),
        Pat::Type(t) => param_name(&t.pat),
        Pat::Wild(_) => Some("_".into()),
        _ => None,
    }
}

/// A predicate's parameter, by name: `_amount` is `amount`.
fn bare(name: &str) -> &str {
    name.strip_prefix('_').unwrap_or(name)
}

impl<'p> Reader<'p> {
    pub fn new(p: &'p Program) -> Self {
        Reader {
            p,
            diagnostics: p.diagnostics.clone(),
            specs: vec![],
            read_specs: BTreeMap::new(),
            shapes: BTreeMap::new(),
            functions: vec![],
            read_functions: BTreeMap::new(),
            deps: BTreeMap::new(),
            current: None,
        }
    }

    fn depend(&mut self, on: &str) {
        if let Some(c) = &self.current
            && c != on
        {
            self.deps
                .entry(c.clone())
                .or_default()
                .insert(on.to_string());
        }
    }

    fn add(&mut self, unit: &str, code: &'static str, at: ir::At, message: String) {
        let d = diag(Refused { code, at, message }, unit);
        if !self.diagnostics.contains(&d) {
            self.diagnostics.push(d);
        }
    }

    pub fn read(mut self) -> ir::Document {
        let p = self.p;
        for (name, s) in p.structs.iter() {
            if derives_spec(&s.item) {
                in_file(s.file, || self.spec(name));
            }
        }
        for f in &p.fns {
            if has_attr(&f.item.attrs, "contract") {
                let _ = self.function(&f.item.sig.ident.to_string(), &f.item.sig.ident);
            }
        }
        let mut models = Vec::new();
        for f in &p.fns {
            if model_type(&f.item.sig.output).is_some() {
                models.push(self.model(f));
            }
        }
        for m in &mut models {
            let units = self.closure(&m.name, m.spec.as_deref().or(m.contract.as_deref()));
            let mut files: BTreeSet<usize> = BTreeSet::from([m.at.0]);
            files.extend(
                self.specs
                    .iter()
                    .filter(|s| units.contains(&s.qualname))
                    .map(|s| s.at.0),
            );
            files.extend(
                self.functions
                    .iter()
                    .filter(|f| units.contains(&f.qualname))
                    .map(|f| f.at.0),
            );
            m.diagnostics = self
                .diagnostics
                .iter()
                .enumerate()
                .filter(|(_, (d, u))| match u {
                    None => files.contains(&d.at.0),
                    Some(u) => units.contains(u),
                })
                .map(|(i, _)| i)
                .collect();
        }
        ir::Document {
            temporal_ir: ir::VERSION,
            language: "rust",
            files: p.files.clone(),
            specs: self.specs,
            functions: self.functions,
            models,
            diagnostics: self.diagnostics.into_iter().map(|(d, _)| d).collect(),
        }
    }

    fn closure(&self, model: &str, unit: Option<&str>) -> BTreeSet<String> {
        let mut out = BTreeSet::from([format!("model:{model}")]);
        let mut todo: Vec<String> = unit.into_iter().map(str::to_string).collect();
        while let Some(u) = todo.pop() {
            if out.insert(u.clone()) {
                todo.extend(self.deps.get(&u).into_iter().flatten().cloned());
            }
        }
        out
    }

    // -----------------------------------------------------------------------
    // Specifications
    // -----------------------------------------------------------------------

    fn qualname(&self, name: &str) -> String {
        match self.p.structs.get(name) {
            Some(s) => format!("{}.{name}", s.module),
            None => name.to_string(),
        }
    }

    /// The impls under `#[spec]` of a struct.
    /// Those in the struct's file, if any are: each file may be a crate of its own.
    fn spec_impls(&self, name: &str) -> Vec<&'p Item<syn::ItemImpl>> {
        let all: Vec<_> = self
            .p
            .impls
            .iter()
            .filter(|i| {
                has_attr(&i.item.attrs, "spec")
                    && matches!(&*i.item.self_ty, syn::Type::Path(tp) if tp.path.segments.last().is_some_and(|s| s.ident == name))
            })
            .collect();
        let file = self.p.structs.get(name).map(|s| s.file);
        let here: Vec<_> = all
            .iter()
            .copied()
            .filter(|i| Some(i.file) == file)
            .collect();
        if here.is_empty() { all } else { here }
    }

    /// The specification a struct declares, read once.
    fn spec(&mut self, name: &str) -> Option<usize> {
        let qualname = self.qualname(name);
        if let Some(i) = self.read_specs.get(&qualname) {
            return *i;
        }
        self.read_specs.insert(qualname.clone(), None);
        let outer = self.current.replace(qualname.clone());
        let s = &self.p.structs[name];
        let read = in_file(s.file, || self.read_spec(name, &qualname));
        self.current = outer;
        match read {
            Ok(spec) => {
                self.specs.push(spec);
                let i = self.specs.len() - 1;
                self.read_specs.insert(qualname.clone(), Some(i));
                Some(i)
            }
            Err(e) => {
                self.diagnostics.push(diag(e, &qualname));
                None
            }
        }
    }

    fn shape(&mut self, name: &str) -> R<Shape> {
        let key = self.qualname(name);
        if let Some(s) = self.shapes.get(&key) {
            return Ok(s.clone());
        }
        let s = &self.p.structs[name];
        let generics: Vec<String> = s
            .item
            .generics
            .type_params()
            .map(|t| t.ident.to_string())
            .collect();
        let mut shape = Shape {
            name: name.to_string(),
            generics: generics.clone(),
            ..Default::default()
        };
        in_file(s.file, || -> R<()> {
            for f in &s.item.fields {
                let Some(id) = &f.ident else { continue };
                let roles: Vec<&str> = ["state", "constant", "ghost"]
                    .into_iter()
                    .filter(|r| has_attr(&f.attrs, r))
                    .collect();
                match roles[..] {
                    [] => {}
                    [role] => {
                        let t = self.p.ty(&f.ty, &generics)?;
                        if role == "constant" {
                            shape.constants.insert(id.to_string(), t);
                        } else {
                            shape.variables.insert(id.to_string(), (t, role == "ghost"));
                        }
                    }
                    _ => {
                        return refuse(
                            "role-conflict",
                            id,
                            format!("{id} has two roles: {}", roles.join(", ")),
                        );
                    }
                }
            }
            Ok(())
        })?;
        for imp in self.spec_impls(name) {
            in_file(imp.file, || -> R<()> {
                for item in &imp.item.items {
                    let Some((attrs, sig)) = method_of(item) else {
                        continue;
                    };
                    let params = sig_params(&sig, &generics, self.p)?;
                    if has_attr(&attrs, "pure") {
                        let ret = match &sig.output {
                            syn::ReturnType::Type(_, t) => self.p.ty(t, &generics)?,
                            syn::ReturnType::Default => Ty::Unit,
                        };
                        shape.operators.insert(sig.ident.to_string(), (params, ret));
                    } else if has_attr(&attrs, "action") {
                        shape.actions.insert(sig.ident.to_string(), params);
                    }
                }
                Ok(())
            })?;
        }
        self.shapes.insert(key, shape.clone());
        Ok(shape)
    }

    fn read_spec(&mut self, name: &str, qualname: &str) -> R<ir::Spec> {
        let s = &self.p.structs[name];
        let shape = self.shape(name)?;
        let mut spec = ir::Spec {
            name: name.to_string(),
            qualname: qualname.to_string(),
            at: at(s.item.ident.span()),
            constants: vec![],
            variables: vec![],
            init: vec![],
            clauses: vec![],
            operators: vec![],
            actions: vec![],
            refinements: vec![],
        };
        for f in &s.item.fields {
            let Some(id) = &f.ident else { continue };
            let n = id.to_string();
            let (ty, ghost, constant) = match (shape.constants.get(&n), shape.variables.get(&n)) {
                (Some(t), _) => (t.clone(), false, true),
                (_, Some((t, g))) => (t.clone(), *g, false),
                _ => continue,
            };
            let field = ir::Field {
                name: n,
                ty: ty.ir(self.p),
                ghost,
                wheres: self.wheres(&f.ty, &ty, &shape)?,
                at: at(id.span()),
            };
            if constant {
                spec.constants.push(field)
            } else {
                spec.variables.push(field)
            }
        }
        let impls = self.spec_impls(name);
        if impls.is_empty() {
            return refuse(
                "no-actions",
                &s.item.ident,
                format!("{name} derives Spec but no impl of it is under #[spec]"),
            );
        }
        let mut names = BTreeSet::new();
        for imp in impls {
            in_file(imp.file, || {
                self.read_impl(imp, &shape, &mut spec, &mut names)
            })?;
        }
        // a variable no init clause mentions has no initial value
        for v in &spec.variables {
            if !spec.init.iter().any(|p| mentions(&p.expr, &v.name)) {
                self.add(
                    qualname,
                    "no-init",
                    v.at,
                    format!("{} has no initial value: give it in an init clause", v.name),
                );
            }
        }
        Ok(spec)
    }

    fn read_impl(
        &mut self,
        imp: &Item<syn::ItemImpl>,
        shape: &Shape,
        spec: &mut ir::Spec,
        names: &mut BTreeSet<String>,
    ) -> R<()> {
        let attr = find_attr(&imp.item.attrs, "spec").expect("a spec impl");
        let clauses = match &attr.meta {
            syn::Meta::List(_) => attr
                .parse_args_with(Punctuated::<E, Token![,]>::parse_terminated)
                .map_err(syntax)?,
            _ => Punctuated::new(),
        };
        for c in &clauses {
            let E::Assign(a) = c else {
                return refuse("bad-clause", c, "a clause is name = kind(|s| ...)");
            };
            let name = text(&a.left);
            let E::Call(call) = &*a.right else {
                return refuse("bad-clause", &a.right, "a clause is name = kind(|s| ...)");
            };
            let kind = text(&call.func);
            let Some((_, kind)) = KINDS.iter().find(|(k, _)| *k == kind) else {
                return refuse("bad-clause", &call.func, format!("{kind} is no clause"));
            };
            if !names.insert(name.clone()) {
                return refuse(
                    "duplicate-clause",
                    &a.left,
                    format!("two clauses are named {name}"),
                );
            }
            let [arg] = &call.args.iter().collect::<Vec<_>>()[..] else {
                return refuse("bad-clause", call, format!("{kind} takes one closure"));
            };
            let pred = self.pred(closure(arg)?, Some(shape), kind, &[], None, false)?;
            if *kind == "init" {
                spec.init.push(pred);
            } else {
                spec.clauses.push(ir::Clause { kind, name, pred });
            }
        }
        for item in &imp.item.items {
            let Some((attrs, sig)) = method_of(item) else {
                continue;
            };
            let block = match item {
                syn::ImplItem::Fn(f) => Some(&f.block),
                _ => None,
            };
            let name = sig.ident.to_string();
            if !has_attr(&attrs, "action") {
                for a in ["requires", "ensures", "modifies"] {
                    if let Some(x) = find_attr(&attrs, a) {
                        return refuse(
                            "misplaced-clause",
                            x,
                            format!("#[{a}] belongs on an action"),
                        );
                    }
                }
            }
            if has_attr(&attrs, "pure") {
                let (params, ret) = shape.operators[&name].clone();
                let Some(block) = block else {
                    return refuse(
                        "no-transition",
                        &sig.ident,
                        format!("the operator {name} has no body"),
                    );
                };
                let sc = self.body_scope(shape, &params);
                let mut l = Lower::new(self.p, self);
                let body = Body::new(
                    &mut l,
                    sc,
                    false,
                    Returns {
                        ty: ret.clone(),
                        result: false,
                    },
                )
                .function(block)?;
                spec.operators.push(ir::Operator {
                    name,
                    params: params
                        .iter()
                        .map(|(n, t)| ir::Param {
                            name: n.clone(),
                            ty: t.ir(self.p),
                            wheres: vec![],
                        })
                        .collect(),
                    returns: ret.ir(self.p),
                    body,
                    at: at(sig.ident.span()),
                });
            } else if has_attr(&attrs, "refines") {
                let Some(block) = block else {
                    return refuse("bad-clause", &sig.ident, "a refinement has a body");
                };
                spec.refinements.push(self.refinement(&sig, block, shape)?);
            } else if has_attr(&attrs, "action") {
                spec.actions.push(self.action(&attrs, &sig, block, shape)?);
            } else {
                for a in ["requires", "ensures", "modifies"] {
                    if let Some(x) = find_attr(&attrs, a) {
                        return refuse(
                            "misplaced-clause",
                            x,
                            format!("#[{a}] belongs on an action"),
                        );
                    }
                }
                let mutates = matches!(sig.inputs.first(), Some(syn::FnArg::Receiver(r))
                    if r.mutability.is_some() || matches!(r.kind, syn::ReceiverKind::Reference(_, _, Some(_))));
                let public = matches!(item, syn::ImplItem::Fn(f) if matches!(f.vis, syn::Visibility::Public(_)));
                if mutates && public {
                    self.add(
                        &spec.qualname.clone(),
                        "unannotated-mutator",
                        at(sig.ident.span()),
                        format!(
                            "{name} changes the state but is no action: a checker does not check it"
                        ),
                    );
                }
            }
        }
        Ok(())
    }

    fn body_scope<'s>(&self, shape: &'s Shape, params: &[(String, Ty)]) -> Scope<'s> {
        let mut sc = Scope::new(Some(shape));
        sc.self_ = true;
        for (n, t) in params {
            sc.param(n, n, t.clone());
        }
        sc
    }

    fn action(
        &mut self,
        attrs: &[syn::Attribute],
        sig: &syn::Signature,
        block: Option<&syn::Block>,
        shape: &Shape,
    ) -> R<ir::Action> {
        let name = sig.ident.to_string();
        let params = shape.actions[&name].clone();
        let (returns, result) = match &sig.output {
            syn::ReturnType::Default => (Ty::Unit, false),
            syn::ReturnType::Type(_, t) => match self.p.ty(t, &shape.generics)? {
                Ty::Result(ok) => (*ok, true),
                t => (t, false),
            },
        };
        let bound: Vec<(String, String, Ty)> = params
            .iter()
            .map(|(n, t)| (n.clone(), n.clone(), t.clone()))
            .collect();
        let mut pred = None;
        let mut requires = Vec::new();
        let mut ensures = Vec::new();
        let mut modifies = None;
        for a in attrs {
            let kind = a
                .path()
                .segments
                .last()
                .map(|s| s.ident.to_string())
                .unwrap_or_default();
            match kind.as_str() {
                "action" if matches!(a.meta, syn::Meta::List(_)) => {
                    let c: syn::ExprClosure = a.parse_args().map_err(syntax)?;
                    pred = Some(self.pred(&c, Some(shape), "action", &bound, None, false)?);
                }
                "requires" => {
                    let c: syn::ExprClosure = a.parse_args().map_err(syntax)?;
                    requires.push(self.pred(&c, Some(shape), "requires", &bound, None, false)?);
                }
                "ensures" => {
                    let c: syn::ExprClosure = a.parse_args().map_err(syntax)?;
                    ensures.push(self.pred(
                        &c,
                        Some(shape),
                        "ensures",
                        &bound,
                        Some(&returns),
                        false,
                    )?);
                }
                "modifies" => {
                    if modifies.is_some() {
                        return refuse(
                            "duplicate-clause",
                            a,
                            format!("{name} has two #[modifies]"),
                        );
                    }
                    let ids = a
                        .parse_args_with(Punctuated::<syn::Ident, Token![,]>::parse_terminated)
                        .map_err(syntax)?;
                    let mut out = Vec::new();
                    for id in ids {
                        let v = id.to_string();
                        if shape.constants.contains_key(&v) {
                            return refuse("bad-write", &id, format!("{v} is a constant"));
                        }
                        if !shape.variables.contains_key(&v) {
                            return refuse(
                                "unknown-name",
                                &id,
                                format!("{} declares no variable {v}", shape.name),
                            );
                        }
                        if out.contains(&v) {
                            return refuse(
                                "duplicate-clause",
                                &id,
                                format!("#[modifies] names {v} twice"),
                            );
                        }
                        out.push(v);
                    }
                    modifies = Some(out);
                }
                _ => {}
            }
        }
        let body = match block {
            Some(b) => {
                let sc = self.body_scope(shape, &params);
                let mut l = Lower::new(self.p, self);
                Some(
                    Body::new(
                        &mut l,
                        sc,
                        true,
                        Returns {
                            ty: returns.clone(),
                            result,
                        },
                    )
                    .function(b)?,
                )
            }
            None => None,
        };
        if body.is_none() && pred.is_none() {
            return refuse(
                "no-transition",
                &sig.ident,
                format!("{name} has neither a body nor a predicate"),
            );
        }
        let mut ir_params = Vec::new();
        for (i, (n, t)) in params.iter().enumerate() {
            let written = sig_param_types(sig)
                .into_iter()
                .nth(i)
                .expect("a parameter's type");
            ir_params.push(ir::Param {
                name: n.clone(),
                ty: t.ir(self.p),
                wheres: self.wheres(&written, t, shape)?,
            });
        }
        let return_wheres = match &sig.output {
            syn::ReturnType::Type(_, t) => self.wheres(t, &returns, shape)?,
            syn::ReturnType::Default => vec![],
        };
        let frame = frame(modifies, body.as_deref(), pred.as_ref(), shape);
        Ok(ir::Action {
            name,
            params: ir_params,
            returns: returns.ir(self.p),
            return_wheres,
            requires,
            pred,
            ensures,
            frame,
            body,
            at: at(sig.ident.span()),
        })
    }

    /// A predicate: a closure whose first parameter is the state, unless it is
    /// `stateless`, and whose others bind `params` and `result` by name.
    fn pred(
        &mut self,
        c: &syn::ExprClosure,
        shape: Option<&Shape>,
        clause: &str,
        params: &[(String, String, Ty)],
        result: Option<&Ty>,
        stateless: bool,
    ) -> R<Pred> {
        let mut sc = Scope::new(shape);
        let mut inputs = c.inputs.iter();
        if !stateless {
            match inputs.next().and_then(param_name) {
                Some(s) => sc.state = Some(s),
                None => {
                    return refuse(
                        "bad-binding",
                        c,
                        "a predicate's first parameter is the state",
                    );
                }
            }
        }
        for p in inputs {
            let Some(n) = param_name(p) else {
                return refuse("bad-binding", p, "a predicate's parameter is a name");
            };
            if let Some(r) = result.filter(|_| bare(&n) == "result") {
                sc.result(&n, r.clone());
                continue;
            }
            match params.iter().find(|(src, _, _)| bare(src) == bare(&n)) {
                Some((_, ir, t)) => sc.param(&n, ir, t.clone()),
                None => return refuse("bad-binding", p, format!("{n} names no parameter")),
            }
        }
        let mut l = Lower::new(self.p, self);
        let (expr, t) = l.typed(&c.body, &sc, Some(&Ty::Bool))?;
        if t != Ty::Bool {
            return refuse("bad-clause", &c.body, "a predicate is a bool");
        }
        let (level, what) = level_of(&expr);
        if level > allowed(clause) {
            return refuse(
                "level-error",
                c,
                format!("{what} is above the level of {}", clause_name(clause)),
            );
        }
        if clause != "fairness" && contains_fair(&expr) {
            return refuse(
                "misplaced-clause",
                c,
                "weak_fairness and strong_fairness belong in a fairness clause",
            );
        }
        Ok(Pred {
            expr,
            at: at(c.span()),
        })
    }

    /// The `such_that` predicates of a type as written.
    fn wheres(&mut self, written: &syn::Type, t: &Ty, shape: &Shape) -> R<Vec<ir::Where>> {
        let mut out = Vec::new();
        // of Option<Positive>, the predicate holds of what Some holds
        let (inner, optional) = match (strip_ref(written), t) {
            (syn::Type::Path(p), Ty::Option(of))
                if p.path.segments.last().is_some_and(|s| s.ident == "Option") =>
            {
                let arg = match &p.path.segments.last().expect("a segment").arguments {
                    syn::PathArguments::AngleBracketed(a) => a.args.iter().find_map(|x| match x {
                        syn::GenericArgument::Type(t) => Some(t.clone()),
                        _ => None,
                    }),
                    _ => None,
                };
                match arg {
                    Some(a) => (a, Some((**of).clone())),
                    None => return Ok(out),
                }
            }
            _ => (written.clone(), None),
        };
        for (file, c) in self.p.wheres_of(&inner) {
            let w = in_file(file, || -> R<ir::Where> {
                let [x] = &c.inputs.iter().collect::<Vec<_>>()[..] else {
                    return refuse("bad-clause", &c, "a such_that predicate takes one value");
                };
                let Some(bind) = param_name(x) else {
                    return refuse(
                        "bad-clause",
                        x,
                        "a such_that predicate's parameter is a name",
                    );
                };
                let mut sc = Scope::new(Some(shape));
                sc.generics = shape.generics.clone();
                let of = optional.clone().unwrap_or_else(|| t.clone());
                sc.local(&bind, &bind, of);
                let mut l = Lower::new(self.p, self);
                let (expr, _) = l.typed(&c.body, &sc, Some(&Ty::Bool))?;
                let (level, what) = level_of(&expr);
                if level > 1 {
                    return refuse(
                        "level-error",
                        &c,
                        format!("{what} is above the level of a such_that"),
                    );
                }
                let expr = match optional {
                    Some(_) => {
                        let x = format!("{bind}#some");
                        Expr::Case {
                            of: Box::new(Expr::local(&bind)),
                            arms: vec![ir::Arm {
                                tag: "Some".into(),
                                binds: vec![x.clone()],
                                body: Expr::let_(&bind, Expr::local(&x), expr),
                            }],
                            otherwise: Some(Box::new(Expr::lit(Value::Bool(true)))),
                        }
                    }
                    None => expr,
                };
                Ok(ir::Where {
                    bind,
                    expr,
                    at: at(c.span()),
                })
            })?;
            out.push(w);
        }
        Ok(out)
    }

    fn refinement(
        &mut self,
        sig: &syn::Signature,
        block: &syn::Block,
        shape: &Shape,
    ) -> R<ir::Refinement> {
        let syn::ReturnType::Type(_, ret) = &sig.output else {
            return refuse(
                "bad-clause",
                &sig.ident,
                "a refinement returns the specification it refines",
            );
        };
        let syn::Type::Path(tp) = strip_ref(ret) else {
            return refuse("bad-clause", ret, "a refinement returns a specification");
        };
        let target = tp
            .path
            .segments
            .last()
            .expect("a segment")
            .ident
            .to_string();
        if !self
            .p
            .structs
            .get(&target)
            .is_some_and(|s| derives_spec(&s.item))
        {
            return refuse(
                "unresolved-import",
                ret,
                format!("{target} is no specification read from source"),
            );
        }
        let qualname = self.qualname(&target);
        self.depend(&qualname);
        let abs = self.shape(&target)?;
        let Some(syn::Stmt::Expr(E::Struct(lit), None)) =
            block.stmts.last().filter(|_| block.stmts.len() == 1)
        else {
            return refuse(
                "bad-clause",
                block,
                format!("a refinement's body is {target} {{ field: value, ... }}"),
            );
        };
        let mut sc = Scope::new(Some(shape));
        sc.self_ = true;
        let mut mapping = Vec::new();
        for f in &lit.fields {
            let syn::Member::Named(n) = &f.member else {
                return refuse("bad-clause", f, "a mapping is name: value");
            };
            let n = n.to_string();
            let want = abs
                .variables
                .get(&n)
                .map(|(t, _)| t.clone())
                .or_else(|| abs.constants.get(&n).cloned());
            if want.is_none() {
                return refuse("unknown-name", f, format!("{target} declares no {n}"));
            }
            let mut l = Lower::new(self.p, self);
            let (e, _) = l.typed(&f.expr, &sc, want.as_ref())?;
            mapping.push((n, e));
        }
        Ok(ir::Refinement {
            name: sig.ident.to_string(),
            target: qualname,
            mapping,
            at: at(sig.ident.span()),
        })
    }

    // -----------------------------------------------------------------------
    // Functions and contracts
    // -----------------------------------------------------------------------

    fn read_function(
        &mut self,
        f: &Item<syn::ItemFn>,
        qualname: &str,
    ) -> R<(ir::Function, Vec<Ty>, Ty)> {
        let sig = &f.item.sig;
        let generics: Vec<String> = sig
            .generics
            .type_params()
            .map(|t| t.ident.to_string())
            .collect();
        let params = sig_params(sig, &generics, self.p)?;
        let ret = match &sig.output {
            syn::ReturnType::Default => Ty::Unit,
            syn::ReturnType::Type(_, t) => self.p.ty(t, &generics)?,
        };
        let shape = Shape {
            generics: generics.clone(),
            ..Default::default()
        };
        let bound: Vec<(String, String, Ty)> = params
            .iter()
            .map(|(n, t)| (n.clone(), n.clone(), t.clone()))
            .collect();
        let mut requires = Vec::new();
        let mut ensures = Vec::new();
        if let Some(a) = find_attr(&f.item.attrs, "contract") {
            let clauses = a
                .parse_args_with(Punctuated::<E, Token![,]>::parse_terminated)
                .map_err(syntax)?;
            for c in &clauses {
                let E::Assign(x) = c else {
                    return refuse(
                        "bad-clause",
                        c,
                        "a contract's clause is requires = |...| ... or ensures = |...| ...",
                    );
                };
                let kind = text(&x.left);
                let cl = closure(&x.right)?;
                match kind.as_str() {
                    "requires" => requires.push(self.pred(
                        cl,
                        Some(&shape),
                        "requires",
                        &bound,
                        None,
                        true,
                    )?),
                    "ensures" => ensures.push(self.pred(
                        cl,
                        Some(&shape),
                        "ensures",
                        &bound,
                        Some(&ret),
                        true,
                    )?),
                    _ => {
                        return refuse(
                            "bad-clause",
                            &x.left,
                            "a contract's clause is requires or ensures",
                        );
                    }
                }
            }
        }
        let mut sc = Scope::new(Some(&shape));
        sc.generics = generics.clone();
        for (n, t) in &params {
            sc.param(n, n, t.clone());
        }
        let mut l = Lower::new(self.p, self);
        let body = Body::new(
            &mut l,
            sc,
            false,
            Returns {
                ty: ret.clone(),
                result: false,
            },
        )
        .function(&f.item.block)?;
        let mut ir_params = Vec::new();
        for ((n, t), written) in params.iter().zip(sig_param_types(sig)) {
            ir_params.push(ir::Param {
                name: n.clone(),
                ty: t.ir(self.p),
                wheres: self.wheres(&written, t, &shape)?,
            });
        }
        let return_wheres = match &sig.output {
            syn::ReturnType::Type(_, t) => self.wheres(t, &ret, &shape)?,
            syn::ReturnType::Default => vec![],
        };
        let func = ir::Function {
            name: sig.ident.to_string(),
            qualname: qualname.to_string(),
            params: ir_params,
            returns: ret.ir(self.p),
            return_wheres,
            requires,
            ensures,
            body,
            at: at(sig.ident.span()),
        };
        Ok((func, params.into_iter().map(|(_, t)| t).collect(), ret))
    }

    // -----------------------------------------------------------------------
    // Models
    // -----------------------------------------------------------------------

    fn model(&mut self, f: &Item<syn::ItemFn>) -> ir::Model {
        let name = f.item.sig.ident.to_string();
        let mut m = in_file(f.file, || ir::Model {
            name: name.clone(),
            at: at(f.item.sig.ident.span()),
            spec: None,
            contract: None,
            constants: vec![],
            domains: vec![],
            actions: vec![],
            invariants: vec![],
            properties: vec![],
            symmetry: vec![],
            state_constraint: None,
            action_constraint: None,
            check_deadlock: true,
            diagnostics: vec![],
        });
        let unit = format!("model:{name}");
        let outer = self.current.replace(unit.clone());
        if let Err(e) = in_file(f.file, || self.read_model(f, &mut m)) {
            self.diagnostics.push(diag(e, &unit));
        }
        self.current = outer;
        m
    }

    fn read_model(&mut self, f: &Item<syn::ItemFn>, m: &mut ir::Model) -> R<()> {
        let unit = format!("model:{}", m.name);
        // the lets of the body, then its chain of calls
        let mut lets: BTreeMap<String, E> = BTreeMap::new();
        let mut tail = None;
        for s in &f.item.block.stmts {
            match s {
                syn::Stmt::Local(l) => {
                    let (Some(n), Some(init)) = (param_name(&l.pat), &l.init) else {
                        return refuse("bad-model", l, "a model's let binds a name to a value");
                    };
                    let mut e = (*init.expr).clone();
                    Substitute(&lets).visit_expr_mut(&mut e);
                    lets.insert(n, e);
                }
                syn::Stmt::Expr(e, None) => tail = Some(e.clone()),
                _ => {
                    return refuse(
                        "bad-model",
                        s,
                        "a model's body is lets, then Model::new() and its calls",
                    );
                }
            }
        }
        let Some(mut chain) = tail else {
            return refuse(
                "bad-model",
                &f.item.block,
                "a model's body ends with Model::new() and its calls",
            );
        };
        Substitute(&lets).visit_expr_mut(&mut chain);
        let mut calls = Vec::new();
        let mut e = &chain;
        while let E::MethodCall(mc) = e {
            calls.push(mc);
            e = &mc.receiver;
        }
        calls.reverse();
        let E::Call(base) = e else {
            return refuse(
                "bad-model",
                e,
                "a model begins with Model::new() or Model::contract(f)",
            );
        };
        let E::Path(bp) = &*base.func else {
            return refuse(
                "bad-model",
                base,
                "a model begins with Model::new() or Model::contract(f)",
            );
        };
        let how = bp
            .path
            .segments
            .last()
            .map(|s| s.ident.to_string())
            .unwrap_or_default();
        let mut domains: Vec<(String, Vec<Value>, syn::Type, bool)> = Vec::new();
        let mut options: BTreeMap<String, &syn::ExprMethodCall> = BTreeMap::new();
        let mut constants: Vec<(String, &E, &syn::ExprMethodCall)> = Vec::new();
        for c in &calls {
            let name = c.method.to_string();
            match name.as_str() {
                "constant" => {
                    let [
                        E::Lit(syn::ExprLit {
                            lit: syn::Lit::Str(n),
                            ..
                        }),
                        v,
                    ] = &c.args.iter().collect::<Vec<_>>()[..]
                    else {
                        return refuse(
                            "bad-model",
                            c,
                            "constant takes a name and a value: .constant(\"n\", 3)",
                        );
                    };
                    constants.push((n.value(), v, c));
                }
                "domain" => {
                    let Some(t) = c
                        .turbofish
                        .as_ref()
                        .and_then(|t| t.args.first())
                        .and_then(|a| match a {
                            syn::GenericArgument::Type(t) => Some(t.clone()),
                            _ => None,
                        })
                    else {
                        return refuse(
                            "bad-model",
                            c,
                            "a domain names its type: .domain::<T>(values)",
                        );
                    };
                    let [v] = &c.args.iter().collect::<Vec<_>>()[..] else {
                        return refuse("bad-model", c, "domain takes the values");
                    };
                    let elem = self.p.ty(&t, &[]).ok();
                    let values = self.values_of(v, elem)?;
                    if values.is_empty() {
                        return refuse(
                            "vacuous",
                            v,
                            format!("the domain of {} is empty", text(&t)),
                        );
                    }
                    domains.push((text(&t), values, t, false));
                }
                "actions" | "invariants" | "properties" | "state_constraint"
                | "action_constraint" | "check_deadlock" => {
                    if options.insert(name.clone(), c).is_some() {
                        return refuse("duplicate-clause", c, format!("{name} is given twice"));
                    }
                }
                _ => return refuse("bad-model", c, format!("{name} is no method of a Model")),
            }
        }
        if let Some(c) = options.get("check_deadlock") {
            match c.args.first() {
                Some(E::Lit(syn::ExprLit {
                    lit: syn::Lit::Bool(b),
                    ..
                })) => m.check_deadlock = b.value,
                _ => return refuse("bad-model", *c, "check_deadlock takes true or false"),
            }
        }
        let names = |c: Option<&&syn::ExprMethodCall>| -> R<Option<Vec<String>>> {
            let Some(c) = c else { return Ok(None) };
            let arg = match c.args.first() {
                Some(E::Reference(r)) => &*r.expr,
                Some(x) => x,
                None => return refuse("bad-model", *c, "this takes names: &[\"a\", \"b\"]"),
            };
            let E::Array(a) = arg else {
                return refuse("bad-model", *c, "this takes names: &[\"a\", \"b\"]");
            };
            let mut out = Vec::new();
            for x in &a.elems {
                let E::Lit(syn::ExprLit {
                    lit: syn::Lit::Str(s),
                    ..
                }) = x
                else {
                    return refuse("bad-model", x, "a name is a string");
                };
                if out.contains(&s.value()) {
                    return refuse(
                        "duplicate-clause",
                        x,
                        format!("{} is named twice", s.value()),
                    );
                }
                out.push(s.value());
            }
            Ok(Some(out))
        };
        if how == "contract" {
            let [E::Path(fp)] = &base.args.iter().collect::<Vec<_>>()[..] else {
                return refuse("bad-model", base, "Model::contract takes a function");
            };
            let fname = text(fp);
            let Some(func) = self.p.function(&fname) else {
                return refuse(
                    "bad-model",
                    fp,
                    format!("{fname} is no function read from source"),
                );
            };
            if !has_attr(&func.item.attrs, "contract") {
                return refuse("bad-model", fp, format!("{fname} has no #[contract]"));
            }
            let qualname = format!("{}.{fname}", func.module);
            m.contract = Some(qualname.clone());
            self.depend(&qualname);
            let _ = self.function(&fname, fp)?;
            if let Some(k) = options.keys().next() {
                return refuse(
                    "bad-model",
                    options[k],
                    format!("a contract's model takes domains only, not {k}"),
                );
            }
            if let Some((_, _, c)) = constants.first() {
                return refuse("bad-model", *c, "a contract has no constants");
            }
            let Some(f) = self
                .functions
                .iter()
                .find(|x| x.qualname == qualname)
                .cloned()
            else {
                return Ok(());
            };
            let generics: Vec<String> = func
                .item
                .sig
                .generics
                .type_params()
                .map(|t| t.ident.to_string())
                .collect();
            for (p, written) in f.params.iter().zip(sig_param_types(&func.item.sig)) {
                let t = self.p.ty(&written, &generics)?;
                let values = self.domain(&t, &written, &BTreeMap::new(), &mut domains, &written)?;
                m.domains.push((format!("{fname}.{}", p.name), values));
            }
        } else {
            let Some(spec_ty) = model_type(&f.item.sig.output).or_else(|| {
                bp.path
                    .segments
                    .iter()
                    .find_map(|s| turbofish_of(&s.arguments))
            }) else {
                return refuse(
                    "bad-model",
                    base,
                    "a model's type names its specification: Model<Spec>",
                );
            };
            let syn::Type::Path(sp) = strip_ref(&spec_ty) else {
                return refuse("bad-model", &spec_ty, "Model<Spec> names a specification");
            };
            let last = sp.path.segments.last().expect("a segment");
            let spec_name = last.ident.to_string();
            if !self
                .p
                .structs
                .get(&spec_name)
                .is_some_and(|s| derives_spec(&s.item))
            {
                return refuse(
                    "bad-model",
                    &spec_ty,
                    format!("{spec_name} is no specification read from source"),
                );
            }
            let qualname = self.qualname(&spec_name);
            m.spec = Some(qualname.clone());
            self.depend(&qualname);
            let Some(i) = self.spec(&spec_name) else {
                return Ok(());
            };
            let spec = self.specs[i].clone();
            let shape = self.shape(&spec_name)?;
            // the model's type arguments bind the specification's type variables
            let mut binding: BTreeMap<String, syn::Type> = BTreeMap::new();
            if let syn::PathArguments::AngleBracketed(a) = &last.arguments {
                for (g, arg) in shape
                    .generics
                    .iter()
                    .zip(a.args.iter().filter_map(|x| match x {
                        syn::GenericArgument::Type(t) => Some(t.clone()),
                        _ => None,
                    }))
                {
                    binding.insert(g.clone(), arg);
                }
            }
            let pick = |key: &str, all: Vec<String>, what: &str| -> R<Vec<String>> {
                match names(options.get(key))? {
                    None => Ok(all),
                    Some(given) => {
                        for n in &given {
                            if !all.contains(n) {
                                return refuse(
                                    "unknown-name",
                                    options[key],
                                    format!("{} has no {what} {n}", spec.name),
                                );
                            }
                        }
                        Ok(given)
                    }
                }
            };
            m.actions = pick(
                "actions",
                spec.actions.iter().map(|a| a.name.clone()).collect(),
                "action",
            )?;
            m.invariants = pick(
                "invariants",
                spec.clauses
                    .iter()
                    .filter(|c| c.kind == "invariant" || c.kind == "action_invariant")
                    .map(|c| c.name.clone())
                    .collect(),
                "invariant",
            )?;
            m.properties = pick(
                "properties",
                spec.clauses
                    .iter()
                    .filter(|c| c.kind == "property")
                    .map(|c| c.name.clone())
                    .collect(),
                "property",
            )?;
            if m.actions.is_empty() {
                return refuse(
                    "no-actions",
                    base,
                    format!("{} has no action to check", spec.name),
                );
            }
            let mut symmetric = Vec::new();
            for c in &spec.constants {
                let Some((_, v, call)) = constants.iter().find(|(n, _, _)| *n == c.name) else {
                    return refuse(
                        "unbound-constant",
                        base,
                        format!(
                            "the constant {} has no value: give it with .constant(\"{}\", ...)",
                            c.name, c.name
                        ),
                    );
                };
                let t = shape.constants[&c.name].clone();
                let sym = matches!(v, E::Call(x) if matches!(&*x.func, E::Path(p) if p.path.is_ident("symmetry")));
                let value = self.value_of(v, Some(&t))?;
                let _ = call;
                m.constants.push((c.name.clone(), value));
                if sym {
                    symmetric.push(c.name.clone());
                }
            }
            for (n, _, call) in &constants {
                if !spec.constants.iter().any(|c| c.name == *n) {
                    return refuse(
                        "unknown-name",
                        *call,
                        format!("{} declares no constant {n}", spec.name),
                    );
                }
            }
            // the domains of the selected actions' parameters, and the refined specifications'
            let mut quantified: Vec<(String, String, BTreeMap<String, syn::Type>)> = m
                .actions
                .iter()
                .map(|a| (spec_name.clone(), a.clone(), binding.clone()))
                .collect();
            for r in &spec.refinements {
                let target = r.target.rsplit('.').next().unwrap_or_default().to_string();
                let tb = self.refined_binding(&spec_name, &r.name, &binding);
                if let Some(abs) = self.read_specs.get(&r.target).copied().flatten() {
                    for a in self.specs[abs].actions.clone() {
                        quantified.push((target.clone(), a.name, tb.clone()));
                    }
                }
            }
            for (sname, aname, b) in quantified {
                let Some(sig) = self.action_sig(&sname, &aname) else {
                    continue;
                };
                let sh = self.shape(&sname)?;
                for (written, (pname, t)) in sig_param_types(&sig)
                    .into_iter()
                    .zip(sh.actions[&aname].clone())
                {
                    let values = self.domain(&t, &written, &b, &mut domains, &written)?;
                    m.domains.push((format!("{sname}.{aname}.{pname}"), values));
                }
            }
            for (key, field) in [
                ("state_constraint", "state_constraint"),
                ("action_constraint", "action_constraint"),
            ] {
                if let Some(c) = options.get(key) {
                    let [arg] = &c.args.iter().collect::<Vec<_>>()[..] else {
                        return refuse("bad-model", *c, format!("{key} takes a closure"));
                    };
                    let p = self.pred(closure(arg)?, Some(&shape), field, &[], None, false)?;
                    if key == "state_constraint" {
                        m.state_constraint = Some(p)
                    } else {
                        m.action_constraint = Some(p)
                    }
                }
            }
            if !symmetric.is_empty() {
                if !m.properties.is_empty() || !spec.refinements.is_empty() {
                    self.add(
                        &unit,
                        "symmetry-dropped",
                        at(base.span()),
                        "a model that checks a property or a refinement does not use a symmetry"
                            .into(),
                    );
                } else {
                    m.symmetry = symmetric;
                }
            }
        }
        for (key, _, t, used) in &domains {
            if !used {
                self.add(
                    &unit,
                    "unused-domain",
                    at(t.span()),
                    format!("no parameter of the model has the domain {key}"),
                );
            }
        }
        Ok(())
    }

    /// The bindings of a refined specification's type variables: through the refinement's return type.
    fn refined_binding(
        &self,
        spec: &str,
        method: &str,
        binding: &BTreeMap<String, syn::Type>,
    ) -> BTreeMap<String, syn::Type> {
        let mut out = BTreeMap::new();
        for imp in self.spec_impls(spec) {
            for item in &imp.item.items {
                let Some((_, sig)) = method_of(item) else {
                    continue;
                };
                if sig.ident != method {
                    continue;
                }
                let syn::ReturnType::Type(_, t) = &sig.output else {
                    continue;
                };
                let syn::Type::Path(tp) = strip_ref(t) else {
                    continue;
                };
                let last = tp.path.segments.last().expect("a segment");
                let target = last.ident.to_string();
                let Some(s) = self.p.structs.get(&target) else {
                    continue;
                };
                let gens: Vec<String> = s
                    .item
                    .generics
                    .type_params()
                    .map(|t| t.ident.to_string())
                    .collect();
                if let syn::PathArguments::AngleBracketed(a) = &last.arguments {
                    let args = a.args.iter().filter_map(|x| match x {
                        syn::GenericArgument::Type(t) => Some(t.clone()),
                        _ => None,
                    });
                    for (g, arg) in gens.iter().zip(args) {
                        let bound = binding.get(&text(&arg)).cloned().unwrap_or(arg);
                        out.insert(g.clone(), bound);
                    }
                }
            }
        }
        out
    }

    fn action_sig(&self, spec: &str, action: &str) -> Option<syn::Signature> {
        for imp in self.spec_impls(spec) {
            for item in &imp.item.items {
                if let Some((_, sig)) = method_of(item)
                    && sig.ident == action
                {
                    return Some(sig.clone());
                }
            }
        }
        None
    }

    /// The values a parameter of a type takes (checker.md §6): its domain by
    /// the type as written, else the values of a type that has few.
    fn domain(
        &self,
        t: &Ty,
        written: &syn::Type,
        binding: &BTreeMap<String, syn::Type>,
        domains: &mut [(String, Vec<Value>, syn::Type, bool)],
        at_node: &syn::Type,
    ) -> R<Vec<Value>> {
        let mut key = text(strip_ref(written));
        if let Some(b) = binding.get(&key) {
            key = text(b);
        }
        if let Some(d) = domains.iter_mut().find(|d| d.0 == key) {
            d.3 = true;
            let values = d.1.clone();
            for v in &values {
                if !holds(self.p, t, v) {
                    return refuse(
                        "bad-domain",
                        &d.2,
                        format!("the domain of {key} holds a value not of its type"),
                    );
                }
            }
            return Ok(values);
        }
        Ok(match t {
            Ty::Bool => vec![Value::Bool(false), Value::Bool(true)],
            Ty::Unit => vec![Value::None],
            Ty::Enum(e)
                if crate::program::enum_cases(self.p, e)
                    .iter()
                    .all(|(_, f)| f.is_empty()) =>
            {
                crate::program::enum_cases(self.p, e)
                    .into_iter()
                    .map(|(tag, _)| Value::Variant(tag, vec![]))
                    .collect()
            }
            Ty::Option(of) => {
                let inner = option_arg(written).unwrap_or_else(|| written.clone());
                let mut out = vec![Value::Variant("None".into(), vec![])];
                for v in self.domain(of, &inner, binding, domains, at_node)? {
                    out.push(Value::Variant("Some".into(), vec![v]));
                }
                out
            }
            _ => {
                return refuse(
                    "missing-domain",
                    at_node,
                    format!("no domain for {key}: give one with .domain::<{key}>(...)"),
                );
            }
        })
    }

    /// A model's values: a range, an array, a `vec!`, a set.
    fn values_of(&mut self, e: &E, elem: Option<Ty>) -> R<Vec<Value>> {
        let sc = Scope::new(None);
        let mut l = Lower::new(self.p, self);
        let range =
            matches!(e, E::Range(_)) || matches!(e, E::Paren(p) if matches!(&*p.expr, E::Range(_)));
        let seq = if range {
            l.iterate(e, &sc)?.0
        } else {
            let want = elem.map(|t| Ty::Seq(Box::new(t), "Vec"));
            l.typed(e, &sc, want.as_ref())?.0
        };
        match evaluate(&seq, e)? {
            Value::Seq(xs) | Value::Set(xs) | Value::Tuple(xs) => Ok(xs),
            _ => refuse(
                "bad-domain",
                e,
                "a domain is a range, an array or a set of values",
            ),
        }
    }

    fn value_of(&mut self, e: &E, t: Option<&Ty>) -> R<Value> {
        let sc = Scope::new(None);
        let mut l = Lower::new(self.p, self);
        let (x, _) = l.typed(e, &sc, t)?;
        let v = evaluate(&x, e)?;
        if let Some(t) = t
            && !holds(self.p, t, &v)
        {
            return refuse(
                "bad-domain",
                e,
                format!("{} is not a value of the constant's type", text(e)),
            );
        }
        Ok(v)
    }
}

/// `Model<S>`'s `S`, of a function's return type.
fn model_type(r: &syn::ReturnType) -> Option<syn::Type> {
    let syn::ReturnType::Type(_, t) = r else {
        return None;
    };
    let syn::Type::Path(p) = &**t else {
        return None;
    };
    let last = p.path.segments.last()?;
    if last.ident != "Model" {
        return None;
    }
    turbofish_of(&last.arguments)
}

fn turbofish_of(a: &syn::PathArguments) -> Option<syn::Type> {
    match a {
        syn::PathArguments::AngleBracketed(a) => a.args.iter().find_map(|x| match x {
            syn::GenericArgument::Type(t) => Some(t.clone()),
            _ => None,
        }),
        _ => None,
    }
}

fn option_arg(t: &syn::Type) -> Option<syn::Type> {
    let syn::Type::Path(p) = strip_ref(t) else {
        return None;
    };
    let last = p.path.segments.last()?;
    (last.ident == "Option")
        .then(|| turbofish_of(&last.arguments))
        .flatten()
}

/// A method of an impl, with a body or none: its attributes and signature.
fn method_of(item: &syn::ImplItem) -> Option<(Vec<syn::Attribute>, syn::Signature)> {
    match item {
        syn::ImplItem::Fn(f) => Some((f.attrs.clone(), f.sig.clone())),
        // `#[action(..)] pub fn tick(&mut self);`, which syn leaves as tokens
        syn::ImplItem::Verbatim(tokens) => {
            use syn::parse::Parser;
            let parse = |input: syn::parse::ParseStream| {
                let attrs = input.call(syn::Attribute::parse_outer)?;
                let _: syn::Visibility = input.parse()?;
                let sig: syn::Signature = input.parse()?;
                input.parse::<Token![;]>()?;
                Ok((attrs, sig))
            };
            parse.parse2(tokens.clone()).ok()
        }
        _ => None,
    }
}

fn sig_param_types(sig: &syn::Signature) -> Vec<syn::Type> {
    sig.inputs
        .iter()
        .filter_map(|a| match a {
            syn::FnArg::Typed(t) => Some((*t.ty).clone()),
            syn::FnArg::Receiver(_) => None,
        })
        .collect()
}

fn sig_params(sig: &syn::Signature, generics: &[String], p: &Program) -> R<Vec<(String, Ty)>> {
    let mut out = Vec::new();
    for a in &sig.inputs {
        let syn::FnArg::Typed(t) = a else { continue };
        let Some(n) = param_name(&t.pat) else {
            return refuse(
                "unsupported",
                &t.pat,
                "a destructured parameter is not supported",
            );
        };
        out.push((n, p.ty(&t.ty, generics)?));
    }
    Ok(out)
}

/// Replace the names a model's lets bind with their values.
struct Substitute<'a>(&'a BTreeMap<String, E>);

impl VisitMut for Substitute<'_> {
    fn visit_expr_mut(&mut self, e: &mut E) {
        if let E::Path(p) = e
            && let Some(id) = p.path.get_ident()
            && let Some(v) = self.0.get(&id.to_string())
        {
            *e = v.clone();
            return;
        }
        syn::visit_mut::visit_expr_mut(self, e);
    }
}

/// A constant expression's value.
fn evaluate(e: &Expr, at_node: &E) -> R<Value> {
    let go = |x: &Expr| evaluate(x, at_node);
    let all = |xs: &[Expr]| xs.iter().map(go).collect::<R<Vec<Value>>>();
    Ok(match e {
        Expr::Lit { v } => v.clone(),
        Expr::Seq { items } => Value::Seq(all(items)?),
        Expr::Tuple { items } => Value::Tuple(all(items)?),
        Expr::Set { items } => Value::Set(dedupe(all(items)?)),
        Expr::Map { entries } => {
            let mut out: Vec<(Value, Value)> = Vec::new();
            for (k, v) in entries {
                let k = go(k)?;
                out.retain(|(x, _)| *x != k);
                out.push((k, go(v)?));
            }
            Value::Map(out)
        }
        Expr::Variant { tag, of } => Value::Variant(tag.clone(), all(of)?),
        Expr::Op { op, args, .. } => {
            let args = all(args)?;
            match (*op, &args[..]) {
                ("int.neg", [Value::Int(a)]) => Value::Int(-a),
                ("int.add", [Value::Int(a), Value::Int(b)]) => Value::Int(a + b),
                ("int.sub", [Value::Int(a), Value::Int(b)]) => Value::Int(a - b),
                ("seq.range", [Value::Int(a), Value::Int(b)]) => {
                    if b - a > 1_000_000 {
                        return refuse(
                            "unsupported",
                            at_node,
                            "a range of more than a million values is not supported",
                        );
                    }
                    Value::Seq((*a..*b).map(Value::Int).collect())
                }
                ("seq.repeat", [Value::Seq(xs), Value::Int(n)]) => {
                    Value::Seq((0..*n).flat_map(|_| xs.clone()).collect())
                }
                ("seq.concat", [Value::Seq(a), Value::Seq(b)]) => {
                    Value::Seq(a.iter().chain(b).cloned().collect())
                }
                ("seq.elems", [Value::Seq(a)]) => Value::Set(dedupe(a.clone())),
                ("set.sorted", [Value::Set(a)]) => {
                    let mut xs = a.clone();
                    xs.sort_by_key(|v| if let Value::Int(i) = v { *i } else { 0 });
                    Value::Seq(xs)
                }
                ("map.values", [Value::Map(m)]) => {
                    Value::Seq(m.iter().map(|(_, v)| v.clone()).collect())
                }
                ("map.from_set", _) => match (&e, &args[..]) {
                    (Expr::Op { args: raw, .. }, [Value::Set(keys), ..]) => match &raw[1] {
                        Expr::Fn { params, body } if matches!(&**body, Expr::Local { name } if *name == params[0]) => {
                            Value::Map(keys.iter().map(|k| (k.clone(), k.clone())).collect())
                        }
                        _ => {
                            return refuse(
                                "bad-domain",
                                at_node,
                                "this is not a value a model can give: write it as a literal",
                            );
                        }
                    },
                    _ => {
                        return refuse(
                            "bad-domain",
                            at_node,
                            "this is not a value a model can give: write it as a literal",
                        );
                    }
                },
                _ => {
                    return refuse(
                        "bad-domain",
                        at_node,
                        format!(
                            "{} is not a value a model can give: write it as a literal",
                            text(at_node)
                        ),
                    );
                }
            }
        }
        _ => {
            return refuse(
                "bad-domain",
                at_node,
                format!(
                    "{} is not a value a model can give: write it as a literal",
                    text(at_node)
                ),
            );
        }
    })
}

fn dedupe(xs: Vec<Value>) -> Vec<Value> {
    let mut out: Vec<Value> = Vec::new();
    for x in xs {
        if !out.contains(&x) {
            out.push(x);
        }
    }
    out
}

/// Whether a value is of a type.
fn holds(p: &Program, t: &Ty, v: &Value) -> bool {
    match (t, v) {
        (Ty::Int { lo, hi, .. }, Value::Int(i)) => lo <= i && i <= hi,
        (Ty::Bool, Value::Bool(_)) | (Ty::Str, Value::Str(_)) | (Ty::Unit, Value::None) => true,
        (Ty::Seq(of, _), Value::Seq(xs)) | (Ty::Set(of, _), Value::Set(xs)) => {
            xs.iter().all(|x| holds(p, of, x))
        }
        (Ty::Tuple(ts), Value::Tuple(xs)) => {
            ts.len() == xs.len() && ts.iter().zip(xs).all(|(t, x)| holds(p, t, x))
        }
        (Ty::Map(k, v, _), Value::Map(m)) => {
            m.iter().all(|(a, b)| holds(p, k, a) && holds(p, v, b))
        }
        (Ty::Option(_), Value::Variant(tag, of)) if tag == "None" => of.is_empty(),
        (Ty::Option(t), Value::Variant(tag, of)) if tag == "Some" => {
            of.len() == 1 && holds(p, t, &of[0])
        }
        (Ty::Enum(e), Value::Variant(tag, of)) => {
            crate::program::enum_cases(p, e).iter().any(|(c, fs)| {
                c == tag && fs.len() == of.len() && fs.iter().zip(of).all(|(t, x)| holds(p, t, x))
            })
        }
        (Ty::Sort(s), Value::Model(sort, _)) => s == sort,
        (Ty::Var(_), _) => true,
        _ => false,
    }
}

/// Whether `var name` occurs in an expression.
fn mentions(e: &Expr, name: &str) -> bool {
    let mut found = false;
    e.walk(&mut |x| {
        if let Expr::Var { name: n, .. } = x
            && n == name
        {
            found = true;
        }
    });
    found
}

/// The highest level of an expression, and what has it.
fn level_of(e: &Expr) -> (u8, String) {
    let mut best = (0, String::new());
    e.walk(&mut |x| {
        let here = match x {
            Expr::Var { name, primed: true } => Some((2, format!("prime(s.{name})"))),
            Expr::Var { name, .. } => Some((1, format!("s.{name}"))),
            Expr::Apply {
                operator: Some(o), ..
            } => Some((1, format!("s.{o}()"))),
            Expr::Param { name } => Some((1, format!("the parameter {name}"))),
            Expr::Prime { .. } => Some((2, "prime".into())),
            Expr::Unchanged { .. } => Some((2, "unchanged".into())),
            Expr::Result => Some((2, "result".into())),
            Expr::Always { .. } => Some((3, "always".into())),
            Expr::Eventually { .. } => Some((3, "eventually".into())),
            Expr::LeadsTo { .. } => Some((3, "leads_to".into())),
            Expr::Fair { strong, .. } => Some((
                3,
                if *strong {
                    "strong_fairness"
                } else {
                    "weak_fairness"
                }
                .into(),
            )),
            _ => None,
        };
        if let Some(h) = here
            && h.0 > best.0
        {
            best = h;
        }
    });
    best
}

fn contains_fair(e: &Expr) -> bool {
    let mut found = false;
    e.walk(&mut |x| found |= matches!(x, Expr::Fair { .. }));
    found
}

fn clause_name(c: &str) -> String {
    match c {
        "state_constraint" => "a state constraint".into(),
        "action_constraint" => "an action constraint".into(),
        "action_invariant" => "an action invariant".into(),
        "assume" => "an assumption".into(),
        "init" => "an init clause".into(),
        "invariant" => "an invariant".into(),
        _ => format!("a {c}"),
    }
}

/// The variables an action may change (checker.md §3).
fn frame(
    modifies: Option<Vec<String>>,
    body: Option<&[Stmt]>,
    pred: Option<&Pred>,
    shape: &Shape,
) -> Vec<String> {
    if let Some(m) = modifies {
        return m;
    }
    let mut primed = BTreeSet::new();
    if let Some(p) = pred {
        p.expr.walk(&mut |x| match x {
            Expr::Var { name, primed: true } => {
                primed.insert(name.clone());
            }
            Expr::Prime { arg } => arg.walk(&mut |y| {
                if let Expr::Var { name, .. } = y {
                    primed.insert(name.clone());
                }
            }),
            _ => {}
        });
    }
    let Some(body) = body else {
        return shape
            .variables
            .keys()
            .filter(|v| primed.contains(*v))
            .cloned()
            .collect();
    };
    let mut written = BTreeSet::new();
    for s in body {
        s.walk(&mut |_| {}, &mut |st| {
            if let Stmt::Assign { var: Some(v), .. } = st {
                written.insert(v.clone());
            }
        });
    }
    shape
        .variables
        .iter()
        .filter(|(v, (_, ghost))| written.contains(*v) || (*ghost && primed.contains(*v)))
        .map(|(v, _)| v.clone())
        .collect()
}

fn syntax(e: syn::Error) -> Refused {
    Refused {
        code: "syntax-error",
        at: at(e.span()),
        message: e.to_string(),
    }
}
