//! The attributes of `temporal-typing`.
//!
//! Each attribute leaves the item it is on as it was, less the attributes
//! only the front-end reads, and adds code that is never run: each
//! predicate as a closure whose parameters have the types they bind, so the
//! compiler checks every predicate as it checks the code it specifies.

use proc_macro::TokenStream;
use proc_macro2::{Span, TokenStream as Tokens};
use quote::{ToTokens, quote, quote_spanned};
use syn::parse::Parser;
use syn::punctuated::Punctuated;
use syn::spanned::Spanned;
use syn::visit_mut::{self, VisitMut};
use syn::{
    Attribute, Error, Expr, ExprClosure, FnArg, Ident, ImplItem, ImplItemFn, ItemFn, ItemImpl,
    ItemStruct, ItemType, Pat, ReturnType, Token, Type, parse_macro_input, parse_quote,
};

/// Mark a struct a specification's state: its fields are `#[state]`,
/// `#[constant]` or `#[ghost]`. The clauses and actions are on its `impl`,
/// under `#[spec]`.
#[proc_macro_derive(Spec, attributes(state, constant, ghost))]
pub fn derive_spec(_: TokenStream) -> TokenStream {
    TokenStream::new()
}

/// Declare a tuple struct of one `&'static str` a sort of model values:
/// `#[model_value] pub struct Proc(pub &'static str);`.
#[proc_macro_attribute]
pub fn model_value(attr: TokenStream, item: TokenStream) -> TokenStream {
    let item = parse_macro_input!(item as ItemStruct);
    if !attr.is_empty() {
        return Error::new(Span::call_site(), "model_value takes no arguments")
            .to_compile_error()
            .into();
    }
    quote! {
        #[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
        #item
    }
    .into()
}

/// Narrow a type alias to the values a predicate holds of:
/// `#[such_that(|x| x > 0)] pub type Positive = u32;`.
#[proc_macro_attribute]
pub fn such_that(attr: TokenStream, item: TokenStream) -> TokenStream {
    let item = parse_macro_input!(item as ItemType);
    let closure = parse_macro_input!(attr as ExprClosure);
    let ty = &item.ty;
    let check = match typed(
        &closure,
        |name| (name == closure_param(&closure, 0)).then(|| (**ty).clone()),
        None,
    ) {
        Ok(c) => c,
        Err(e) => return e.to_compile_error().into(),
    };
    let generics = &item.generics;
    quote! {
        #item
        const _: () = {
            #[allow(unused, clippy::all)]
            fn __temporal_typing_check #generics () {
                let _ = #check;
            }
        };
    }
    .into()
}

/// Give a function its contract, checked for every argument a model gives:
/// `#[contract(requires = |low, high| low <= high, ensures = |result, low, high| low <= result)]`.
///
/// Each predicate binds the function's parameters by name, and `result`.
#[proc_macro_attribute]
pub fn contract(attr: TokenStream, item: TokenStream) -> TokenStream {
    let f = parse_macro_input!(item as ItemFn);
    let clauses = match Punctuated::<Expr, Token![,]>::parse_terminated.parse(attr) {
        Ok(c) => c,
        Err(e) => return e.to_compile_error().into(),
    };
    let params = fn_params(f.sig.inputs.iter());
    let ret = return_type(&f.sig.output);
    let mut checks = Vec::new();
    for clause in clauses {
        let Expr::Assign(a) = &clause else {
            return Error::new(
                clause.span(),
                "a contract's clause is requires = |...| ... or ensures = |...| ...",
            )
            .to_compile_error()
            .into();
        };
        let key = a.left.to_token_stream().to_string();
        let result = match key.as_str() {
            "requires" => None,
            "ensures" => Some(ret.clone()),
            _ => {
                return Error::new(a.left.span(), "a contract's clause is requires or ensures")
                    .to_compile_error()
                    .into();
            }
        };
        let Expr::Closure(c) = &*a.right else {
            return Error::new(a.right.span(), "a predicate is a closure")
                .to_compile_error()
                .into();
        };
        match typed(c, |name| param_type(&params, name), result.as_ref()) {
            Ok(check) => checks.push(check),
            Err(e) => return e.to_compile_error().into(),
        }
    }
    let generics = &f.sig.generics;
    let where_clause = &generics.where_clause;
    quote! {
        #f
        const _: () = {
            #[allow(unused, clippy::all)]
            fn __temporal_typing_check #generics () #where_clause {
                #(let _ = #checks;)*
            }
        };
    }
    .into()
}

/// Declare an `impl` a specification's: the clauses, by name, and its
/// actions, operators and refinements.
///
/// ```ignore
/// #[spec(init = init(|s| s.hr == 1), type_ok = invariant(|s| s.hr <= 12))]
/// impl HourClock {
///     #[action(|s| prime(s.hr) == s.hr % 12 + 1)]
///     pub fn tick(&mut self) { self.hr = self.hr % 12 + 1; }
/// }
/// ```
///
/// On a method: `#[action(pred?)]`, `#[requires(pred)]`, `#[ensures(pred)]`,
/// `#[modifies(x, y)]`, `#[pure]` for an operator, `#[refines]` for a
/// refinement mapping, which returns the specification refined. An action
/// with no body, `fn tick(&mut self);`, has its predicate as its transition,
/// and panics when called.
#[proc_macro_attribute]
pub fn spec(attr: TokenStream, item: TokenStream) -> TokenStream {
    let mut imp = parse_macro_input!(item as ItemImpl);
    match spec_impl(attr.into(), &mut imp) {
        Ok(tokens) => tokens.into(),
        Err(e) => {
            let mut out = e.to_compile_error();
            out.extend(imp.to_token_stream());
            out.into()
        }
    }
}

const KINDS: &[&str] = &[
    "assume",
    "init",
    "invariant",
    "action_invariant",
    "property",
    "fairness",
];
const METHOD: &[&str] = &[
    "action", "requires", "ensures", "modifies", "pure", "refines",
];

fn spec_impl(attr: Tokens, imp: &mut ItemImpl) -> syn::Result<Tokens> {
    let clauses = Punctuated::<Expr, Token![,]>::parse_terminated.parse2(attr)?;
    let mut checks = Vec::new();
    for clause in &clauses {
        let Expr::Assign(a) = clause else {
            return Err(Error::new(
                clause.span(),
                "a clause is name = kind(|s| ...)",
            ));
        };
        let Expr::Call(call) = &*a.right else {
            return Err(Error::new(
                a.right.span(),
                "a clause is name = kind(|s| ...)",
            ));
        };
        let kind = call.func.to_token_stream().to_string();
        if !KINDS.contains(&kind.as_str()) {
            return Err(Error::new(
                call.func.span(),
                format!(
                    "{kind} is no clause; a clause is one of {}",
                    KINDS.join(", ")
                ),
            ));
        }
        let [Expr::Closure(c)] = call.args.iter().collect::<Vec<_>>()[..] else {
            return Err(Error::new(
                call.span(),
                format!("{kind} takes one closure, of the state"),
            ));
        };
        checks.push(typed(c, |_| None, None)?);
    }
    for item in &mut imp.items {
        // `fn tick(&mut self);`: an action with no body, which syn leaves as tokens
        if let ImplItem::Verbatim(tokens) = item
            && let Some((attrs, vis, sig)) = bodiless(tokens.clone())
        {
            let name = sig.ident.to_string();
            let params: Vec<Ident> = fn_params(sig.inputs.iter())
                .into_iter()
                .map(|(n, _)| Ident::new(&n, Span::call_site()))
                .collect();
            *item = ImplItem::Fn(parse_quote! {
                #(#attrs)*
                #vis #sig {
                    let _ = (#(#params,)*);
                    ::core::unimplemented!("{} is an action of a specification, with no body", #name)
                }
            });
        }
        let ImplItem::Fn(f) = item else { continue };
        let attrs = std::mem::take(&mut f.attrs);
        let (ours, theirs): (Vec<Attribute>, Vec<Attribute>) = attrs.into_iter().partition(|a| {
            a.path()
                .get_ident()
                .is_some_and(|i| METHOD.contains(&i.to_string().as_str()))
        });
        f.attrs = theirs;
        checks.extend(method(f, &ours)?);
    }
    let check: ImplItem = parse_quote! {
        #[doc(hidden)]
        #[allow(unused, clippy::all)]
        fn __temporal_typing_check(&self) {
            #(let _ = #checks;)*
        }
    };
    imp.items.push(check);
    Ok(imp.to_token_stream())
}

/// A method's attributes, as checks.
fn method(f: &ImplItemFn, attrs: &[Attribute]) -> syn::Result<Vec<Tokens>> {
    let params = fn_params(f.sig.inputs.iter());
    let ret = return_type(&f.sig.output);
    let mut out = Vec::new();
    for a in attrs {
        let name = a
            .path()
            .get_ident()
            .map(Ident::to_string)
            .unwrap_or_default();
        match name.as_str() {
            "pure" | "refines" => a.meta.require_path_only().map(|_| ())?,
            "modifies" => {
                let names: Vec<Ident> = a
                    .parse_args_with(Punctuated::<Ident, Token![,]>::parse_terminated)?
                    .into_iter()
                    .collect();
                out.push(quote_spanned!(a.span()=> |s: &Self| { #(let _ = &s.#names;)* }));
            }
            "action" if matches!(a.meta, syn::Meta::Path(_)) => {}
            "action" | "requires" | "ensures" => {
                let c: ExprClosure = a.parse_args()?;
                let result = (name == "ensures").then(|| ok_type(&ret));
                out.push(typed(&c, |n| param_type(&params, n), result.as_ref())?);
            }
            _ => {}
        }
    }
    Ok(out)
}

/// The parameters of a function, by name.
fn fn_params<'a>(inputs: impl Iterator<Item = &'a FnArg>) -> Vec<(String, Type)> {
    inputs
        .filter_map(|a| match a {
            FnArg::Typed(t) => match &*t.pat {
                Pat::Ident(i) => Some((i.ident.to_string(), (*t.ty).clone())),
                _ => None,
            },
            FnArg::Receiver(_) => None,
        })
        .collect()
}

fn param_type(params: &[(String, Type)], name: &str) -> Option<Type> {
    let name = name.strip_prefix('_').unwrap_or(name);
    params
        .iter()
        .find(|(n, _)| n == name || n.strip_prefix('_') == Some(name))
        .map(|(_, t)| t.clone())
}

fn return_type(r: &ReturnType) -> Type {
    match r {
        ReturnType::Default => parse_quote!(()),
        ReturnType::Type(_, t) => (**t).clone(),
    }
}

/// `T` of `Result<T, E>`: what `ensures` reads as the result of an action that may refuse.
fn ok_type(t: &Type) -> Type {
    if let Type::Path(p) = t
        && let Some(last) = p.path.segments.last()
        && last.ident == "Result"
        && let syn::PathArguments::AngleBracketed(args) = &last.arguments
        && let Some(syn::GenericArgument::Type(ok)) = args.args.first()
    {
        return ok.clone();
    }
    t.clone()
}

fn closure_param(c: &ExprClosure, i: usize) -> String {
    match c.inputs.iter().nth(i) {
        Some(Pat::Ident(p)) => p.ident.to_string(),
        _ => String::new(),
    }
}

/// A predicate as a closure whose parameters have types: the first is the
/// state, unless `state` is false; then by name, `result` for the result.
fn typed(
    c: &ExprClosure,
    lookup: impl Fn(&str) -> Option<Type>,
    result: Option<&Type>,
) -> syn::Result<Tokens> {
    let stateless = lookup(&closure_param(c, 0)).is_some()
        || (result.is_some() && closure_param(c, 0) == "result");
    let mut inputs = Vec::new();
    for (i, p) in c.inputs.iter().enumerate() {
        let Pat::Ident(id) = p else {
            return Err(Error::new(p.span(), "a predicate's parameter is a name"));
        };
        let name = id.ident.to_string();
        let ty: Type = if i == 0 && !stateless {
            parse_quote!(&Self)
        } else if result.is_some() && (name == "result" || name == "_result") {
            result.cloned().unwrap_or_else(|| parse_quote!(()))
        } else {
            lookup(&name)
                .ok_or_else(|| Error::new(id.span(), format!("{name} names no parameter")))?
        };
        inputs.push(quote!(#id: #ty));
    }
    let mut body = (*c.body).clone();
    Rewrite.visit_expr_mut(&mut body);
    Ok(quote_spanned!(c.span()=> |#(#inputs),*| -> bool { #body }))
}

/// `prime(e)` reads a copy of `e`, and `enabled(s.a(x))` is a step of `a`.
struct Rewrite;

impl VisitMut for Rewrite {
    fn visit_expr_mut(&mut self, e: &mut Expr) {
        visit_mut::visit_expr_mut(self, e);
        let Expr::Call(call) = e else { return };
        let Expr::Path(func) = &*call.func else {
            return;
        };
        let Some(name) = func.path.segments.last().map(|s| s.ident.to_string()) else {
            return;
        };
        let Some(arg) = call.args.first_mut() else {
            return;
        };
        match name.as_str() {
            "prime" | "unchanged" => *arg = parse_quote!(::core::clone::Clone::clone(&(#arg))),
            "enabled" | "weak_fairness" | "strong_fairness" => {
                if let Expr::MethodCall(m) = arg {
                    let method = &m.method;
                    let args = &m.args;
                    *arg = parse_quote!(|__temporal_typing_step: &mut Self| {
                        let _ = __temporal_typing_step.#method(#args);
                    });
                }
            }
            _ => {}
        }
    }
}

/// `#[action(..)] pub fn tick(&mut self);`: a method with no body, as syn
/// leaves it in an impl: its attributes, visibility and signature.
fn bodiless(tokens: Tokens) -> Option<(Vec<syn::Attribute>, syn::Visibility, syn::Signature)> {
    let parse = |input: syn::parse::ParseStream| {
        let attrs = input.call(syn::Attribute::parse_outer)?;
        let vis: syn::Visibility = input.parse()?;
        let sig: syn::Signature = input.parse()?;
        input.parse::<syn::Token![;]>()?;
        Ok((attrs, vis, sig))
    };
    parse.parse2(tokens).ok()
}
