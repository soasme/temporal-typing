"""Documentation pages of the Temporal Typing site.

The home page, the examples and the benchmarks are written here; every other
page is a section of docs/*.md or a root document, so the site and the
markdown on GitHub never drift apart. A Python block followed by a
TypeScript block is one example in two languages, shown as tabs.
"""

from __future__ import annotations

import html
import posixpath
import re
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
REPO = "https://github.com/soasme/temporal-typing"


def _code(lang: str, source: str, *, title: str = "", tour: str = "") -> str:
    """Emit a fenced code placeholder rendered with syntax highlighting and Copy button."""
    attrs = f' data-lang="{html.escape(lang)}"'
    if title:
        attrs += f' data-title="{html.escape(title)}"'
    if tour:
        attrs += f' data-tour="{html.escape(tour)}"'
    return f'<pre class="code-block"{attrs}><code>{html.escape(source.strip())}</code></pre>'


def _admonition(kind: str, title: str, body_html: str) -> str:
    return (
        f'<div class="admonition {kind}">'
        f'<div class="admonition-title">{html.escape(title)}</div>'
        f'<div class="admonition-body">{body_html}</div>'
        f"</div>"
    )


# ---------------------------------------------------------------------------
# Code in several languages

PRE_RE = r'<pre class="code-block" data-lang="(python|ts|rust)"[^>]*><code>[\s\S]*?</code></pre>'
TABS_RE = re.compile(rf"{PRE_RE}(?:\s*{PRE_RE})+")


def _tabs(body: str) -> str:
    """Each run of code and terminal blocks in different languages as one example with a tab per language.

    A tab holds a language's blocks in their order: its code, then the command that runs it and what it prints.
    """

    def group(m: re.Match[str]) -> str:
        tabs: dict[str, list[str]] = {}
        for block in re.finditer(PRE_RE, m.group(0)):
            tabs.setdefault(block.group(1), []).append(block.group(0))
        if len(tabs) < 2:
            return m.group(0)
        return (
            '<div class="code-tabs">'
            + "".join(f'<div class="code-tab" data-lang="{lang}">{"".join(bs)}</div>' for lang, bs in tabs.items())
            + "</div>"
        )

    return TABS_RE.sub(group, body)


def _terminal_lang(command: str) -> str:
    """The language a command runs: its file's, else its tool's."""
    for lang, pattern in (("python", r"\.py\b|temporal_typing"), ("ts", r"\.ts\b|npx"), ("rust", r"\.rs\b|cargo")):
        if re.search(pattern, command):
            return lang
    return "text"


# ---------------------------------------------------------------------------
# Pages read from markdown: (slug, title, section, tab, description, file, heading).
# The file is under docs/; a heading takes that ## section of it, None the whole.

MD_PAGES = [
    (
        "get-started/why",
        "Why Temporal Typing",
        "Get Started",
        "get-started",
        "Why behavioural specifications belong on the code, in the language's own annotations.",
        "why.md",
        None,
    ),
    (
        "get-started/install",
        "Installation",
        "Get Started",
        "get-started",
        "Install Temporal Typing for Python from PyPI or for TypeScript from npm.",
        "../README.md",
        "Installation",
    ),
    (
        "get-started/quickstart",
        "Quick Start",
        "Get Started",
        "get-started",
        "Lamport's hour clock in Python and in TypeScript, read by the front-end and checked by Tanny.",
        "../README.md",
        "Quick start",
    ),
    (
        "guide/specifications",
        "A Specification Is a Class",
        "Guide",
        "guide",
        "State is a field, a clause is named in spec, and an action is a method.",
        "guide.md",
        "1. A specification is a class",
    ),
    (
        "guide/code",
        "Code That Is Its Own Specification",
        "Guide",
        "guide",
        "An action with a body and no predicate: the body is the transition.",
        "guide.md",
        "2. Code that is its own specification",
    ),
    (
        "guide/types",
        "Refined Types",
        "Guide",
        "guide",
        "A type narrowed by a predicate: an assumption, an invariant, a guard or an obligation by where it sits.",
        "guide.md",
        "3. Refined types",
    ),
    (
        "guide/conformance",
        "Code Checked Against Its Specification",
        "Guide",
        "guide",
        "An action with both a body and a predicate: the checker checks the body does what the predicate says.",
        "guide.md",
        "4. Code checked against its specification",
    ),
    (
        "guide/contracts",
        "Function Contracts",
        "Guide",
        "guide",
        "A function with a precondition or a postcondition, checked over the arguments its model gives.",
        "guide.md",
        "5. Function contracts",
    ),
    (
        "guide/fairness",
        "Fairness and Liveness",
        "Guide",
        "guide",
        "Temporal properties, and the fairness a system may assume of its scheduler.",
        "guide.md",
        "6. Fairness and liveness",
    ),
    (
        "guide/refinement",
        "Refinement",
        "Guide",
        "guide",
        "A mapping of one specification's state onto another's, checked behaviour by behaviour.",
        "guide.md",
        "7. Refinement",
    ),
    (
        "guide/models",
        "Models",
        "Guide",
        "guide",
        "Constants, domains, symmetry and constraints: what makes a specification finite.",
        "guide.md",
        "8. Models",
    ),
    (
        "guide/checking",
        "Checking",
        "Guide",
        "guide",
        "The front-ends, the Temporal IR, and what PASS, FAIL and ERROR mean.",
        "guide.md",
        "9. Checking",
    ),
    (
        "guide/property-tests",
        "Property Tests",
        "Guide",
        "guide",
        "The code itself, run on random behaviours as a Hypothesis state machine, each step checked.",
        "guide.md",
        "10. Property tests",
    ),
    (
        "guide/runtime-guard",
        "Runtime Guard",
        "Guide",
        "guide",
        "The clauses checked on the calls a program makes, inside a with block.",
        "guide.md",
        "11. Runtime guard",
    ),
    (
        "guide/type-checkers",
        "Type Checkers",
        "Guide",
        "guide",
        "mypy, Pyright, ty and tsc check a specification as any other code.",
        "guide.md",
        "12. Type checkers",
    ),
    (
        "reference/python",
        "Python",
        "Languages",
        "reference",
        "The declarations in Python, and the meaning of the Python a checker reads.",
        "languages/python.md",
        None,
    ),
    (
        "reference/typescript",
        "TypeScript",
        "Languages",
        "reference",
        "The declarations in TypeScript, and the meaning of the TypeScript a checker reads.",
        "languages/typescript.md",
        None,
    ),
    (
        "reference/rust",
        "Rust (experimental)",
        "Languages",
        "reference",
        "The declarations in Rust, and the meaning of its code: experimental, and not released.",
        "languages/rust.md",
        None,
    ),
    (
        "reference/blood",
        "Blood (experimental)",
        "Languages",
        "reference",
        "The declarations in Blood, and the meaning of its code: experimental, and not released.",
        "languages/blood.md",
        None,
    ),
    (
        "reference/constructs",
        "Constructs",
        "Languages",
        "reference",
        "What each front-end reads and what it refuses, with the diagnostic it gives, as its tests check it.",
        "languages/constructs.md",
        None,
    ),
    (
        "reference/semantics",
        "Semantics",
        "Reference",
        "reference",
        "What every declaration means in TLA⁺, whatever the language it is written in.",
        "semantics.md",
        None,
    ),
    (
        "reference/ir",
        "Temporal IR",
        "Reference",
        "reference",
        "The JSON document a front-end of any language gives a checker.",
        "ir.md",
        None,
    ),
    (
        "reference/checker",
        "Checker Specification",
        "Reference",
        "reference",
        "What a checker must accept, reject, check and report.",
        "checker.md",
        None,
    ),
    ("roadmap", "Roadmap", "Project", "reference", "Where Temporal Typing is going, release by release.", "../ROADMAP.md", None),
]

# Pages that moved, from where they were to where they are
REDIRECTS = {
    "concepts/specifications": "guide/specifications",
    "concepts/actions": "guide/conformance",
    "concepts/types": "guide/types",
    "concepts/contracts": "guide/contracts",
    "concepts/fairness": "guide/fairness",
    "concepts/refinement": "guide/refinement",
    "concepts/models": "guide/models",
    "concepts/semantics": "reference/semantics",
    "concepts/diagnostics": "reference/checker",
    "api/roles": "reference/python",
    "api/clauses": "reference/python",
    "api/primitives": "reference/python",
    "api/models": "reference/python",
}

FENCE_RE = re.compile(r"^(```|~~~)")
HEAD_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
LANGS = {"sh": "bash", "shell": "bash", "bash": "bash", "python": "python", "ts": "ts", "rust": "rust", "tla": "tla"}


def _anchor(text: str, seen: dict[str, int]) -> str:
    """GitHub's anchor of a heading: lowercase, punctuation dropped, spaces dashes."""
    plain = re.sub(r"[`*_]|\[([^\]]*)\]\([^)]*\)", r"\1", text)
    s = re.sub(r"[^\w\- ]", "", plain.lower()).replace(" ", "-")
    n = seen.get(s, 0)
    seen[s] = n + 1
    return f"{s}-{n}" if n else s


def _sections(name: str) -> list[tuple[str, str, list[str]]]:
    """docs/<name> as (heading, anchor, lines) per ## section, its text before the first as ("", "", lines).

    Each heading line in the lines carries its anchor as an explicit {#id}.
    """
    seen: dict[str, int] = {}
    sections: list[tuple[str, str, list[str]]] = [("", "", [])]
    fenced = False
    for line in (DOCS / name).read_text(encoding="utf-8").splitlines():
        if FENCE_RE.match(line):
            fenced = not fenced
        m = None if fenced else HEAD_RE.match(line)
        if not m:
            sections[-1][2].append(line)
            continue
        level, text = len(m.group(1)), m.group(2)
        if level == 1:
            continue
        anchor = _anchor(text, seen)
        if level == 2:
            sections.append((text, anchor, []))
        else:
            sections[-1][2].append(f"{m.group(1)} {text} {{#{anchor}}}")
    return sections


def _link_map() -> dict[tuple[str, str], tuple[str, str]]:
    """(file, anchor) to (slug, anchor) for every heading the md pages show; (file, "") to the file's first page."""
    links: dict[tuple[str, str], tuple[str, str]] = {}
    for slug, _title, _sec, _tab, _desc, name, heading in MD_PAGES:
        links.setdefault((name, ""), (slug, ""))
        for text, anchor, lines in _sections(name):
            if heading is not None and text != heading:
                continue
            if anchor:
                links[(name, anchor)] = (slug, "" if heading else anchor)
            for line in lines:
                m = re.search(r"\{#([^}]+)\}$", line)
                if m and not FENCE_RE.match(line):
                    links[(name, m.group(1))] = (slug, m.group(1))
    return links


def _href(href: str, name: str, slug: str, links: dict[tuple[str, str], tuple[str, str]]) -> str:
    """A link in docs/<name>, on the page slug, as a link of the site."""
    if re.match(r"[a-z]+:", href):
        return href
    path, _, frag = href.partition("#")
    in_repo = posixpath.normpath(posixpath.join("docs", posixpath.dirname(name), path)) if path else ""
    target = posixpath.relpath(in_repo, "docs") if path else name
    if (target, frag) in links:
        to, anchor = links[(target, frag)]
        if to == slug and anchor:
            return f"#{anchor}"
        return f"{{ROOT}}{to}/" + (f"#{anchor}" if anchor else "")
    if not path and frag:
        return f"#{frag}"
    if not target.startswith("../") and (DOCS / target).is_file():
        return "{ROOT}" + target + (f"#{frag}" if frag else "")
    return f"{REPO}/blob/main/{in_repo}" + (f"#{frag}" if frag else "")


def _md_body(slug: str, name: str, heading: str | None, links: dict[tuple[str, str], tuple[str, str]]) -> str:
    parts = []
    for text, anchor, lines in _sections(name):
        if heading is None:
            if anchor:
                parts.append(f"## {text} {{#{anchor}}}")
            parts.extend(lines)
        elif text == heading:
            # The section's heading is the page's title: its subheadings go up a level.
            parts.extend(line[1:] if line.startswith("###") and "{#" in line else line for line in lines)
    body = markdown.markdown("\n".join(parts), extensions=["tables", "fenced_code", "attr_list"])

    def code(m: re.Match[str]) -> str:
        if m.group(2):  # a command and what it prints: a terminal
            return f'<pre class="code-block" data-lang="{_terminal_lang(m.group(2))}" data-kind="terminal"><code>{m.group(2)}'
        return f'<pre class="code-block" data-lang="{LANGS.get(m.group(1) or "", "text")}"><code>'

    body = re.sub(r'<pre><code(?: class="language-([\w+-]+)")?>(\$ [^\n]*)?', code, body)
    return re.sub(r'href="([^"]+)"', lambda m: f'href="{html.escape(_href(html.unescape(m.group(1)), name, slug, links))}"', body)


def _md_pages() -> list[dict[str, object]]:
    links = _link_map()
    return [
        {
            "section": section,
            "tab": tab,
            "slug": slug,
            "title": title,
            "description": desc,
            "keywords": f"{title} {name}",
            "body": _md_body(slug, name, heading, links),
        }
        for slug, title, section, tab, desc, name, heading in MD_PAGES
    ]


# ---------------------------------------------------------------------------
# Pages written here

EXAMPLES = [
    ("hour_clock", "Hour Clock", "PASS (12 states)", "tour/welcome/1.html"),
    ("die_hard", "DieHard Water Jugs", "FAIL invariant not_solved (a 6-step solution)", "tour/basics/4.html"),
    ("bank_account", "Bank Account: Ghost State and an Action Invariant", "PASS (884 states)", "tour/code/4.html"),
    ("contracts", "Function Contracts", "PASS (integer square root, binary search, clamp)", "tour/code/5.html"),
    ("semaphore", "Counting Semaphore", "PASS (4 states, weak fairness)", "tour/code/2.html"),
    ("mutex", "Mutual Exclusion and Starvation Freedom", "PASS (20 states, strong fairness)", "tour/temporal/4.html"),
    ("two_phase_commit", "Two-Phase Commit", "PASS (160 states; 49 under symmetry)", "tour/temporal/5.html"),
    ("bounded_queue", "A Ring Buffer Refining a Bounded Queue", "PASS (45 states)", "tour/models/1.html"),
]


def _examples_page() -> str:
    parts = [
        "<p>Each example is given in Python and in TypeScript, with the same verdict in both: its file says the "
        "verdict a conforming checker must report. The Python examples run in the interactive tour.</p>",
        _admonition(
            "tip",
            "Check them all",
            "<p><code>python -m temporal_typing examples/</code> and <code>npx temporal-typing typescript/examples/</code> "
            "read every declaration; <code>tanny check examples/ typescript/examples/</code> checks the models of both.</p>",
        ),
    ]
    for stem, title, verdict, tour in EXAMPLES:
        py = (ROOT / "examples" / f"{stem}.py").read_text(encoding="utf-8")
        ts = (ROOT / "typescript" / "examples" / f"{stem}.ts").read_text(encoding="utf-8")
        parts.append(f'<h2 id="{stem.replace("_", "-")}">{html.escape(title)}</h2>')
        parts.append(
            f'<p class="example-meta"><span>Expected: <strong>{html.escape(verdict)}</strong></span> &middot; '
            f'<a href="{{ROOT}}{tour}">Try the Python in the tour &nearr;</a></p>'
        )
        parts.append(
            _code("python", py, title=f"examples/{stem}.py", tour=tour) + _code("ts", ts, title=f"typescript/examples/{stem}.ts")
        )
    return "\n".join(parts)


def _benchmarks_page() -> str:
    md = (DOCS / "benchmark.md").read_text(encoding="utf-8")
    rows = []
    measured = ""
    for line in md.splitlines():
        if line.startswith("Measured with"):
            measured = line
        elif line.startswith("| `"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if len(cells) == 3:
                rows.append(
                    f"<tr><td><code>{html.escape(cells[0].strip('`'))}</code></td>"
                    f"<td>{html.escape(cells[1])}</td>"
                    f"<td><strong>{html.escape(cells[2])}</strong></td></tr>"
                )
    table = f"<table><thead><tr><th>Case</th><th>Workload</th><th>Time</th></tr></thead><tbody>{''.join(rows)}</tbody></table>"
    bench_cmd = _code(
        "bash", "make bench        # re-measure and update docs/benchmark.md\nmake bench-check  # fail on >25% regression"
    )
    return f"""
<p>The Python front-end (<code>temporal_typing.frontend</code>) reads Python source with the standard library's <code>ast</code> module, without importing or running it, and finishes in bounded time on any input.</p>

<h2 id="front-end-timings">Front-End Timings</h2>
<p>{html.escape(measured or "Measured with make bench (bench/frontend.py).")} Each is the best of several runs; <code>make bench-check</code> fails if any case slows by more than 25%.</p>
{table}

<h2 id="running-benchmarks">Running Benchmarks Locally</h2>
{bench_cmd}

<h2 id="zero-runtime-cost">Zero Runtime Cost</h2>
<p>The declarations are passive in every language. In Python, <code>@spec</code> records its clauses in a weak-key table and returns the class untouched; in TypeScript, the decorators record nothing. A specified class costs at run time what the plain class costs.</p>
"""


def _changelog_page() -> str:
    parts = ['<p>Release history for Temporal Typing. Where it is going is the <a href="{ROOT}roadmap/">roadmap</a>.</p>']
    version = None
    items: list[str] = []

    def flush() -> None:
        if version:
            li = "".join(f"<li>{html.escape(i)}</li>" for i in items)
            parts.append(f'<h2 id="v{version.replace(".", "-")}">{html.escape(version)}</h2><ul>{li}</ul>')

    for line in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8").splitlines():
        m = re.match(r"^##\s+(.+)$", line)
        if m:
            flush()
            version, items = m.group(1).strip(), []
        elif line.startswith("* "):
            items.append(line[2:].strip())
    flush()
    return "\n".join(parts)


HOUR_CLOCK_PY = """from dataclasses import dataclass
from typing import Annotated

from temporal_typing import Action, Init, Invariant, Model, State, prime, spec


@spec(
    init=Init(lambda s: s.hr in range(1, 13)),
    type_ok=Invariant(lambda s: s.hr in range(1, 13)),
)
@dataclass
class HourClock:
    hr: State[int]

    def tick(self) -> Annotated[None, Action(lambda s: prime(s.hr) == (s.hr + 1 if s.hr != 12 else 1))]:
        self.hr = self.hr + 1 if self.hr != 12 else 1


hour_clock_model = Model(HourClock)"""

HOUR_CLOCK_TS = """import { action, init, invariant, Model, prime, range, spec, type State } from "temporal-typing";

@spec({
  init: init((s: HourClock) => range(1, 13).includes(s.hr)),
  typeOk: invariant((s: HourClock) => 1 <= s.hr && s.hr <= 12),
})
export class HourClock {
  hr!: State<number>;

  @action((s: HourClock) => prime(s.hr) === (s.hr !== 12 ? s.hr + 1 : 1))
  tick(): void {
    this.hr = this.hr !== 12 ? this.hr + 1 : 1;
  }
}

export const hourClockModel = new Model(HourClock);"""

HOUR_CLOCK_TLA = """---- MODULE HourClock ----
EXTENDS Integers
VARIABLE hr

HCini == hr \\in (1 .. 12)
HCnxt == hr' = IF hr # 12 THEN hr + 1 ELSE 1
HC    == HCini /\\ [][HCnxt]_hr

TypeOK == hr \\in (1 .. 12)
===="""


def _home_page() -> str:
    install = _code(
        "bash",
        "pip install temporal-typing    # Python 3.10 or later, no dependencies\n"
        "npm install temporal-typing    # TypeScript 5 or later, Node 22 or later\n"
        "uv tool install tanny          # a model checker of both, with no JVM",
    )
    check_py = _code(
        "bash",
        "$ python -m temporal_typing examples/hour_clock.py\n"
        "examples/hour_clock.py:31: hour_clock_model: HourClock; 1 action; invariants type_ok\n"
        "1 file: 1 specification, 0 contracts, 1 model; 0 errors, 0 warnings\n\n"
        "$ tanny check examples/hour_clock.py\n"
        "PASS examples/hour_clock.py::hour_clock_model  12 states",
        title="Python",
    )
    check_ts = _code(
        "bash",
        "$ npx temporal-typing typescript/examples/hour_clock.ts\n"
        "typescript/examples/hour_clock.ts:23: hourClockModel: HourClock; 1 action; invariants typeOk\n"
        "1 file: 1 specification, 0 contracts, 1 model; 0 errors, 0 warnings\n\n"
        "$ tanny check typescript/examples/hour_clock.ts\n"
        "PASS typescript/examples/hour_clock.ts::hourClockModel  12 states",
        title="TypeScript",
    )
    return f"""
<p class="lead"><strong>Behavioural specifications for Python and TypeScript, written in the language's own types and annotations.</strong>
A type system says what values a program takes and gives. Temporal Typing says how its state may change: invariants,
actions, contracts, fairness, temporal properties and refinement, with the semantics of
<a href="https://lamport.azurewebsites.net/tla/tla.html" target="_blank" rel="noopener">TLA⁺</a>.</p>

<ul class="plain-points">
  <li><strong>Plain code.</strong> A specified class runs as it did, at no cost, and mypy, Pyright, ty and <code>tsc</code> check it as any other class.</li>
  <li><strong>TLA⁺ semantics.</strong> Every declaration has one meaning in TLA⁺, whatever the language, checked by <a href="https://github.com/soasme/tanny" target="_blank" rel="noopener">Tanny</a>.</li>
  <li><strong>One checker for every language.</strong> Each front-end writes the same <a href="{{ROOT}}reference/ir/">Temporal IR</a>.</li>
</ul>

<p class="quick-links">
  <a href="{{ROOT}}get-started/quickstart/">Quick Start &rarr;</a> &middot;
  <a href="{{ROOT}}guide/specifications/">Guide &rarr;</a> &middot;
  <a href="{{ROOT}}tour/welcome/1.html">Interactive Tour (Python, WASM) &rarr;</a> &middot;
  <a href="{{ROOT}}examples/">Examples</a>
</p>

<h2 id="install">Installation</h2>
{install}

<h2 id="at-a-glance">At a Glance</h2>
<p>The first specification in Leslie Lamport's <em>Specifying Systems</em> is an hour clock showing only the hour from 1 to 12. In Python, in TypeScript, and in TLA⁺:</p>
{_code("python", HOUR_CLOCK_PY, tour="tour/welcome/1.html")}{_code("ts", HOUR_CLOCK_TS)}
{_code("tla", HOUR_CLOCK_TLA, title="The same in TLA⁺")}

<p>Read it with the language's front-end, and check it with Tanny:</p>
{check_py}
{check_ts}

<h2 id="vocabulary-summary">The Declarations</h2>
<table>
  <thead><tr><th></th><th>Python</th><th>TypeScript</th></tr></thead>
  <tbody>
    <tr><td><strong>Roles</strong></td><td><code>State[T]</code>, <code>Constant[T]</code>, <code>Ghost[T]</code>, <code>Pure[T]</code>, <code>Annotated[T, Where(p)]</code></td><td><code>State&lt;T&gt;</code>, <code>Constant&lt;T&gt;</code>, <code>Ghost&lt;T&gt;</code>, <code>Pure&lt;T&gt;</code>, <code>Where&lt;T, typeof p&gt;</code></td></tr>
    <tr><td><strong>Class clauses</strong></td><td><code>Assume</code>, <code>Init</code>, <code>Invariant</code>, <code>ActionInvariant</code>, <code>Property</code>, <code>Fairness</code></td><td><code>assume</code>, <code>init</code>, <code>invariant</code>, <code>actionInvariant</code>, <code>property</code>, <code>fairness</code></td></tr>
    <tr><td><strong>Method clauses</strong></td><td><code>Action</code>, <code>Requires</code>, <code>Ensures</code>, <code>Modifies</code>, <code>Refines[A]</code></td><td><code>@action</code>, <code>@requires</code>, <code>@ensures</code>, <code>@modifies</code>, <code>@refines(A)</code></td></tr>
    <tr><td><strong>Primitives</strong></td><td><code>prime</code>, <code>unchanged</code>, <code>enabled</code>, <code>leads_to</code>, <code>weak_fairness</code>, …</td><td><code>prime</code>, <code>unchanged</code>, <code>enabled</code>, <code>leadsTo</code>, <code>weakFairness</code>, …</td></tr>
    <tr><td><strong>Models</strong></td><td><code>Model</code>, <code>ModelValue</code>, <code>Symmetry</code></td><td><code>Model</code>, <code>ModelValue</code>, <code>symmetry</code></td></tr>
  </tbody>
</table>
<p>The whole of each: <a href="{{ROOT}}reference/python/">Python</a>, <a href="{{ROOT}}reference/typescript/">TypeScript</a>. A front-end for <a href="{{ROOT}}reference/rust/">Rust</a> is experimental.</p>

<h2 id="next-steps">Where to Start</h2>
<ul>
  <li><strong>Learning by doing?</strong> Take <a href="{{ROOT}}tour/welcome/1.html">A Tour of Temporal Typing</a>: 25 lessons in Python, running Tanny in your browser.</li>
  <li><strong>Ready to write one?</strong> Read the <a href="{{ROOT}}guide/specifications/">Guide</a>, every example of it in Python and TypeScript.</li>
  <li><strong>Want the formal details?</strong> Read the <a href="{{ROOT}}reference/semantics/">Semantics</a> and the <a href="{{ROOT}}reference/checker/">Checker Specification</a>.</li>
</ul>
"""


def build_pages(version: str) -> list[dict[str, object]]:
    """Return all documentation pages grouped by section."""
    del version  # the pages name no version
    md = {str(p["slug"]): p for p in _md_pages()}
    home: dict[str, object] = {
        "section": "Get Started",
        "tab": "get-started",
        "slug": "",
        "title": "Temporal Typing",
        "description": "Behavioural specifications for Python and TypeScript, written in the language's own types and annotations, with the semantics of TLA+.",
        "keywords": "temporal typing tla+ formal verification python typescript specification tanny model checking",
        "body": _home_page(),
    }
    examples: dict[str, object] = {
        "section": "Examples",
        "tab": "examples",
        "slug": "examples",
        "title": "Examples",
        "description": "Eight specifications, each in Python and in TypeScript, with the verdict a checker owes it.",
        "keywords": "examples hour_clock die_hard bank_account bounded_queue contracts mutex semaphore two_phase_commit",
        "body": _examples_page(),
    }
    benchmarks: dict[str, object] = {
        "section": "Project",
        "tab": "reference",
        "slug": "benchmarks",
        "title": "Benchmarks",
        "description": "The Python front-end's timings, and the declarations' cost at run time: none.",
        "keywords": "benchmarks performance speed timing front-end",
        "body": _benchmarks_page(),
    }
    changelog: dict[str, object] = {
        "section": "Project",
        "tab": "reference",
        "slug": "changelog",
        "title": "Changelog",
        "description": "Release history for Temporal Typing.",
        "keywords": "changelog releases version",
        "body": _changelog_page(),
    }
    order = [home, *(md[s] for s in md if not s.startswith(("reference/", "roadmap"))), examples]
    order += [md[s] for s in md if s.startswith("reference/")]
    order += [md["roadmap"], benchmarks, changelog]
    for page in order:
        page["body"] = _tabs(str(page["body"]))
    return order
