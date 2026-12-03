//! The Temporal IR, version 0 (docs/ir.md), as the front-end writes it.

use serde::Serialize;
use serde::ser::{SerializeMap, SerializeSeq, Serializer};

pub const VERSION: u32 = 0;

/// `[file, line, column]`.
pub type At = (usize, usize, usize);

#[derive(Serialize)]
pub struct Document {
    pub temporal_ir: u32,
    pub language: &'static str,
    pub files: Vec<String>,
    pub specs: Vec<Spec>,
    pub functions: Vec<Function>,
    pub models: Vec<Model>,
    pub diagnostics: Vec<Diagnostic>,
}

#[derive(Serialize, Clone, Debug, PartialEq)]
pub struct Diagnostic {
    pub code: &'static str,
    pub severity: &'static str,
    pub at: At,
    pub message: String,
}

/// A value (docs/ir.md §2).
#[derive(Clone, Debug, PartialEq)]
pub enum Value {
    None,
    Bool(bool),
    Int(i128),
    Str(String),
    Tuple(Vec<Value>),
    Seq(Vec<Value>),
    Set(Vec<Value>),
    Map(Vec<(Value, Value)>),
    Model(String, String),
    Variant(String, Vec<Value>),
}

impl Serialize for Value {
    fn serialize<S: Serializer>(&self, s: S) -> Result<S::Ok, S::Error> {
        let tagged = |s: S, key: &str, items: &[Value]| {
            let mut m = s.serialize_map(Some(1))?;
            m.serialize_entry(key, items)?;
            m.end()
        };
        match self {
            Value::None => s.serialize_none(),
            Value::Bool(b) => s.serialize_bool(*b),
            Value::Int(i) => match i64::try_from(*i) {
                Ok(i) => s.serialize_i64(i),
                Err(_) => Err(serde::ser::Error::custom(format!("{i} is past 64 bits"))),
            },
            Value::Str(x) => s.serialize_str(x),
            Value::Tuple(xs) => tagged(s, "tuple", xs),
            Value::Seq(xs) => tagged(s, "seq", xs),
            Value::Set(xs) => tagged(s, "set", xs),
            Value::Map(entries) => {
                struct Entries<'a>(&'a [(Value, Value)]);
                impl Serialize for Entries<'_> {
                    fn serialize<S: Serializer>(&self, s: S) -> Result<S::Ok, S::Error> {
                        let mut seq = s.serialize_seq(Some(self.0.len()))?;
                        for (k, v) in self.0 {
                            seq.serialize_element(&(k, v))?;
                        }
                        seq.end()
                    }
                }
                let mut m = s.serialize_map(Some(1))?;
                m.serialize_entry("map", &Entries(entries))?;
                m.end()
            }
            Value::Model(sort, name) => {
                let mut m = s.serialize_map(Some(1))?;
                m.serialize_entry("model", &(sort, name))?;
                m.end()
            }
            Value::Variant(tag, of) => {
                let mut m = s.serialize_map(Some(1))?;
                m.serialize_entry("variant", &(tag, of))?;
                m.end()
            }
        }
    }
}

#[derive(Serialize, Clone, Debug, PartialEq)]
#[serde(tag = "t", rename_all = "snake_case")]
pub enum Type {
    Int {
        #[serde(skip_serializing_if = "Option::is_none")]
        name: Option<String>,
    },
    Bool,
    Str {
        #[serde(skip_serializing_if = "Option::is_none")]
        name: Option<String>,
    },
    None {
        #[serde(skip_serializing_if = "Option::is_none")]
        name: Option<String>,
    },
    Seq {
        of: Box<Type>,
        #[serde(skip_serializing_if = "Option::is_none")]
        name: Option<String>,
    },
    Tuple {
        of: Vec<Type>,
    },
    Set {
        of: Box<Type>,
        #[serde(skip_serializing_if = "Option::is_none")]
        name: Option<String>,
    },
    Map {
        key: Box<Type>,
        value: Box<Type>,
        #[serde(skip_serializing_if = "Option::is_none")]
        name: Option<String>,
    },
    Sort {
        name: String,
    },
    Variants {
        name: String,
        cases: Vec<Case>,
    },
    Var {
        name: String,
    },
}

#[derive(Serialize, Clone, Debug, PartialEq)]
pub struct Case {
    pub tag: String,
    pub of: Vec<Type>,
}

#[derive(Serialize, Clone, Debug)]
pub struct Pred {
    pub expr: Expr,
    pub at: At,
}

#[derive(Serialize, Clone, Debug)]
pub struct Where {
    pub bind: String,
    pub expr: Expr,
    pub at: At,
}

#[derive(Serialize, Clone, Debug)]
pub struct Field {
    pub name: String,
    #[serde(rename = "type")]
    pub ty: Type,
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    pub ghost: bool,
    pub wheres: Vec<Where>,
    pub at: At,
}

#[derive(Serialize, Clone, Debug)]
pub struct Param {
    pub name: String,
    #[serde(rename = "type")]
    pub ty: Type,
    pub wheres: Vec<Where>,
}

#[derive(Serialize, Clone, Debug)]
pub struct Clause {
    pub kind: &'static str,
    pub name: String,
    pub pred: Pred,
}

#[derive(Serialize, Clone, Debug)]
pub struct Action {
    pub name: String,
    pub params: Vec<Param>,
    pub returns: Type,
    pub return_wheres: Vec<Where>,
    pub requires: Vec<Pred>,
    pub pred: Option<Pred>,
    pub ensures: Vec<Pred>,
    pub frame: Vec<String>,
    pub body: Option<Vec<Stmt>>,
    pub at: At,
}

#[derive(Serialize, Clone, Debug)]
pub struct Operator {
    pub name: String,
    pub params: Vec<Param>,
    pub returns: Type,
    pub body: Vec<Stmt>,
    pub at: At,
}

#[derive(Serialize, Clone, Debug)]
pub struct Refinement {
    pub name: String,
    pub target: String,
    pub mapping: Vec<(String, Expr)>,
    pub at: At,
}

#[derive(Serialize, Clone, Debug)]
pub struct Spec {
    pub name: String,
    pub qualname: String,
    pub at: At,
    pub constants: Vec<Field>,
    pub variables: Vec<Field>,
    pub init: Vec<Pred>,
    pub clauses: Vec<Clause>,
    pub operators: Vec<Operator>,
    pub actions: Vec<Action>,
    pub refinements: Vec<Refinement>,
}

#[derive(Serialize, Clone, Debug)]
pub struct Function {
    pub name: String,
    pub qualname: String,
    pub params: Vec<Param>,
    pub returns: Type,
    pub return_wheres: Vec<Where>,
    pub requires: Vec<Pred>,
    pub ensures: Vec<Pred>,
    pub body: Vec<Stmt>,
    pub at: At,
}

#[derive(Serialize, Clone, Debug)]
pub struct Model {
    pub name: String,
    pub at: At,
    pub spec: Option<String>,
    pub contract: Option<String>,
    pub constants: Vec<(String, Value)>,
    pub domains: Vec<(String, Vec<Value>)>,
    pub actions: Vec<String>,
    pub invariants: Vec<String>,
    pub properties: Vec<String>,
    pub symmetry: Vec<String>,
    pub state_constraint: Option<Pred>,
    pub action_constraint: Option<Pred>,
    pub check_deadlock: bool,
    pub diagnostics: Vec<usize>,
}

/// An expression (docs/ir.md §6).
#[derive(Serialize, Clone, Debug)]
#[serde(tag = "k", rename_all = "snake_case")]
pub enum Expr {
    Lit {
        v: Value,
    },
    Var {
        name: String,
        #[serde(skip_serializing_if = "std::ops::Not::not")]
        primed: bool,
    },
    Const {
        name: String,
    },
    Param {
        name: String,
    },
    Local {
        name: String,
    },
    Result,
    Op {
        op: &'static str,
        args: Vec<Expr>,
        #[serde(skip_serializing_if = "Option::is_none")]
        range: Option<(i64, i64)>,
    },
    If {
        cond: Box<Expr>,
        then: Box<Expr>,
        #[serde(rename = "else")]
        otherwise: Box<Expr>,
    },
    Let {
        name: String,
        value: Box<Expr>,
        body: Box<Expr>,
    },
    Fn {
        params: Vec<String>,
        body: Box<Expr>,
    },
    Apply {
        #[serde(skip_serializing_if = "Option::is_none")]
        operator: Option<String>,
        #[serde(skip_serializing_if = "Option::is_none")]
        function: Option<String>,
        args: Vec<Expr>,
    },
    Tuple {
        items: Vec<Expr>,
    },
    Seq {
        items: Vec<Expr>,
    },
    Set {
        items: Vec<Expr>,
    },
    Map {
        entries: Vec<(Expr, Expr)>,
    },
    Variant {
        tag: String,
        of: Vec<Expr>,
    },
    Case {
        of: Box<Expr>,
        arms: Vec<Arm<Expr>>,
        #[serde(rename = "else", skip_serializing_if = "Option::is_none")]
        otherwise: Option<Box<Expr>>,
    },
    Fail {
        message: String,
    },
    Prime {
        arg: Box<Expr>,
    },
    Unchanged {
        args: Vec<Expr>,
    },
    Enabled {
        action: String,
        args: Vec<Expr>,
    },
    Always {
        arg: Box<Expr>,
    },
    Eventually {
        arg: Box<Expr>,
    },
    LeadsTo {
        args: Vec<Expr>,
    },
    Fair {
        strong: bool,
        action: String,
        args: Vec<Expr>,
    },
}

#[derive(Serialize, Clone, Debug)]
pub struct Arm<B> {
    pub tag: String,
    pub binds: Vec<String>,
    pub body: B,
}

/// A statement (docs/ir.md §7).
#[derive(Serialize, Clone, Debug)]
#[serde(tag = "k", rename_all = "snake_case")]
pub enum Stmt {
    Assign {
        #[serde(skip_serializing_if = "Option::is_none")]
        var: Option<String>,
        #[serde(skip_serializing_if = "Option::is_none")]
        local: Option<String>,
        value: Expr,
    },
    If {
        cond: Expr,
        then: Vec<Stmt>,
        #[serde(rename = "else")]
        otherwise: Vec<Stmt>,
    },
    Case {
        of: Expr,
        arms: Vec<Arm<Vec<Stmt>>>,
        #[serde(rename = "else", skip_serializing_if = "Option::is_none")]
        otherwise: Option<Vec<Stmt>>,
    },
    While {
        cond: Expr,
        body: Vec<Stmt>,
        at: At,
    },
    For {
        var: String,
        over: Expr,
        body: Vec<Stmt>,
    },
    Break,
    Continue,
    Return {
        #[serde(skip_serializing_if = "Option::is_none")]
        value: Option<Expr>,
    },
    Assert {
        cond: Expr,
        at: At,
    },
    Refuse {
        at: At,
    },
    Fail {
        message: String,
        at: At,
    },
}

impl Expr {
    pub fn lit(v: Value) -> Expr {
        Expr::Lit { v }
    }

    pub fn int(i: i128) -> Expr {
        Expr::lit(Value::Int(i))
    }

    pub fn op(op: &'static str, args: Vec<Expr>) -> Expr {
        Expr::Op {
            op,
            args,
            range: None,
        }
    }

    pub fn local(name: &str) -> Expr {
        Expr::Local {
            name: name.to_string(),
        }
    }

    pub fn var(name: &str) -> Expr {
        Expr::Var {
            name: name.to_string(),
            primed: false,
        }
    }

    pub fn if_(cond: Expr, then: Expr, otherwise: Expr) -> Expr {
        Expr::If {
            cond: Box::new(cond),
            then: Box::new(then),
            otherwise: Box::new(otherwise),
        }
    }

    pub fn let_(name: &str, value: Expr, body: Expr) -> Expr {
        Expr::Let {
            name: name.to_string(),
            value: Box::new(value),
            body: Box::new(body),
        }
    }

    pub fn func(params: Vec<String>, body: Expr) -> Expr {
        Expr::Fn {
            params,
            body: Box::new(body),
        }
    }

    pub fn variant(tag: &str, of: Vec<Expr>) -> Expr {
        Expr::Variant {
            tag: tag.to_string(),
            of,
        }
    }

    pub fn negate(e: Expr) -> Expr {
        Expr::op("not", vec![e])
    }

    /// Each node of the expression, depth first.
    pub fn walk(&self, f: &mut dyn FnMut(&Expr)) {
        f(self);
        let mut each = |es: &[Expr]| es.iter().for_each(|e| e.walk(f));
        match self {
            Expr::Op { args, .. }
            | Expr::Apply { args, .. }
            | Expr::Unchanged { args }
            | Expr::Enabled { args, .. }
            | Expr::LeadsTo { args }
            | Expr::Fair { args, .. } => each(args),
            Expr::Tuple { items } | Expr::Seq { items } | Expr::Set { items } => each(items),
            Expr::Variant { of, .. } => each(of),
            Expr::If {
                cond,
                then,
                otherwise,
            } => each(&[(**cond).clone(), (**then).clone(), (**otherwise).clone()]),
            Expr::Let { value, body, .. } => {
                value.walk(f);
                body.walk(f);
            }
            Expr::Fn { body, .. }
            | Expr::Prime { arg: body }
            | Expr::Always { arg: body }
            | Expr::Eventually { arg: body } => body.walk(f),
            Expr::Map { entries } => {
                for (k, v) in entries {
                    k.walk(f);
                    v.walk(f);
                }
            }
            Expr::Case {
                of,
                arms,
                otherwise,
            } => {
                of.walk(f);
                for a in arms {
                    a.body.walk(f);
                }
                if let Some(o) = otherwise {
                    o.walk(f);
                }
            }
            Expr::Lit { .. }
            | Expr::Var { .. }
            | Expr::Const { .. }
            | Expr::Param { .. }
            | Expr::Local { .. }
            | Expr::Result
            | Expr::Fail { .. } => {}
        }
    }
}

impl Stmt {
    /// Each expression of the statement and the statements in it.
    pub fn walk(&self, f: &mut dyn FnMut(&Expr), s: &mut dyn FnMut(&Stmt)) {
        s(self);
        match self {
            Stmt::Assign { value, .. } => value.walk(f),
            Stmt::If {
                cond,
                then,
                otherwise,
            } => {
                cond.walk(f);
                then.iter().chain(otherwise).for_each(|x| x.walk(f, s));
            }
            Stmt::Case {
                of,
                arms,
                otherwise,
            } => {
                of.walk(f);
                arms.iter()
                    .flat_map(|a| &a.body)
                    .chain(otherwise.iter().flatten())
                    .for_each(|x| x.walk(f, s));
            }
            Stmt::While { cond, body, .. } => {
                cond.walk(f);
                body.iter().for_each(|x| x.walk(f, s));
            }
            Stmt::For { over, body, .. } => {
                over.walk(f);
                body.iter().for_each(|x| x.walk(f, s));
            }
            Stmt::Return { value: Some(v) } => v.walk(f),
            Stmt::Assert { cond, .. } => cond.walk(f),
            Stmt::Break
            | Stmt::Continue
            | Stmt::Return { value: None }
            | Stmt::Refuse { .. }
            | Stmt::Fail { .. } => {}
        }
    }
}
