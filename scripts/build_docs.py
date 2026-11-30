#!/usr/bin/env python3
"""Build the complete Temporal Typing documentation site into build/site/."""

from __future__ import annotations

import html
import json
import re
import shutil
import sys
from pathlib import Path

from _docs_content import build_pages

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / "build" / "site"
DOMAIN = "temporal-typing.julin.ai"

BRAND_SVG = """<svg class="brand-svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
  <circle cx="12" cy="12" r="9" class="brand-ring"/>
  <polyline points="12 7 12 12 15.5 14"/>
  <circle cx="12" cy="12" r="1.2" fill="currentColor" stroke="none"/>
</svg>"""

GITHUB_SVG = """<svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
  <path d="M12 .5C5.65.5.5 5.65.5 12c0 5.08 3.29 9.39 7.86 10.91.57.1.78-.25.78-.55v-1.94c-3.2.7-3.87-1.54-3.87-1.54-.52-1.33-1.28-1.68-1.28-1.68-1.05-.72.08-.7.08-.7 1.16.08 1.77 1.19 1.77 1.19 1.03 1.76 2.7 1.25 3.36.96.1-.75.4-1.25.73-1.54-2.55-.29-5.23-1.28-5.23-5.68 0-1.25.45-2.28 1.18-3.08-.12-.29-.51-1.46.11-3.04 0 0 .97-.31 3.17 1.18a11 11 0 0 1 5.78 0c2.2-1.49 3.17-1.18 3.17-1.18.62 1.58.23 2.75.11 3.04.74.8 1.18 1.83 1.18 3.08 0 4.41-2.69 5.38-5.25 5.67.41.36.78 1.06.78 2.14v3.17c0 .31.21.66.79.55A11.51 11.51 0 0 0 23.5 12C23.5 5.65 18.35.5 12 .5Z"/>
</svg>"""

PY_KW = {
    "from",
    "import",
    "as",
    "class",
    "def",
    "return",
    "if",
    "elif",
    "else",
    "for",
    "while",
    "in",
    "not",
    "and",
    "or",
    "is",
    "pass",
    "assert",
    "raise",
    "lambda",
    "True",
    "False",
    "None",
    "with",
    "try",
    "except",
}
TT_KW = {
    "Action",
    "ActionInvariant",
    "Assume",
    "Constant",
    "Ensures",
    "Fairness",
    "Ghost",
    "Init",
    "Invariant",
    "Model",
    "ModelValue",
    "Modifies",
    "Property",
    "Pure",
    "Refines",
    "Requires",
    "Role",
    "State",
    "Symmetry",
    "Where",
    "spec",
    "clauses_of",
    "prime",
    "unchanged",
    "enabled",
    "implies",
    "choose",
    "always",
    "eventually",
    "leads_to",
    "weak_fairness",
    "strong_fairness",
}
PY_BI = {
    "int",
    "bool",
    "str",
    "tuple",
    "list",
    "set",
    "frozenset",
    "dict",
    "range",
    "len",
    "min",
    "max",
    "sum",
    "abs",
    "all",
    "any",
    "Annotated",
    "Protocol",
    "Generic",
    "TypeVar",
    "Literal",
    "Enum",
    "dataclass",
}
TLA_KW = {
    "MODULE",
    "EXTENDS",
    "VARIABLE",
    "VARIABLES",
    "CONSTANT",
    "CONSTANTS",
    "ASSUME",
    "IF",
    "THEN",
    "ELSE",
    "LET",
    "IN",
    "UNCHANGED",
    "ENABLED",
    "CHOOSE",
    "INSTANCE",
    "WITH",
    "THEOREM",
    "TRUE",
    "FALSE",
}

PY_TOK = re.compile(
    r'(#[^\n]*)|("""[\s\S]*?"""|\'\'\'[\s\S]*?\'\'\'|"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\')|(@[A-Za-z_]\w*)|(\b\d+\b)|(\b[A-Za-z_]\w*\b)'
)
TLA_TOK = re.compile(r'(\\\*[^\n]*)|("(?:\\.|[^"\\\n])*")|(\b\d+\b)|(\b[A-Za-z_]\w*\b)')
BASH_TOK = re.compile(r'(#[^\n]*)|("(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\')|(^\$\s)', re.MULTILINE)


def read_version() -> str:
    txt = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    m = re.search(r'^version\s*=\s*"([^"]+)"', txt, re.MULTILINE)
    return m.group(1) if m else "0.6.0"


def highlight_code(raw: str, lang: str) -> str:
    if lang == "python":

        def repl(m: re.Match[str]) -> str:
            cmt, s, dec, num, ident = m.groups()
            if cmt:
                return f'<span class="tok-cmt">{html.escape(cmt)}</span>'
            if s:
                return f'<span class="tok-str">{html.escape(s)}</span>'
            if dec:
                return f'<span class="tok-dec">{html.escape(dec)}</span>'
            if num:
                return f'<span class="tok-num">{html.escape(num)}</span>'
            if ident in PY_KW:
                return f'<span class="tok-kw">{html.escape(ident)}</span>'
            if ident in TT_KW:
                return f'<span class="tok-tt">{html.escape(ident)}</span>'
            if ident in PY_BI:
                return f'<span class="tok-bi">{html.escape(ident)}</span>'
            return html.escape(ident)

        out = []
        last = 0
        for m in PY_TOK.finditer(raw):
            if m.start() > last:
                out.append(html.escape(raw[last : m.start()]))
            out.append(repl(m))
            last = m.end()
        if last < len(raw):
            out.append(html.escape(raw[last:]))
        return "".join(out)

    if lang == "tla":
        out = []
        last = 0
        for m in TLA_TOK.finditer(raw):
            if m.start() > last:
                out.append(html.escape(raw[last : m.start()]))
            cmt, s, num, ident = m.groups()
            if cmt:
                out.append(f'<span class="tok-cmt">{html.escape(cmt)}</span>')
            elif s:
                out.append(f'<span class="tok-str">{html.escape(s)}</span>')
            elif num:
                out.append(f'<span class="tok-num">{html.escape(num)}</span>')
            elif ident in TLA_KW:
                out.append(f'<span class="tok-kw">{html.escape(ident)}</span>')
            else:
                out.append(html.escape(ident))
            last = m.end()
        if last < len(raw):
            out.append(html.escape(raw[last:]))
        return "".join(out)

    if lang == "bash":
        out = []
        last = 0
        for m in BASH_TOK.finditer(raw):
            if m.start() > last:
                out.append(html.escape(raw[last : m.start()]))
            cmt, s, prompt = m.groups()
            if cmt:
                out.append(f'<span class="tok-cmt">{html.escape(cmt)}</span>')
            elif s:
                out.append(f'<span class="tok-str">{html.escape(s)}</span>')
            elif prompt:
                out.append(f'<span class="tok-prompt">{html.escape(prompt)}</span>')
            last = m.end()
        if last < len(raw):
            out.append(html.escape(raw[last:]))
        return "".join(out)

    return html.escape(raw)


CODE_BLOCK_RE = re.compile(r'<pre class="code-block"([^>]*)><code>([\s\S]*?)</code></pre>')
HEADING_RE = re.compile(r"<(h[23])\s+([^>]*?)>([\s\S]*?)</\1>")


def enhance_body(body_html: str, rel_root: str) -> tuple[str, list[tuple[str, str, str]]]:
    """Highlight code blocks, add anchor links, extract right-hand TOC entries."""
    body_html = body_html.replace("{ROOT}", rel_root)

    def render_code(m: re.Match[str]) -> str:
        attrs = m.group(1)
        code_raw = html.unescape(m.group(2))
        lang_m = re.search(r'data-lang="([^"]+)"', attrs)
        title_m = re.search(r'data-title="([^"]+)"', attrs)
        tour_m = re.search(r'data-tour="([^"]+)"', attrs)
        lang = lang_m.group(1) if lang_m else "text"
        label = title_m.group(1) if title_m else lang
        tour_btn = f'<a class="code-tour-btn" href="{rel_root}{tour_m.group(1)}">Try in Tour &nearr;</a>' if tour_m else ""
        highlighted = highlight_code(code_raw, lang)
        return (
            '<div class="code-wrap">'
            '<div class="code-head">'
            f'<span class="code-label">{html.escape(label)}</span>'
            '<div class="code-actions">'
            f"{tour_btn}"
            '<button type="button" class="code-copy" aria-label="Copy code">Copy</button>'
            "</div></div>"
            f'<pre class="code-pre"><code>{highlighted}</code></pre>'
            "</div>"
        )

    body_html = CODE_BLOCK_RE.sub(render_code, body_html)

    toc: list[tuple[str, str, str]] = []

    def handle_heading(m: re.Match[str]) -> str:
        tag, attrs, inner = m.group(1), m.group(2), m.group(3)
        id_m = re.search(r'data-toc-id="([^"]+)"', attrs) or re.search(r'id="([^"]+)"', attrs)
        if not id_m:
            return m.group(0)
        hid = id_m.group(1)
        label_m = re.search(r'data-toc-label="([^"]+)"', attrs)
        label = label_m.group(1) if label_m else re.sub(r"<[^>]+>", "", inner).replace("#", "").strip()
        toc.append((tag, hid, label))
        if 'class="anchor"' in inner:
            return m.group(0)
        return f'<{tag} {attrs}>{inner}<a class="anchor" href="#{hid}" aria-label="Link to {html.escape(label)}">#</a></{tag}>'

    body_html = HEADING_RE.sub(handle_heading, body_html)
    return body_html, toc


DOCS_CSS = r"""
:root {
  --bg: #ffffff;
  --bg-subtle: #f8fafc;
  --bg-muted: #f1f5f9;
  --bg-code: #f8fafc;
  --border: #e2e8f0;
  --border-strong: #cbd5e1;
  --text: #334155;
  --text-muted: #64748b;
  --heading: #0f172a;
  --header-bg: rgba(255, 255, 255, 0.92);
  --accent: #2563eb;
  --accent-hover: #1d4ed8;
  --accent-soft: #eff6ff;
  --accent-border: #bfdbfe;
  --tok-kw: #7c3aed;
  --tok-tt: #1d4ed8;
  --tok-bi: #0369a1;
  --tok-str: #047857;
  --tok-num: #b45309;
  --tok-cmt: #64748b;
  --tok-dec: #c2410c;
  --tok-prompt: #94a3b8;
  --shadow: 0 10px 30px rgba(15, 23, 42, 0.12);
  --font-sans: -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
  --font-mono: ui-monospace, SFMono-Regular, "SF Mono", Menlo, Monaco, Consolas, "Liberation Mono", monospace;
}

[data-theme="dark"] {
  --bg: #0b1120;
  --bg-subtle: #111827;
  --bg-muted: #1e293b;
  --bg-code: #0f172a;
  --border: #1e293b;
  --border-strong: #334155;
  --text: #cbd5e1;
  --text-muted: #94a3b8;
  --heading: #f8fafc;
  --header-bg: rgba(11, 17, 32, 0.92);
  --accent: #60a5fa;
  --accent-hover: #93c5fd;
  --accent-soft: rgba(59, 130, 246, 0.14);
  --accent-border: rgba(96, 165, 250, 0.35);
  --tok-kw: #c084fc;
  --tok-tt: #60a5fa;
  --tok-bi: #38bdf8;
  --tok-str: #34d399;
  --tok-num: #fbbf24;
  --tok-cmt: #64748b;
  --tok-dec: #fb923c;
  --tok-prompt: #64748b;
  --shadow: 0 16px 40px rgba(0, 0, 0, 0.5);
}

* { box-sizing: border-box; }
html { scroll-behavior: smooth; scroll-padding-top: 76px; }
body {
  margin: 0;
  background: var(--bg);
  color: var(--text);
  font-family: var(--font-sans);
  font-size: 15.5px;
  line-height: 1.7;
  -webkit-font-smoothing: antialiased;
}
a { color: var(--accent); text-decoration: none; }
a:hover { text-decoration: underline; }

/* Sticky Top Header */
.site-header {
  position: sticky;
  top: 0;
  z-index: 40;
  height: 58px;
  background: var(--header-bg);
  backdrop-filter: blur(10px);
  border-bottom: 1px solid var(--border);
}
.header-inner {
  max-width: 1440px;
  height: 100%;
  margin: 0 auto;
  padding: 0 20px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}
.header-left {
  display: flex;
  align-items: center;
  gap: 20px;
  min-width: 0;
}
.menu-toggle {
  display: none;
  background: transparent;
  border: 1px solid var(--border);
  border-radius: 6px;
  color: var(--heading);
  padding: 6px 9px;
  cursor: pointer;
  font-size: 16px;
  line-height: 1;
}
.brand {
  display: inline-flex;
  align-items: center;
  gap: 9px;
  color: var(--heading);
  font-weight: 700;
  font-size: 15.5px;
  letter-spacing: -0.02em;
  white-space: nowrap;
}
.brand:hover { text-decoration: none; }
.brand-svg { width: 22px; height: 22px; color: var(--heading); }
.brand-ring { stroke: var(--accent); }
.version-pill {
  font-family: var(--font-mono);
  font-size: 11px;
  font-weight: 600;
  padding: 2px 7px;
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--accent);
  border: 1px solid var(--accent-border);
}
.top-nav {
  display: flex;
  align-items: center;
  gap: 4px;
}
.top-nav a {
  padding: 6px 11px;
  border-radius: 6px;
  font-size: 13.5px;
  font-weight: 500;
  color: var(--text-muted);
  white-space: nowrap;
}
.top-nav a:hover { color: var(--heading); background: var(--bg-muted); text-decoration: none; }
.top-nav a.active { color: var(--accent); background: var(--accent-soft); font-weight: 600; }
.top-nav a.tour-pill {
  color: var(--heading);
  border: 1px solid var(--border-strong);
  margin-left: 4px;
}
.header-right {
  display: flex;
  align-items: center;
  gap: 8px;
}
.search-trigger {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  padding: 6px 11px;
  border-radius: 7px;
  border: 1px solid var(--border-strong);
  background: var(--bg-subtle);
  color: var(--text-muted);
  font-family: var(--font-sans);
  font-size: 13px;
  cursor: pointer;
}
.search-trigger:hover { border-color: var(--accent); color: var(--heading); }
.search-trigger kbd {
  font-family: var(--font-mono);
  font-size: 11px;
  padding: 1px 5px;
  border-radius: 4px;
  border: 1px solid var(--border-strong);
  background: var(--bg);
}
.icon-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  border-radius: 7px;
  border: 1px solid var(--border);
  background: transparent;
  color: var(--text-muted);
  cursor: pointer;
}
.icon-btn:hover { background: var(--bg-muted); color: var(--heading); text-decoration: none; }

/* 3-Column Documentation Layout */
.layout {
  max-width: 1440px;
  margin: 0 auto;
  display: grid;
  grid-template-columns: 260px minmax(0, 1fr) 230px;
  gap: 0;
  min-height: calc(100vh - 58px);
}

/* Left Sidebar */
.sidebar {
  position: sticky;
  top: 58px;
  height: calc(100vh - 58px);
  overflow-y: auto;
  padding: 22px 16px 40px 20px;
  border-right: 1px solid var(--border);
  background: var(--bg);
}
.nav-group { margin-bottom: 20px; }
.nav-group-title {
  font-size: 11.5px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: var(--heading);
  margin: 0 0 6px 10px;
}
.nav-list {
  list-style: none;
  margin: 0;
  padding: 0;
}
.nav-list a {
  display: block;
  padding: 6px 10px;
  border-radius: 6px;
  font-size: 13.8px;
  color: var(--text-muted);
  border-left: 2px solid transparent;
}
.nav-list a:hover {
  color: var(--heading);
  background: var(--bg-muted);
  text-decoration: none;
}
.nav-list a.active {
  color: var(--accent);
  background: var(--accent-soft);
  border-left-color: var(--accent);
  font-weight: 600;
}

/* Main Content */
.content-col {
  min-width: 0;
  padding: 32px 44px 64px;
}
.content-inner {
  max-width: 800px;
  margin: 0 auto;
}
.breadcrumbs {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--accent);
  text-transform: uppercase;
  letter-spacing: 0.05em;
  margin-bottom: 6px;
}
.content-inner h1 {
  margin: 0 0 18px;
  font-size: 32px;
  line-height: 1.2;
  letter-spacing: -0.025em;
  color: var(--heading);
}
.content-inner h2 {
  margin: 34px 0 12px;
  padding-bottom: 6px;
  border-bottom: 1px solid var(--border);
  font-size: 21px;
  line-height: 1.3;
  letter-spacing: -0.015em;
  color: var(--heading);
}
.content-inner h3 {
  margin: 24px 0 10px;
  font-size: 16.5px;
  color: var(--heading);
}
.anchor {
  margin-left: 8px;
  color: var(--text-muted);
  opacity: 0;
  font-weight: 400;
  transition: opacity 0.12s;
}
h2:hover .anchor, h3:hover .anchor, .anchor:focus { opacity: 1; text-decoration: none; color: var(--accent); }
.content-inner p { margin: 0 0 15px; }
.content-inner ul, .content-inner ol { margin: 0 0 16px; padding-left: 22px; }
.content-inner li { margin-bottom: 6px; }
.content-inner code {
  font-family: var(--font-mono);
  font-size: 0.86em;
  background: var(--bg-muted);
  color: var(--heading);
  padding: 2px 5px;
  border-radius: 4px;
}
.content-inner table {
  width: 100%;
  border-collapse: collapse;
  margin: 14px 0 20px;
  font-size: 14px;
}
.content-inner th, .content-inner td {
  text-align: left;
  padding: 9px 12px;
  border-bottom: 1px solid var(--border);
  vertical-align: top;
}
.content-inner th {
  font-weight: 600;
  color: var(--heading);
  background: var(--bg-subtle);
}

/* Hero & Feature Grid */
.hero-banner {
  padding: 22px 24px;
  border-radius: 10px;
  border: 1px solid var(--border);
  background: linear-gradient(135deg, var(--accent-soft), var(--bg-subtle));
  margin-bottom: 24px;
}
.hero-eyebrow {
  font-family: var(--font-mono);
  font-size: 12px;
  color: var(--accent);
  font-weight: 600;
  margin-bottom: 10px;
}
.hero-lead {
  font-size: 16px;
  line-height: 1.65;
  margin: 0 0 18px !important;
  color: var(--heading);
}
.hero-cta { display: flex; flex-wrap: wrap; gap: 10px; }
.cta-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 9px 16px;
  border-radius: 7px;
  font-size: 14px;
  font-weight: 600;
}
.cta-btn.primary { background: var(--accent); color: #ffffff; }
.cta-btn.primary:hover { background: var(--accent-hover); text-decoration: none; }
.cta-btn.secondary { background: var(--bg); color: var(--heading); border: 1px solid var(--border-strong); }
.cta-btn.secondary:hover { border-color: var(--accent); color: var(--accent); text-decoration: none; }
.cta-btn.ghost { color: var(--text-muted); padding: 9px 10px; }
.cta-btn.ghost:hover { color: var(--heading); text-decoration: none; }

.feature-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
  margin: 0 0 28px;
}
.feature-card {
  padding: 16px 18px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--bg-subtle);
}
.feature-card h3 { margin: 0 0 6px !important; font-size: 15px !important; }
.feature-card p { margin: 0 !important; font-size: 13.8px; line-height: 1.55; color: var(--text-muted); }

.two-col {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
  margin-bottom: 16px;
}
.formula-box {
  text-align: center;
  padding: 14px;
  margin: 16px 0;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--bg-subtle);
}
.formula-box code { background: transparent; font-size: 15px; }

/* Code Blocks */
.code-wrap {
  margin: 14px 0 18px;
  border: 1px solid var(--border);
  border-radius: 8px;
  overflow: hidden;
  background: var(--bg-code);
}
.code-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 6px 12px;
  background: var(--bg-muted);
  border-bottom: 1px solid var(--border);
  font-family: var(--font-mono);
  font-size: 12px;
  color: var(--text-muted);
}
.code-actions { display: flex; align-items: center; gap: 6px; }
.code-copy, .code-tour-btn {
  font-family: var(--font-sans);
  font-size: 11.5px;
  font-weight: 600;
  padding: 3px 8px;
  border-radius: 5px;
  border: 1px solid var(--border-strong);
  background: var(--bg);
  color: var(--text);
  cursor: pointer;
}
.code-copy:hover, .code-tour-btn:hover { border-color: var(--accent); color: var(--accent); text-decoration: none; }
.code-pre {
  margin: 0;
  padding: 14px 16px;
  overflow-x: auto;
  font-family: var(--font-mono);
  font-size: 13px;
  line-height: 1.58;
}
.code-pre code { background: transparent; padding: 0; font-size: inherit; color: var(--heading); }
.tok-kw { color: var(--tok-kw); font-weight: 600; }
.tok-tt { color: var(--tok-tt); font-weight: 600; }
.tok-bi { color: var(--tok-bi); }
.tok-str { color: var(--tok-str); }
.tok-num { color: var(--tok-num); }
.tok-cmt { color: var(--tok-cmt); font-style: italic; }
.tok-dec { color: var(--tok-dec); font-weight: 600; }
.tok-prompt { color: var(--tok-prompt); user-select: none; }

/* Admonitions (Pydantic / MkDocs Material style) */
.admonition {
  margin: 18px 0;
  border-radius: 8px;
  border: 1px solid var(--border);
  border-left: 4px solid var(--accent);
  background: var(--accent-soft);
  overflow: hidden;
}
.admonition.tip { border-left-color: #059669; background: rgba(5, 150, 105, 0.08); }
.admonition.warning { border-left-color: #d97706; background: rgba(217, 119, 6, 0.09); }
.admonition.important { border-left-color: #7c3aed; background: rgba(124, 58, 237, 0.09); }
.admonition-title {
  padding: 8px 14px 4px;
  font-size: 13px;
  font-weight: 700;
  color: var(--heading);
}
.admonition-body {
  padding: 2px 14px 10px;
  font-size: 14px;
  line-height: 1.6;
}
.admonition-body p:last-child { margin-bottom: 0; }

/* API Reference Cards */
.api-card {
  margin: 22px 0;
  border: 1px solid var(--border);
  border-radius: 9px;
  background: var(--bg);
  overflow: hidden;
}
.api-card > h3 {
  margin: 0 !important;
  padding: 12px 16px;
  background: var(--bg-subtle);
  border-bottom: 1px solid var(--border);
  font-size: 14px !important;
  line-height: 1.5;
  overflow-x: auto;
}
.api-card > h3 code { background: transparent; padding: 0; font-size: 13.5px; color: var(--heading); }
.api-meta {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  padding: 8px 16px 0;
  font-size: 12px;
}
.api-badge {
  font-family: var(--font-mono);
  font-weight: 600;
  padding: 2px 7px;
  border-radius: 4px;
  background: var(--accent-soft);
  color: var(--accent);
}
.api-tla { color: var(--text-muted); }
.api-body { padding: 12px 16px 14px; }
.api-body p:last-child { margin-bottom: 0; }
.example-meta { font-size: 13.5px; color: var(--text-muted); margin-top: -6px !important; }

/* Prev / Next Page Footer */
.page-pager {
  margin-top: 44px;
  padding-top: 20px;
  border-top: 1px solid var(--border);
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}
.pager-card {
  display: flex;
  flex-direction: column;
  padding: 14px 16px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--bg-subtle);
}
.pager-card:hover { border-color: var(--accent); text-decoration: none; }
.pager-card.next { text-align: right; }
.pager-dir { font-size: 11.5px; font-weight: 600; color: var(--text-muted); text-transform: uppercase; letter-spacing: 0.05em; }
.pager-title { font-size: 15px; font-weight: 600; color: var(--heading); margin-top: 2px; }

/* Right TOC */
.toc-col {
  position: sticky;
  top: 58px;
  height: calc(100vh - 58px);
  overflow-y: auto;
  padding: 26px 18px 40px 10px;
}
.toc-title {
  font-size: 11.5px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: var(--heading);
  margin: 0 0 10px;
}
.toc-list {
  list-style: none;
  margin: 0;
  padding: 0;
  border-left: 1px solid var(--border);
}
.toc-list a {
  display: block;
  padding: 4px 0 4px 12px;
  font-size: 12.8px;
  line-height: 1.45;
  color: var(--text-muted);
  border-left: 2px solid transparent;
  margin-left: -1px;
}
.toc-list a:hover { color: var(--heading); text-decoration: none; }
.toc-list a.active { color: var(--accent); border-left-color: var(--accent); font-weight: 600; }
.toc-list li.toc-h3 a { padding-left: 22px; font-size: 12.2px; }

/* Search Modal */
.search-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(15, 23, 42, 0.52);
  display: none;
  align-items: flex-start;
  justify-content: center;
  padding-top: 10vh;
  z-index: 100;
}
.search-backdrop.open { display: flex; }
.search-modal {
  width: 580px;
  max-width: 92vw;
  background: var(--bg);
  border: 1px solid var(--border-strong);
  border-radius: 11px;
  box-shadow: var(--shadow);
  overflow: hidden;
}
.search-input-wrap {
  display: flex;
  align-items: center;
  padding: 12px 16px;
  border-bottom: 1px solid var(--border);
  gap: 10px;
}
.search-input {
  flex: 1;
  border: 0;
  outline: none;
  background: transparent;
  color: var(--heading);
  font-size: 15px;
  font-family: var(--font-sans);
}
.search-results {
  max-height: 55vh;
  overflow-y: auto;
  padding: 8px;
}
.search-item {
  display: block;
  padding: 9px 12px;
  border-radius: 7px;
  color: var(--text);
}
.search-item:hover, .search-item.selected { background: var(--accent-soft); text-decoration: none; }
.search-item-title { font-size: 14px; font-weight: 600; color: var(--heading); }
.search-item-meta { font-size: 12px; color: var(--text-muted); }
.search-empty { padding: 20px; text-align: center; font-size: 13.5px; color: var(--text-muted); }

.sidebar-backdrop { display: none; }

@media (max-width: 1180px) {
  .layout { grid-template-columns: 245px minmax(0, 1fr); }
  .toc-col { display: none; }
}
@media (max-width: 860px) {
  .layout { grid-template-columns: 1fr; }
  .menu-toggle { display: inline-flex; }
  .top-nav { display: none; }
  .sidebar {
    position: fixed;
    top: 58px;
    left: 0;
    bottom: 0;
    width: 280px;
    z-index: 60;
    transform: translateX(-100%);
    transition: transform 0.16s ease-out;
    box-shadow: var(--shadow);
  }
  .sidebar.open { transform: translateX(0); }
  .sidebar-backdrop.open {
    display: block;
    position: fixed;
    inset: 58px 0 0 0;
    background: rgba(15, 23, 42, 0.4);
    z-index: 50;
  }
  .content-col { padding: 24px 18px 48px; }
  .feature-grid, .two-col, .page-pager { grid-template-columns: 1fr; }
}
"""

DOCS_JS = r"""
(function() {
  const root = document.documentElement;
  const relRoot = document.body.getAttribute("data-root") || "";

  // Theme toggle
  const themeBtn = document.getElementById("theme-toggle");
  function setTheme(t) {
    root.setAttribute("data-theme", t);
    try { localStorage.setItem("tt-docs-theme", t); } catch (_) {}
    if (themeBtn) themeBtn.textContent = t === "dark" ? "☀" : "☾";
  }
  const saved = (() => { try { return localStorage.getItem("tt-docs-theme"); } catch (_) { return null; } })();
  const initial = saved || (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  setTheme(initial);
  if (themeBtn) {
    themeBtn.addEventListener("click", () => setTheme(root.getAttribute("data-theme") === "dark" ? "light" : "dark"));
  }

  // Mobile sidebar
  const menuBtn = document.getElementById("menu-toggle");
  const sidebar = document.getElementById("sidebar");
  const sbBack = document.getElementById("sidebar-backdrop");
  function toggleSidebar(open) {
    sidebar.classList.toggle("open", open);
    sbBack.classList.toggle("open", open);
  }
  if (menuBtn) menuBtn.addEventListener("click", () => toggleSidebar(!sidebar.classList.contains("open")));
  if (sbBack) sbBack.addEventListener("click", () => toggleSidebar(false));

  // Copy code buttons
  document.querySelectorAll(".code-copy").forEach((btn) => {
    btn.addEventListener("click", () => {
      const code = btn.closest(".code-wrap").querySelector("pre code").textContent;
      if (navigator.clipboard) {
        navigator.clipboard.writeText(code).then(() => {
          btn.textContent = "Copied!";
          setTimeout(() => { btn.textContent = "Copy"; }, 1200);
        });
      }
    });
  });

  // Scroll-spy for right-hand TOC
  const tocLinks = [...document.querySelectorAll(".toc-list a")];
  if (tocLinks.length && "IntersectionObserver" in window) {
    const map = new Map();
    tocLinks.forEach((a) => {
      const id = a.getAttribute("href").slice(1);
      const el = document.getElementById(id);
      if (el) map.set(el, a);
    });
    const obs = new IntersectionObserver((entries) => {
      for (const e of entries) {
        if (e.isIntersecting) {
          tocLinks.forEach((a) => a.classList.remove("active"));
          const link = map.get(e.target);
          if (link) link.classList.add("active");
        }
      }
    }, { rootMargin: "-72px 0px -72% 0px", threshold: 0 });
    map.forEach((_, el) => obs.observe(el));
  }

  // Search Modal (Cmd+K / Ctrl+K / '/')
  const backdrop = document.getElementById("search-backdrop");
  const input = document.getElementById("search-input");
  const resultsEl = document.getElementById("search-results");
  const trigger = document.getElementById("search-trigger");
  let indexData = null;
  let selIdx = 0;

  async function ensureIndex() {
    if (indexData) return indexData;
    try {
      const r = await fetch(relRoot + "assets/search-index.json");
      indexData = await r.json();
    } catch (_) {
      indexData = [];
    }
    return indexData;
  }

  function esc(s) { return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;"); }

  function renderResults(q) {
    const query = q.trim().toLowerCase();
    const items = (indexData || []).filter((it) => {
      if (!query) return it.kind === "page";
      return (it.title + " " + it.section + " " + it.text).toLowerCase().includes(query);
    }).slice(0, 14);
    selIdx = 0;
    if (!items.length) {
      resultsEl.innerHTML = '<div class="search-empty">No matching documentation found.</div>';
      return;
    }
    resultsEl.innerHTML = items.map((it, i) =>
      '<a class="search-item' + (i === 0 ? " selected" : "") + '" href="' + relRoot + it.url + '">' +
      '<div class="search-item-title">' + esc(it.title) + '</div>' +
      '<div class="search-item-meta">' + esc(it.section) + (it.desc ? " · " + esc(it.desc) : "") + '</div></a>'
    ).join("");
  }

  async function openSearch() {
    backdrop.classList.add("open");
    await ensureIndex();
    input.value = "";
    renderResults("");
    input.focus();
  }
  function closeSearch() { backdrop.classList.remove("open"); }

  if (trigger) trigger.addEventListener("click", openSearch);
  backdrop.addEventListener("click", (e) => { if (e.target === backdrop) closeSearch(); });
  input.addEventListener("input", () => renderResults(input.value));
  input.addEventListener("keydown", (e) => {
    const items = [...resultsEl.querySelectorAll(".search-item")];
    if (e.key === "Escape") { closeSearch(); return; }
    if (!items.length) return;
    if (e.key === "ArrowDown") { e.preventDefault(); selIdx = (selIdx + 1) % items.length; }
    else if (e.key === "ArrowUp") { e.preventDefault(); selIdx = (selIdx - 1 + items.length) % items.length; }
    else if (e.key === "Enter") { e.preventDefault(); items[selIdx].click(); return; }
    items.forEach((el, i) => el.classList.toggle("selected", i === selIdx));
  });

  document.addEventListener("keydown", (e) => {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      backdrop.classList.contains("open") ? closeSearch() : openSearch();
    } else if (e.key === "/" && !backdrop.classList.contains("open") && document.activeElement.tagName !== "INPUT" && document.activeElement.tagName !== "TEXTAREA") {
      e.preventDefault();
      openSearch();
    } else if (e.key === "Escape" && backdrop.classList.contains("open")) {
      closeSearch();
    }
  });
})();
"""


def page_href(slug: str) -> str:
    return "index.html" if not slug else f"{slug}/index.html"


def rel_root_for(slug: str) -> str:
    if not slug:
        return ""
    depth = len(slug.split("/"))
    return "../" * depth


def build_sidebar(pages: list[dict[str, object]], cur_slug: str, rel_root: str) -> str:
    sections: list[tuple[str, list[dict[str, object]]]] = []
    for p in pages:
        sec = str(p["section"])
        if not sections or sections[-1][0] != sec:
            sections.append((sec, []))
        sections[-1][1].append(p)

    parts = []
    for sec, sec_pages in sections:
        links = []
        for p in sec_pages:
            slug = str(p["slug"])
            href = rel_root + page_href(slug)
            cls = ' class="active"' if slug == cur_slug else ""
            links.append(f'<li><a href="{href}"{cls}>{html.escape(str(p["title"]))}</a></li>')
        parts.append(
            f'<div class="nav-group"><div class="nav-group-title">{html.escape(sec)}</div>'
            f'<ul class="nav-list">{"".join(links)}</ul></div>'
        )
    parts.append(
        '<div class="nav-group"><div class="nav-group-title">Interactive</div>'
        f'<ul class="nav-list"><li><a href="{rel_root}tour/welcome/1.html">A Tour of Temporal Typing &nearr;</a></li></ul></div>'
    )
    return "\n".join(parts)


def render_page(
    pages: list[dict[str, object]],
    idx: int,
    version: str,
) -> tuple[str, list[dict[str, str]]]:
    p = pages[idx]
    slug = str(p["slug"])
    title = str(p["title"])
    section = str(p["section"])
    tab = str(p["tab"])
    desc = str(p["description"])
    rel_root = rel_root_for(slug)

    body_html, toc = enhance_body(str(p["body"]), rel_root)
    sidebar_html = build_sidebar(pages, slug, rel_root)

    toc_items = []
    for tag, hid, label in toc:
        cls = ' class="toc-h3"' if tag == "h3" else ""
        toc_items.append(f'<li{cls}><a href="#{html.escape(hid)}">{html.escape(label)}</a></li>')
    toc_html = (
        f'<aside class="toc-col" aria-label="On this page"><div class="toc-title">On this page</div>'
        f'<ul class="toc-list">{"".join(toc_items)}</ul></aside>'
        if toc_items
        else '<aside class="toc-col"></aside>'
    )

    prev_p = pages[idx - 1] if idx > 0 else None
    next_p = pages[idx + 1] if idx + 1 < len(pages) else None
    prev_card = (
        f'<a class="pager-card prev" href="{rel_root}{page_href(str(prev_p["slug"]))}">'
        f'<span class="pager-dir">&larr; Previous</span>'
        f'<span class="pager-title">{html.escape(str(prev_p["title"]))}</span></a>'
        if prev_p
        else "<div></div>"
    )
    next_card = (
        f'<a class="pager-card next" href="{rel_root}{page_href(str(next_p["slug"]))}">'
        f'<span class="pager-dir">Next &rarr;</span>'
        f'<span class="pager-title">{html.escape(str(next_p["title"]))}</span></a>'
        if next_p
        else "<div></div>"
    )

    tabs = [
        ("get-started", "Get Started", "index.html"),
        ("concepts", "Concepts", "concepts/specifications/index.html"),
        ("api", "API Reference", "api/roles/index.html"),
        ("examples", "Examples", "examples/index.html"),
    ]
    nav_links = []
    for tid, tlabel, thref in tabs:
        cls = ' class="active"' if tid == tab else ""
        nav_links.append(f'<a href="{rel_root}{thref}"{cls}>{tlabel}</a>')
    nav_links.append(f'<a class="tour-pill" href="{rel_root}tour/welcome/1.html">Tour &nearr;</a>')

    page_title = "Temporal Typing — Behavioural Specifications for Python" if not slug else f"{title} — Temporal Typing"

    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(page_title)}</title>
<meta name="description" content="{html.escape(desc)}">
<script>(function(){{try{{var t=localStorage.getItem("tt-docs-theme");if(t)document.documentElement.setAttribute("data-theme",t);}}catch(_){{}}}})();</script>
<link rel="stylesheet" href="{rel_root}assets/docs.css">
</head>
<body data-root="{rel_root}">
<header class="site-header">
  <div class="header-inner">
    <div class="header-left">
      <button class="menu-toggle" id="menu-toggle" type="button" aria-label="Menu">&#9776;</button>
      <a class="brand" href="{rel_root}index.html">{BRAND_SVG}<span>Temporal Typing</span><span class="version-pill">v{html.escape(version)}</span></a>
      <nav class="top-nav" aria-label="Primary navigation">
        {"".join(nav_links)}
      </nav>
    </div>
    <div class="header-right">
      <button class="search-trigger" id="search-trigger" type="button"><span>Search docs</span><kbd>&#8984;K</kbd></button>
      <button class="icon-btn" id="theme-toggle" type="button" title="Toggle theme" aria-label="Toggle theme">&#9790;</button>
      <a class="icon-btn" href="https://github.com/soasme/temporal-typing" target="_blank" rel="noopener" title="GitHub" aria-label="GitHub">{GITHUB_SVG}</a>
    </div>
  </div>
</header>

<div class="sidebar-backdrop" id="sidebar-backdrop"></div>
<div class="layout">
  <nav class="sidebar" id="sidebar" aria-label="Documentation sidebar">
    {sidebar_html}
  </nav>

  <main class="content-col">
    <article class="content-inner">
      <div class="breadcrumbs">{html.escape(section)}</div>
      <h1>{html.escape(title)}</h1>
      {body_html}
      <nav class="page-pager" aria-label="Page pagination">
        {prev_card}
        {next_card}
      </nav>
    </article>
  </main>

  {toc_html}
</div>

<div class="search-backdrop" id="search-backdrop" role="dialog" aria-modal="true" aria-label="Search documentation">
  <div class="search-modal">
    <div class="search-input-wrap">
      <input class="search-input" id="search-input" type="search" placeholder="Search concepts, API symbols, diagnostics..." autocomplete="off">
    </div>
    <div class="search-results" id="search-results"></div>
  </div>
</div>

<script src="{rel_root}assets/docs.js"></script>
</body>
</html>
"""

    plain = re.sub(r"<[^>]+>", " ", body_html)
    plain = re.sub(r"\s+", " ", plain).strip()
    search_entries = [
        {
            "kind": "page",
            "title": title,
            "section": section,
            "desc": desc,
            "url": page_href(slug),
            "text": f"{p.get('keywords', '')} {plain[:1200]}",
        }
    ]
    for _tag, hid, label in toc:
        search_entries.append(
            {
                "kind": "section",
                "title": label,
                "section": f"{section} / {title}",
                "desc": "",
                "url": f"{page_href(slug)}#{hid}",
                "text": label,
            }
        )
    return html_doc, search_entries


def verify_links(out_dir: Path) -> None:
    href_re = re.compile(r'href="([^"]+)"')
    broken = []
    for html_file in sorted(out_dir.rglob("*.html")):
        txt = html_file.read_text(encoding="utf-8")
        for m in href_re.finditer(txt):
            href = m.group(1)
            if href.startswith(("http://", "https://", "#", "mailto:")):
                continue
            target = href.split("#", 1)[0]
            if not target:
                continue
            resolved = (html_file.parent / target).resolve()
            if resolved.is_dir():
                resolved = resolved / "index.html"
            if not resolved.exists() and not (html_file.parent / target).exists():
                broken.append(f"{html_file.relative_to(out_dir)} -> {href}")
    if broken:
        raise SystemExit("Broken internal links:\n  " + "\n  ".join(broken))


def build(out_dir: Path) -> None:
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # Copy tour, raw markdown docs, and examples
    shutil.copytree(ROOT / "docs", out_dir, dirs_exist_ok=True)
    # Point deployed tour doc links at rendered HTML docs instead of raw .md / repo-root paths
    tour_rewrites = {
        out_dir / "tour" / "index.html": [
            ('href="../guide.md"', 'href="../index.html"'),
            ('href="../semantics.md"', 'href="../concepts/semantics/index.html"'),
            ('href="../checker.md"', 'href="../concepts/diagnostics/index.html"'),
        ],
        out_dir / "tour" / "models" / "5.html": [
            ('href="../../guide.md"', 'href="../../index.html"'),
            ('href="../../semantics.md"', 'href="../../concepts/semantics/index.html"'),
            ('href="../../checker.md"', 'href="../../concepts/diagnostics/index.html"'),
            ('href="../../../examples/"', 'href="../../examples/index.html"'),
        ],
    }
    for fpath, pairs in tour_rewrites.items():
        if fpath.exists():
            txt = fpath.read_text(encoding="utf-8")
            for old, new in pairs:
                txt = txt.replace(old, new)
            fpath.write_text(txt, encoding="utf-8")
    shutil.copytree(
        ROOT / "examples",
        out_dir / "examples-src",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    # Keep raw examples/*.py accessible under /examples/<file>.py alongside examples/index.html
    examples_dir = out_dir / "examples"
    examples_dir.mkdir(exist_ok=True)
    for py_file in (ROOT / "examples").glob("*.py"):
        shutil.copy2(py_file, examples_dir / py_file.name)
    shutil.rmtree(out_dir / "examples-src")

    # Shared assets
    assets = out_dir / "assets"
    assets.mkdir(exist_ok=True)
    (assets / "docs.css").write_text(DOCS_CSS.strip() + "\n", encoding="utf-8")
    (assets / "docs.js").write_text(DOCS_JS.strip() + "\n", encoding="utf-8")

    # Render all documentation pages + build search index
    version = read_version()
    pages = build_pages(version)
    search_index: list[dict[str, str]] = []
    for i, page in enumerate(pages):
        doc_html, entries = render_page(pages, i, version)
        search_index.extend(entries)
        dest = out_dir / page_href(str(page["slug"]))
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(doc_html, encoding="utf-8")

    # Add tour entry to search index
    search_index.append(
        {
            "kind": "page",
            "title": "A Tour of Temporal Typing (Interactive WASM)",
            "section": "Interactive",
            "desc": "25 interactive lessons running real tanny + Manyan in WebAssembly.",
            "url": "tour/welcome/1.html",
            "text": "tour interactive playground wasm tanny translate tla+ tutorial",
        }
    )
    (assets / "search-index.json").write_text(json.dumps(search_index), encoding="utf-8")

    # GitHub Pages markers
    (out_dir / "CNAME").write_text(f"{DOMAIN}\n", encoding="utf-8")
    (out_dir / ".nojekyll").write_text("", encoding="utf-8")

    verify_links(out_dir)
    print(f"Built {len(pages)} documentation pages + tour into {out_dir} ({len(search_index)} search entries)")


if __name__ == "__main__":
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUT
    build(target)
