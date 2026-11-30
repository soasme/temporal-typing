"""Documentation page content for the Temporal Typing documentation site."""

from __future__ import annotations

import html
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Navigation structure: (section_id, section_title, top_tab_id, pages)
# Each page: dict(slug, title, description, keywords, tour_link?, body)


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


def _api(
    anchor: str,
    signature: str,
    summary_html: str,
    *,
    badge: str = "",
    tla: str = "",
    params: list[tuple[str, str, str]] | None = None,
    example: str = "",
) -> str:
    badge_html = f'<span class="api-badge">{html.escape(badge)}</span>' if badge else ""
    tla_html = f'<span class="api-tla">TLA⁺: <code>{html.escape(tla)}</code></span>' if tla else ""
    meta_html = f'<div class="api-meta">{badge_html}{tla_html}</div>' if (badge_html or tla_html) else ""
    params_html = ""
    if params:
        rows = "".join(
            f"<tr><td><code>{html.escape(n)}</code></td><td><code>{html.escape(t)}</code></td><td>{d}</td></tr>"
            for n, t, d in params
        )
        params_html = f'<table class="param-table"><thead><tr><th>Parameter</th><th>Type</th><th>Description</th></tr></thead><tbody>{rows}</tbody></table>'
    ex_html = _code("python", example) if example else ""
    return (
        f'<section class="api-card" id="{html.escape(anchor)}">'
        f'<h3 id="{html.escape(anchor)}-sig" data-toc-label="{html.escape(anchor)}" data-toc-id="{html.escape(anchor)}">'
        f"<code>{html.escape(signature)}</code>"
        f'<a class="anchor" href="#{html.escape(anchor)}" aria-label="Link to {html.escape(anchor)}">#</a>'
        f"</h3>"
        f"{meta_html}"
        f'<div class="api-body">{summary_html}{params_html}{ex_html}</div>'
        f"</section>"
    )


def _load_examples_page() -> str:
    examples_meta = [
        ("hour_clock.py", "Hour Clock", "PASS (12 states)", "tour/welcome/1.html"),
        ("die_hard.py", "DieHard Water Jugs", "FAIL invariant not_solved (6-step solution)", "tour/basics/4.html"),
        ("bank_account.py", "Bank Account (Ghost State & ActionInvariant)", "PASS (884 states)", "tour/code/4.html"),
        ("contracts.py", "Function Contracts", "PASS (sqrt, binary_search, clamp)", "tour/code/5.html"),
        ("semaphore.py", "Counting Semaphore", "PASS (4 states, weak fairness)", "tour/code/2.html"),
        ("mutex.py", "Mutual Exclusion & Starvation Freedom", "PASS (20 states, strong fairness)", "tour/temporal/4.html"),
        ("two_phase_commit.py", "Two-Phase Commit", "PASS (160 states / 49 symmetry)", "tour/temporal/5.html"),
        ("bounded_queue.py", "Bounded Queue & Ring Buffer Refinement", "PASS (45 states, Refines)", "tour/models/1.html"),
    ]
    parts = [
        "<p>Every example in <code>examples/</code> is a runnable, type-checked Python module whose docstring declares the exact verdicts a conforming checker must report.</p>",
        _admonition(
            "tip",
            "Run all examples locally or in your browser",
            "<p>Run <code>python -m temporal_typing examples/</code> to validate every declaration, or <code>tanny check examples/</code> to model-check all 12 models. Click <strong>Try in Tour ↗</strong> on any example below to run it directly in WebAssembly.</p>",
        ),
    ]
    for fname, title, verdict, tour_href in examples_meta:
        src = (ROOT / "examples" / fname).read_text(encoding="utf-8")
        anchor = fname.replace(".py", "").replace("_", "-")
        parts.append(f'<h2 id="{anchor}">{html.escape(title)}</h2>')
        parts.append(
            f'<p class="example-meta"><span>File: <code>examples/{html.escape(fname)}</code></span> &middot; '
            f"<span>Expected: <strong>{html.escape(verdict)}</strong></span> &middot; "
            f'<a href="{{ROOT}}{tour_href}">Try in interactive Tour &nearr;</a></p>'
        )
        parts.append(_code("python", src, title=f"examples/{fname}", tour=tour_href))
    return "\n".join(parts)


def _load_benchmarks_page() -> str:
    md = (ROOT / "docs" / "benchmark.md").read_text(encoding="utf-8")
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
<p>The shared front-end (<code>temporal_typing.frontend</code>) reads Python source with the standard library <code>ast</code> module without importing or executing user code, and completes in bounded time on any input.</p>

<h2 id="front-end-timings">Front-End Timings</h2>
<p>{html.escape(measured or "Measured with make bench (bench/frontend.py).")} Each measurement is the best of several runs; <code>make bench-check</code> fails if any case regresses by more than 25%.</p>
{table}

<h2 id="running-benchmarks">Running Benchmarks Locally</h2>
{bench_cmd}

<h2 id="zero-runtime-cost">Zero Runtime Cost</h2>
<p>Decorating a class with <code>@spec</code> records its clauses in a weak-key table (<code>clauses_of(cls)</code>) and returns the class untouched. Predicates are never evaluated at runtime: instantiating a class and calling its methods has identical cost to plain Python.</p>
"""


def _load_changelog_page() -> str:
    cl = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    sections = []
    cur_ver = None
    cur_items: list[str] = []
    for line in cl.splitlines():
        m = re.match(r"^##\s+(.+)$", line)
        if m:
            if cur_ver:
                sections.append((cur_ver, cur_items))
            cur_ver = m.group(1).strip()
            cur_items = []
        elif line.startswith("* "):
            cur_items.append(line[2:].strip())
    if cur_ver:
        sections.append((cur_ver, cur_items))

    parts = [
        "<p>Release history for <code>temporal-typing</code>, plus the path toward <code>1.0.0</code> from <code>ROADMAP.md</code>.</p>",
        '<h2 id="releases">Releases</h2>',
    ]
    for ver, items in sections:
        anchor = "v" + ver.replace(".", "-")
        li = "".join(f"<li>{html.escape(i)}</li>" for i in items)
        parts.append(f'<h3 id="{anchor}">{html.escape(ver)}</h3><ul>{li}</ul>')

    parts.append(
        """
<h2 id="roadmap">Roadmap to 1.0.0</h2>
<p><code>temporal-typing</code> is currently in <strong>Alpha</strong>: the declarations, TLA⁺ semantics, front-end, conformance suite, and <a href="https://github.com/soasme/tanny" target="_blank" rel="noopener">Tanny</a> model checker are working together end-to-end. The public API will freeze at <code>1.0.0</code> once real-world usage confirms the declaration vocabulary needs no further breaking changes.</p>
<ul>
  <li><strong>0.3.0:</strong> Shared front-end, conformance suite, <code>@spec</code> off-the-type design, and checker specification.</li>
  <li><strong>0.4.0:</strong> Layered front-end architecture enforced by tests, unified vocabulary &amp; diagnostic codes.</li>
  <li><strong>0.5.0:</strong> Single IR path, <code>duplicate-module</code> checks, <code>@dataclass(slots=True)</code> ordering checks, and <code>typing_extensions</code> validation.</li>
  <li><strong>0.6.0:</strong> Reference Python checker (<code>tests/reference.py</code>), TLA⁺ models of verdict semantics, and Lamport's HourClock example.</li>
  <li><strong>1.0.0:</strong> Frozen declaration API backed by full checker conformance.</li>
</ul>
"""
    )
    return "\n".join(parts)


def build_pages(version: str) -> list[dict[str, object]]:
    """Return all documentation pages grouped by section."""
    hour_clock_tla = _code(
        "tla",
        "---- MODULE HourClock ----\n"
        "EXTENDS Integers\n"
        "VARIABLE hr\n\n"
        "HCini == hr \\in (1 .. 12)\n"
        "HCnxt == hr' = IF hr # 12 THEN hr + 1 ELSE 1\n"
        "HC    == HCini /\\ [][HCnxt]_hr\n\n"
        "TypeOK == hr \\in (1 .. 12)\n"
        "====",
        title="Equivalent TLA⁺",
    )
    return [
        # =====================================================================
        # SECTION 1: GET STARTED
        # =====================================================================
        {
            "section": "Get Started",
            "tab": "get-started",
            "slug": "",
            "title": "Welcome to Temporal Typing",
            "description": "Behavioural specifications for Python, written as type annotations with the semantics of TLA+.",
            "keywords": "temporal-typing tla+ formal verification python typing specification tanny manyan",
            "body": f"""
<div class="hero-banner">
  <div class="hero-eyebrow">temporal-typing {html.escape(version)} &middot; Python 3.10+ &middot; Zero dependencies</div>
  <p class="hero-lead"><strong>Behavioural specifications for Python, written as type annotations.</strong>
  <code>typing</code> says what <em>values</em> a program takes and gives; <code>temporal-typing</code>
  says how its <em>state may change</em> — invariants, actions, conformance, contracts, fairness,
  temporal properties, and refinement, with the semantics of
  <a href="https://lamport.azurewebsites.net/tla/tla.html" target="_blank" rel="noopener">TLA⁺</a>.</p>
  <div class="hero-cta">
    <a class="cta-btn primary" href="{{ROOT}}get-started/quickstart/">Quick Start &rarr;</a>
    <a class="cta-btn secondary" href="{{ROOT}}tour/welcome/1.html">Interactive Tour (WASM) &nearr;</a>
    <a class="cta-btn ghost" href="{{ROOT}}api/roles/">API Reference</a>
  </div>
</div>

<div class="feature-grid">
  <div class="feature-card">
    <h3>Plain Python, Zero Cost</h3>
    <p>Declarations are passive. A specified class runs as ordinary Python with zero runtime overhead, and <code>mypy --strict</code> and Pyright check it like any other class.</p>
  </div>
  <div class="feature-card">
    <h3>Spec &amp; Code Stay in Sync</h3>
    <p>Give an action both a predicate and a Python body, and a checker verifies conformance in every reachable state — preventing silent spec-to-code drift.</p>
  </div>
  <div class="feature-card">
    <h3>Exact TLA⁺ Semantics</h3>
    <p>Every declaration maps directly to TLA⁺ (<code>Init &and; &#9633;[Next]<sub>vars</sub> &and; Fairness</code>), checked by <a href="https://github.com/soasme/tanny" target="_blank" rel="noopener">Tanny</a> and <a href="https://github.com/soasme/manyan" target="_blank" rel="noopener">Manyan</a> with Python-level counterexamples.</p>
  </div>
  <div class="feature-card">
    <h3>Shared Front-End</h3>
    <p>Zero runtime dependencies. <code>python -m temporal_typing</code> parses and validates declarations statically without importing or executing your code.</p>
  </div>
</div>

<h2 id="at-a-glance">At a Glance</h2>
<p>The first specification in Leslie Lamport's <em>Specifying Systems</em> is an hour clock showing only the hour from 1 to 12:</p>

<div class="two-col">
<div>
{
                _code(
                    "python",
                    '''from dataclasses import dataclass
from typing import Annotated

from temporal_typing import Action, Init, Invariant, Model, State, prime, spec


@spec(
    init=Init(lambda s: s.hr in range(1, 13)),
    type_ok=Invariant(lambda s: s.hr in range(1, 13)),
)
@dataclass
class HourClock:
    hr: State[int]

    def tick(self) -> Annotated[
        None,
        Action(lambda s: prime(s.hr) == (s.hr + 1 if s.hr != 12 else 1)),
    ]:
        self.hr = self.hr + 1 if self.hr != 12 else 1


hour_clock_model = Model(HourClock)''',
                    title="hour_clock.py",
                    tour="tour/welcome/1.html",
                )
            }
</div>
<div>
{hour_clock_tla}
</div>
</div>

<p>Run the front-end validator or model-check it with <a href="https://github.com/soasme/tanny" target="_blank" rel="noopener">tanny</a>:</p>
{
                _code(
                    "bash",
                    '''$ python -m temporal_typing examples/hour_clock.py
examples/hour_clock.py:31: hour_clock_model: HourClock; 1 action; invariants type_ok
1 file: 1 specification, 0 contracts, 1 model; 0 errors, 0 warnings

$ tanny check examples/hour_clock.py
PASS examples/hour_clock.py::hour_clock_model  12 states''',
                )
            }

<h2 id="vocabulary-summary">The Declaration Vocabulary</h2>
<table>
  <thead><tr><th>Group</th><th>Declarations</th><th>Learn More</th></tr></thead>
  <tbody>
    <tr><td><strong>Roles</strong></td><td><code>Constant[T]</code>, <code>State[T]</code>, <code>Ghost[T]</code>, <code>Pure[T]</code>, <code>Annotated[T, Where(p)]</code></td><td><a href="{{ROOT}}api/roles/">Roles API</a></td></tr>
    <tr><td><strong>Class clauses</strong> (<code>@spec</code>)</td><td><code>Assume</code>, <code>Init</code>, <code>Invariant</code>, <code>ActionInvariant</code>, <code>Property</code>, <code>Fairness</code></td><td><a href="{{ROOT}}api/clauses/">Clauses API</a></td></tr>
    <tr><td><strong>Method clauses</strong></td><td><code>Action</code>, <code>Requires</code>, <code>Ensures</code>, <code>Modifies</code>, <code>Refines[A]</code></td><td><a href="{{ROOT}}concepts/actions/">Actions &amp; Conformance</a></td></tr>
    <tr><td><strong>Primitives</strong></td><td><code>prime</code>, <code>unchanged</code>, <code>enabled</code>, <code>implies</code>, <code>choose</code>, <code>always</code>, <code>eventually</code>, <code>leads_to</code>, <code>weak_fairness</code>, <code>strong_fairness</code></td><td><a href="{{ROOT}}api/primitives/">Primitives API</a></td></tr>
    <tr><td><strong>Models</strong></td><td><code>Model</code>, <code>ModelValue</code>, <code>Symmetry</code></td><td><a href="{{ROOT}}concepts/models/">Models &amp; Domains</a></td></tr>
  </tbody>
</table>

<h2 id="next-steps">Where to Start</h2>
<ul>
  <li><strong>Prefer hands-on learning?</strong> Take <a href="{{ROOT}}tour/welcome/1.html">A Tour of Temporal Typing</a> — 25 interactive lessons running real <code>tanny</code> WebAssembly in your browser.</li>
  <li><strong>Ready to install?</strong> Follow <a href="{{ROOT}}get-started/install/">Installation</a> and the <a href="{{ROOT}}get-started/quickstart/">Quick Start</a>.</li>
  <li><strong>Want the formal details?</strong> Read <a href="{{ROOT}}concepts/semantics/">TLA⁺ Semantics &amp; Levels</a> and <a href="{{ROOT}}concepts/diagnostics/">Checker Spec &amp; Diagnostics</a>.</li>
</ul>
""",
        },
        {
            "section": "Get Started",
            "tab": "get-started",
            "slug": "get-started/why",
            "title": "Why Temporal Typing?",
            "description": "Why behavioural specifications belong directly on Python classes alongside static types.",
            "keywords": "why motivation drift tla+ mypy static typing formal methods",
            "body": f"""
<p>Static type checkers like <code>mypy</code> and Pyright eliminate whole classes of bugs by verifying what <em>values</em> flow into and out of functions. Yet many of the hardest bugs in software are not value-shape bugs — they are <strong>state-evolution bugs</strong>:</p>
<ul>
  <li>A bank account balance dropping below its credit limit after a sequence of withdrawals.</li>
  <li>A lock or queue starving a waiting process under contention.</li>
  <li>A circular ring buffer wrapping its head index off by one after a push/pop sequence.</li>
  <li>A transaction manager committing before every resource manager has prepared.</li>
</ul>

<h2 id="the-drift-problem">Solving Spec-to-Code Drift</h2>
<p>Formal specification languages like TLA⁺ excel at finding these bugs before production — but an external <code>.tla</code> file lives apart from the implementation. As the Python code evolves, the specification and the code silently drift apart.</p>
<p><code>temporal-typing</code> puts the specification <strong>directly on the Python class</strong> using standard <code>typing.Annotated</code> metadata:</p>
<ul>
  <li><strong>One source of truth:</strong> When an action has both an <code>Action(...)</code> predicate and a Python body, a checker verifies that the body conforms to the predicate in every reachable state.</li>
  <li><strong>No separate language to learn first:</strong> Predicates and bodies use Python syntax with exact Python semantics (<code>//</code>, 0-based indexing, comprehensions, <code>frozenset</code>, <code>dict</code>).</li>
  <li><strong>Incremental adoption:</strong> Start with a single <code>Invariant</code> on a <code>@dataclass</code> using <code>Action()</code>, then add <code>Requires</code>, <code>Ensures</code>, <code>Ghost</code> state, <code>Fairness</code>, or <code>Refines[A]</code> as needed.</li>
</ul>

<h2 id="comparison">How It Compares</h2>
<table>
  <thead><tr><th>Tooling</th><th>Checks</th><th>Runtime Cost</th><th>Counterexamples</th></tr></thead>
  <tbody>
    <tr><td><code>typing</code> + <code>mypy</code> / Pyright</td><td>Value shapes &amp; interfaces</td><td>Zero</td><td>Static type errors</td></tr>
    <tr><td>Unit &amp; property tests</td><td>Sampled inputs &amp; traces</td><td>Test-time</td><td>Random / hand-written cases</td></tr>
    <tr><td>Standalone TLA⁺ + TLC</td><td>Exhaustive state machines &amp; liveness</td><td>Zero (separate file)</td><td>TLA⁺ traces (can drift from code)</td></tr>
    <tr><td><strong><code>temporal-typing</code> + <code>tanny</code></strong></td><td>Exhaustive state machines, liveness, contracts &amp; code conformance</td><td>Zero (passive annotations)</td><td>Shortest Python-level traces</td></tr>
  </tbody>
</table>

<h2 id="one-design-rule">The Core Design Rule</h2>
{_admonition("important", "Never report PASS for a check not made", '<p>Every rule in the <a href="{ROOT}concepts/diagnostics/">Checker Specification</a> follows one principle: a checker never guesses a domain, skips an unresolved import, or reports <code>PASS</code> for a construct it cannot give its exact Python meaning to. If something cannot be checked, it is an explicit <code>ERROR</code>.</p>')}
""",
        },
        {
            "section": "Get Started",
            "tab": "get-started",
            "slug": "get-started/install",
            "title": "Installation",
            "description": "Install temporal-typing and the tanny model checker on Python 3.10+.",
            "keywords": "install pip uv tanny mypy pyright python 3.10",
            "body": f"""
<p><code>temporal-typing</code> requires <strong>Python 3.10 or later</strong> and has <strong>zero runtime dependencies</strong>.</p>

<h2 id="install-library">1. Install <code>temporal-typing</code></h2>
<p>Add the declaration library to your project:</p>
{
                _code(
                    "bash",
                    '''pip install temporal-typing
# or with uv:
uv add temporal-typing''',
                )
            }

<p>This gives you all annotations (<code>@spec</code>, <code>State</code>, <code>Action</code>, <code>Model</code>, …) and the shared static front-end validator CLI:</p>
{_code("bash", "python -m temporal_typing path/to/spec.py")}

<h2 id="install-tanny">2. Install a Model Checker (<code>tanny</code>)</h2>
<p>Just as <code>typing</code> declares types and leaves checking to <code>mypy</code>, <code>temporal-typing</code> declares behaviour and leaves model checking to a checker. <a href="https://github.com/soasme/tanny" target="_blank" rel="noopener">Tanny</a> is the reference static model checker, written in Rust with <a href="https://github.com/soasme/manyan" target="_blank" rel="noopener">Manyan</a> embedded in-process (no JVM required):</p>
{
                _code(
                    "bash",
                    '''# Install globally with uv (recommended):
uv tool install tanny

# Or run without installing:
uvx tanny check path/to/spec.py

# Or install into a virtual environment:
pip install tanny''',
                )
            }

{
                _admonition(
                    "note",
                    "python -m temporal_typing vs tanny",
                    "<p><code>python -m temporal_typing</code> runs <strong>Stage 1 only</strong> (static well-formedness, levels, bindings, domains). <code>tanny check</code> runs the <strong>full pipeline</strong> (Read &rarr; Translate to TLA⁺ &rarr; Model Check with Manyan &rarr; Report verdicts and Python counterexample traces).</p>",
                )
            }

<h2 id="type-checkers">3. Static Type Checkers</h2>
<p><code>temporal-typing</code> ships a <code>py.typed</code> marker (PEP 561). Both <code>mypy --strict</code> and Pyright understand specified classes out of the box with no plugins required.</p>
{
                _admonition(
                    "tip",
                    "Pyright strict mode",
                    "<p>In Pyright's strict mode, prefer named module-level predicate functions over inline <code>lambda</code> expressions when Pyright cannot infer lambda parameter types.</p>",
                )
            }

<h2 id="ci-integration">4. CI Integration</h2>
<p>Add a check step to GitHub Actions (both tools return standard exit codes: <code>0</code> pass, <code>1</code> check failure, <code>2</code> error):</p>
{
                _code(
                    "yaml",
                    '''- name: Validate and model-check temporal specs
  run: |
    uv run python -m temporal_typing src/
    uvx tanny check src/''',
                )
            }
""",
        },
        {
            "section": "Get Started",
            "tab": "get-started",
            "slug": "get-started/quickstart",
            "title": "Quick Start",
            "description": "Write, validate, model-check, and break your first specification in five minutes.",
            "keywords": "quickstart tutorial hourclock counter tanny check translate",
            "body": f"""
<p>This walkthrough builds a bounded counter, checks that its Python implementation conforms to its specification, and demonstrates how a checker catches a bug with a counterexample trace.</p>

<h2 id="write-a-spec">1. Write a Specification on a Dataclass</h2>
<p>Save the following as <code>counter.py</code>:</p>
{
                _code(
                    "python",
                    '''from dataclasses import dataclass
from typing import Annotated

from temporal_typing import Action, Invariant, Model, Requires, State, prime, spec


@spec(bounded=Invariant(lambda s: 0 <= s.x <= 5))
@dataclass
class Counter:
    x: State[int] = 0

    def increment(self) -> Annotated[
        None,
        Requires(lambda s: s.x < 5),
        Action(lambda s: prime(s.x) == s.x + 1),
    ]:
        self.x += 1

    def reset(self) -> Annotated[
        None,
        Action(lambda s: prime(s.x) == 0),
    ]:
        self.x = 0


counter_model = Model(Counter)''',
                    title="counter.py",
                    tour="tour/code/1.html",
                )
            }

<p>Notice three things:</p>
<ul>
  <li><code>x: State[int] = 0</code> declares a state variable whose class-level default defines the initial state <code>Init</code>.</li>
  <li><code>@spec(bounded=Invariant(...))</code> declares a safety invariant checked in every reachable state.</li>
  <li><code>increment</code> has <em>both</em> an <code>Action(...)</code> predicate and a Python body — declaring a conformance obligation that the body matches the predicate.</li>
</ul>

<h2 id="validate-frontend">2. Validate with the Front-End</h2>
{
                _code(
                    "bash",
                    '''$ python -m temporal_typing counter.py
counter.py:26: counter_model: Counter; 2 actions; invariants bounded
1 file: 1 specification, 0 contracts, 1 model; 0 errors, 0 warnings''',
                )
            }

<h2 id="model-check">3. Model-Check with Tanny</h2>
{
                _code(
                    "bash",
                    '''$ tanny check counter.py
PASS counter.py::counter_model  6 states''',
                )
            }

<h2 id="inspect-tla">4. Inspect the Generated TLA⁺</h2>
{_code("bash", '''$ tanny translate counter.py counter_model''')}
<p><code>tanny translate</code> prints the exact <code>Main.tla</code> module and <code>Main.cfg</code> passed to Manyan. You can also try this live in your browser with the <strong>Translate to TLA⁺</strong> button in the <a href="{{ROOT}}tour/welcome/1.html">Interactive Tour</a>.</p>

<h2 id="catch-a-bug">5. Catch Code/Spec Drift</h2>
<p>Suppose someone later changes <code>self.x += 1</code> to <code>self.x += 2</code> in <code>increment</code> without updating the specification. Running <code>tanny check counter.py</code> immediately catches the mismatch:</p>
{
                _code(
                    "text",
                    '''FAIL counter.py::counter_model  conformance increment
    1. init: x=0
    2. increment(): x=2''',
                )
            }
<p>And because <code>Counter</code> is plain Python, <code>Counter().increment()</code> still runs with zero overhead and type-checks under <code>mypy --strict</code>.</p>
""",
        },
        # =====================================================================
        # SECTION 2: CONCEPTS
        # =====================================================================
        {
            "section": "Concepts",
            "tab": "concepts",
            "slug": "concepts/specifications",
            "title": "Specifications & State",
            "description": "Classes as state machines: Constant, State, Ghost, @spec clauses, Init defaults, and inheritance.",
            "keywords": "spec class protocol dataclass state constant ghost init defaults inheritance mro",
            "body": f"""
<p>A <strong>specification</strong> is a Python class — a plain class, a <code>@dataclass</code>, a <code>typing.Protocol</code>, or a <code>Generic</code>. Its fields declare constants and state variables, <code>@spec(...)</code> attaches class-level clauses, and its methods declare actions, pure operators, and refinement mappings.</p>

<h2 id="field-roles">Field Roles</h2>
<table>
  <thead><tr><th>Annotation</th><th>TLA⁺</th><th>Meaning</th></tr></thead>
  <tbody>
    <tr><td><code>c: Constant[T]</code></td><td><code>CONSTANT c</code></td><td>Fixed by the <code>Model</code>; identical in every state. Cannot be written by any action body.</td></tr>
    <tr><td><code>v: State[T]</code></td><td><code>VARIABLE v</code></td><td>Mutable state variable kept by the implementation and included in <code>vars</code>.</td></tr>
    <tr><td><code>g: Ghost[T]</code></td><td><code>VARIABLE g</code></td><td>Specification-only state variable (e.g., an audit history or prophecy). Included in <code>vars</code>; method bodies need not maintain it.</td></tr>
  </tbody>
</table>

{
                _admonition(
                    "warning",
                    "Decorator ordering with @dataclass(slots=True)",
                    "<p>Always place <code>@spec(...)</code> <strong>above</strong> <code>@dataclass(...)</code>. Putting <code>@dataclass(slots=True)</code> above <code>@spec</code> replaces the class object after <code>@spec</code> runs and is rejected as <code>misplaced-clause</code>.</p>",
                )
            }

<h2 id="class-clauses">Class Clauses in <code>@spec(...)</code></h2>
<p>Every keyword argument to <code>@spec(...)</code> names a clause. The clause's predicate takes a single parameter <code>s</code> representing the state:</p>
{
                _code(
                    "python",
                    '''@spec(
    valid_owner=Assume(lambda s: s.owner != ""),
    init=Init(lambda s: s.balance == 0 and s.ledger == ()),
    within_limit=Invariant(lambda s: s.balance >= -s.credit_limit),
    ledger_append_only=ActionInvariant(lambda s: prime(s.ledger)[: len(s.ledger)] == s.ledger),
    fair=Fairness(lambda s: weak_fairness(s.release())),
    progress=Property(lambda s: leads_to(s.available == 0, s.available > 0)),
)''',
                    tour="tour/code/4.html",
                )
            }
<p><code>@spec</code> stores clauses externally (retrievable via <code>clauses_of(cls)</code>) and adds nothing to the class's attributes or type, so a <code>Protocol</code> keeps only its declared members.</p>

<h2 id="initial-states">Initial States &amp; Defaults</h2>
<p>The initial-state predicate <code>Init</code> is the conjunction of:</p>
<ol>
  <li>Every <code>Init(lambda s: ...)</code> clause in <code>@spec</code>.</li>
  <li>Every class-level or dataclass default on a <code>State</code> or <code>Ghost</code> field (<code>x: State[int] = 0</code> means <code>s.x == 0</code>).</li>
</ol>
<p><code>__init__</code> is ordinary Python and <strong>does not</strong> participate in <code>Init</code>. A concrete specification variable with no default and no <code>Init</code> clause mentioning it is rejected with <code>no-init</code>. An <code>Init</code> clause may permit multiple initial values (e.g., <code>s.hr in range(1, 13)</code>), exploring from every starting state.</p>

<h2 id="inheritance">Inheritance (Composition, Not Refinement)</h2>
<p>A subclass inherits the declarations and clauses of its bases in Python's Method Resolution Order (MRO). A method overriding a base action keeps the base's clauses: its body must conform to the base's <code>Action</code> predicate and satisfy its <code>Requires</code>, <code>Ensures</code>, and <code>Modifies</code>. Inheritance is <strong>composition</strong>; to claim a concrete class implements an abstract specification with a different state representation, use <a href="{{ROOT}}concepts/refinement/"><code>Refines[A]</code></a>.</p>
""",
        },
        {
            "section": "Concepts",
            "tab": "concepts",
            "slug": "concepts/actions",
            "title": "Actions & Conformance",
            "description": "Method annotations with Action, Requires, Ensures, Modifies, automatic frames, conformance, and Pure operators.",
            "keywords": "action requires ensures modifies frame conformance assert pure operator actioninvariant",
            "body": f"""
<p>A method is an <strong>action</strong> when its return annotation carries <code>Action(...)</code> or <code>Action()</code> inside <code>typing.Annotated</code>:</p>
{
                _code(
                    "python",
                    '''def withdraw(self, amount: Positive) -> Annotated[
    Positive,                                         # return type
    Requires(lambda s, amount: amount <= s.balance),  # guard (enabling condition)
    Action(lambda s, amount: prime(s.balance) == s.balance - amount),
    Ensures(lambda s, amount, result: result == amount),
    Modifies("balance"),
]:
    self.balance -= amount
    return amount''',
                    tour="tour/code/2.html",
                )
            }

<h2 id="binding-parameters">Binding Predicate Parameters</h2>
<p>In every method clause predicate, the <strong>first parameter</strong> binds to the state <code>s</code>; all remaining parameters bind <strong>by name</strong> to the method's parameters, plus <code>result</code> in <code>Ensures</code>. A predicate may omit parameters it does not use. Naming a parameter that does not exist is a static error (<code>bad-binding</code>).</p>
<p>In every predicate, <code>s.x</code> is the value <em>before</em> the step and <code>prime(s.x)</code> is the value <em>after</em> the step.</p>

<h2 id="three-forms">Three Forms of an Action</h2>
<table>
  <thead><tr><th>Form</th><th>Predicate</th><th>Body</th><th>Meaning</th></tr></thead>
  <tbody>
    <tr><td><strong>Abstract spec</strong></td><td><code>Action(pred)</code></td><td><code>...</code></td><td>The predicate <em>is</em> the transition (may be nondeterministic).</td></tr>
    <tr><td><strong>Code as spec</strong></td><td><code>Action()</code></td><td>Python code</td><td>The Python body <em>is</em> the transition.</td></tr>
    <tr><td><strong>Conforming code</strong></td><td><code>Action(pred)</code></td><td>Python code</td><td>The body is the transition AND must conform to <code>pred</code> in every reachable state.</td></tr>
  </tbody>
</table>
<p><code>Action()</code> with a <code>...</code> body has no transition and is rejected as <code>no-transition</code>. A body of <code>pass</code> is a concrete body that changes nothing.</p>

<h2 id="automatic-frame">Automatic Frame Rule</h2>
<p>Unlike raw TLA⁺, you do not have to write <code>UNCHANGED &lt;&lt;...&gt;&gt;</code> on every action. An action changes <em>only</em> the variables in its <strong>frame</strong>, and every other variable stays unchanged automatically. The frame is determined in priority order:</p>
<ol>
  <li>With <code>Modifies("v1", ...)</code>: exactly the variables listed.</li>
  <li>Otherwise, with a body: the variables the body assigns or mutates (directly or through helper calls), plus any <code>Ghost</code> variables its predicate primes.</li>
  <li>Otherwise (abstract <code>...</code> body): the variables its predicate places under <code>prime(...)</code>.</li>
</ol>
<p>A <code>Ghost</code> variable the body does not touch takes its next value from the <code>Action</code> predicate, so implementations never need to store ghost state at runtime.</p>

<h2 id="conformance">Conformance &amp; Assertions</h2>
<p>When an action has a body, the checker verifies in every reachable state and for every valid argument tuple that:</p>
<ul>
  <li>The body terminates without raising an exception (a reachable <code>raise</code> or runtime error like division by zero or <code>IndexError</code> is <code>FAIL runtime</code>).</li>
  <li>Every reached <code>assert</code> holds (otherwise <code>FAIL assertion</code> naming the action and line).</li>
  <li>The resulting state satisfies the <code>Action</code> predicate (if given), every <code>Ensures</code> clause, any <code>Where</code> on the return type, and the frame (otherwise <code>FAIL conformance</code>).</li>
</ul>

<h2 id="pure-operators"><code>Pure[T]</code> Operators &amp; Properties</h2>
<p>A method, <code>@property</code>, or helper function returning <code>Pure[T]</code> is a side-effect-free operator usable inside predicates (e.g., <code>s.available</code>). Writing to state inside a <code>Pure</code> body is rejected as <code>bad-write</code>.</p>
{
                _code(
                    "python",
                    '''@property
def available(self) -> Pure[NonNegative]:
    return self.balance + self.credit_limit''',
                )
            }

<h2 id="action-invariants"><code>ActionInvariant</code></h2>
<p>Whereas <code>Invariant</code> checks single states (<code>&#9633;P</code>), <code>ActionInvariant</code> checks every transition step (<code>&#9633;[P]<sub>vars</sub></code>) over <code>s.x</code> and <code>prime(s.x)</code> — ideal for monotonicity or append-only history properties:</p>
{_code("python", "ledger_append_only=ActionInvariant(lambda s: prime(s.ledger)[: len(s.ledger)] == s.ledger)")}
""",
        },
        {
            "section": "Concepts",
            "tab": "concepts",
            "slug": "concepts/types",
            "title": "Types & Refinements (Where)",
            "description": "Supported Python types, Where refinement predicates across four positions, ModelValue, and Python semantics.",
            "keywords": "types where refined positive nonnegative modelvalue literal enum python semantics",
            "body": f"""
<p>Every declared type in a specification gives the set of values a name may take.</p>

<h2 id="supported-types">Supported Types</h2>
<table>
  <thead><tr><th>Python Type</th><th>Domain / Values</th><th>Needs Entry in <code>Model.domains</code>?</th></tr></thead>
  <tbody>
    <tr><td><code>int</code>, <code>str</code></td><td>Unbounded integers, strings</td><td>Yes (when quantified over)</td></tr>
    <tr><td><code>bool</code></td><td><code>True</code>, <code>False</code></td><td>No (inherently finite)</td></tr>
    <tr><td><code>None</code>, <code>T | None</code>, <code>Optional[T]</code></td><td><code>None</code>, or domain of <code>T</code> plus <code>None</code></td><td>Only for <code>T</code></td></tr>
    <tr><td><code>Literal["a", "b"]</code>, <code>Enum</code></td><td>Exactly the declared values</td><td>No (inherently finite)</td></tr>
    <tr><td><code>tuple[T, ...]</code>, <code>list[T]</code></td><td>Finite sequences</td><td>Yes (when quantified over)</td></tr>
    <tr><td><code>frozenset[T]</code>, <code>set[T]</code></td><td>Finite sets</td><td>Yes (when quantified over)</td></tr>
    <tr><td><code>dict[K, V]</code></td><td>Finite mappings</td><td>Yes (when quantified over)</td></tr>
    <tr><td><code>ModelValue</code> subclass</td><td>Opaque, distinct identities (TLA⁺ model values)</td><td>Yes</td></tr>
    <tr><td><code>TypeVar</code></td><td>Abstract type parameter values given by the model</td><td>Yes</td></tr>
  </tbody>
</table>

<h2 id="where-refinements">Refined Types with <code>Where</code></h2>
<p><code>Annotated[T, Where(predicate, "description")]</code> represents the set comprehension <code>&#123;x &isin; T : predicate(x)&#125;</code>. Multiple <code>Where</code> annotations on the same type are conjoined.</p>
{
                _code(
                    "python",
                    '''from typing import Annotated
from temporal_typing import Where

Positive = Annotated[int, Where(lambda x: x > 0, "positive")]
NonNegative = Annotated[int, Where(lambda x: x >= 0, "non-negative")]
SortedInts = Annotated[
    tuple[int, ...],
    Where(lambda xs: all(xs[i] <= xs[i + 1] for i in range(len(xs) - 1)), "sorted"),
]''',
                    tour="tour/code/3.html",
                )
            }

<p>Define a refined type once — <strong>where it is placed</strong> determines what obligation it creates:</p>
<table>
  <thead><tr><th>Position</th><th>Obligation</th><th>TLA⁺ Equivalent</th></tr></thead>
  <tbody>
    <tr><td><code>c: Constant[Positive]</code></td><td>Model assumption</td><td><code>ASSUME p(c)</code></td></tr>
    <tr><td><code>v: State[NonNegative]</code> or <code>Ghost[...]</code></td><td>State invariant</td><td><code>&#9633;p(v)</code></td></tr>
    <tr><td>Action or contract parameter <code>x: Positive</code></td><td>Guard / domain filter</td><td>Only values where <code>p(x)</code> holds are taken</td></tr>
    <tr><td>Action or contract return type</td><td>Postcondition on <code>result</code></td><td><code>p(result)</code> must hold on every return</td></tr>
  </tbody>
</table>

<h2 id="python-semantics">Python Meaning, Not TLA⁺ Quirks</h2>
<p>Where Python and TLA⁺ disagree, <strong>Python's semantics win</strong>:</p>
<ul>
  <li>Integer division <code>//</code> floors toward <code>-&infin;</code>; modulo <code>%</code> takes the sign of the divisor (<code>-7 % 3 == 2</code>, <code>7 % -3 == -2</code>). Float division <code>/</code> is rejected as <code>unsupported</code>.</li>
  <li>Sequences are indexed from <code>0</code> and support negative indexing (<code>xs[-1]</code>) and slices (<code>xs[1:]</code>).</li>
  <li><code>and</code> and <code>or</code> short-circuit and return an operand; empty collections are falsy.</li>
  <li>Runtime errors (out-of-range index, missing dictionary key, division by zero, failed <code>assert</code>) are <strong>failures of the specification</strong>, not undefined values.</li>
</ul>
""",
        },
        {
            "section": "Concepts",
            "tab": "concepts",
            "slug": "concepts/contracts",
            "title": "Function Contracts",
            "description": "Exhaustively verify pure Python functions over finite domains with Requires and Ensures.",
            "keywords": "contract function pure requires ensures implies result clamp binary_search integer_sqrt",
            "body": f"""
<p>A module-level function whose return annotation carries <code>Requires</code> or <code>Ensures</code> is a <strong>function contract</strong>. You don't need a class or <code>@spec</code> to verify algorithmic helpers.</p>

{
                _code(
                    "python",
                    '''from typing import Annotated
from temporal_typing import Ensures, Model, Pure, Requires, Where, implies

NonNegative = Annotated[int, Where(lambda x: x >= 0, "non-negative")]


def clamp(value: int, low: int, high: int) -> Annotated[
    Pure[int],
    Requires(lambda low, high: low <= high, "a non-empty interval"),
    Ensures(lambda value, low, high, result: low <= result <= high and implies(low <= value <= high, result == value)),
]:
    if value < low:
        return low
    if value > high:
        return high
    return value


clamp_model = Model(clamp, domains={int: range(-3, 4)})''',
                    title="contracts.py",
                    tour="tour/code/5.html",
                )
            }

<h2 id="how-contracts-check">What a Checker Verifies</h2>
<p>For every argument tuple in the model's <code>domains</code> where every <code>Requires</code> and every parameter <code>Where</code> holds, the checker verifies that:</p>
<ol>
  <li>The function body returns normally (no uncaught <code>raise</code>, failed <code>assert</code>, <code>IndexError</code>, or <code>ZeroDivisionError</code>).</li>
  <li>The returned value satisfies every <code>Ensures</code> clause and any <code>Where</code> on the return type.</li>
</ol>
<p>Contract predicates bind parameters <strong>by name</strong> (with <code>result</code> in <code>Ensures</code>) and have no state parameter <code>s</code>. As in methods, predicates may omit parameters they do not reference.</p>

<h2 id="collection-contracts">Contracts Over Collections</h2>
<p>Give finite collections in <code>domains</code> to test algorithms like binary search over edge cases (empty tuples, singletons, duplicates, negatives):</p>
{
                _code(
                    "python",
                    '''SortedInts = Annotated[
    tuple[int, ...],
    Where(lambda xs: all(xs[i] <= xs[i + 1] for i in range(len(xs) - 1)), "sorted"),
]

def binary_search(xs: SortedInts, target: int) -> Annotated[
    Pure[NonNegative | None],
    Ensures(lambda xs, target, result: (result is None and target not in xs) or (result is not None and xs[result] == target)),
]:
    lo, hi = 0, len(xs) - 1
    while lo <= hi:
        mid = (lo + hi) // 2
        if xs[mid] == target:
            return mid
        if xs[mid] < target:
            lo = mid + 1
        else:
            hi = mid - 1
    return None

search_model = Model(
    binary_search,
    domains={
        SortedInts: [(), (1,), (1, 3), (1, 3, 5), (2, 2, 4), (-1, 0, 0, 7)],
        int: range(-2, 8),
    },
)''',
                )
            }
{
                _admonition(
                    "note",
                    "Bounded verification",
                    "<p>A contract's <code>PASS</code> verdict holds for the finite domains supplied in its <code>Model</code> — always choose domains that exercise boundary cases (empty sequences, zero, negative values, duplicates).</p>",
                )
            }
""",
        },
        {
            "section": "Concepts",
            "tab": "concepts",
            "slug": "concepts/fairness",
            "title": "Liveness & Fairness",
            "description": "Temporal properties (always, eventually, leads_to), stuttering, weak_fairness, strong_fairness, and enabled.",
            "keywords": "liveness property fairness weak_fairness strong_fairness always eventually leads_to stuttering enabled mutex",
            "body": f"""
<p><strong>Safety</strong> (<code>Invariant</code>, <code>ActionInvariant</code>) states that <em>nothing bad ever happens</em>. <strong>Liveness</strong> (<code>Property</code>) states that <em>something good eventually happens</em>.</p>

<h2 id="temporal-operators">Temporal Formula Primitives</h2>
<table>
  <thead><tr><th>Primitive</th><th>TLA⁺</th><th>Meaning</th></tr></thead>
  <tbody>
    <tr><td><code>always(p)</code></td><td><code>&#9633;p</code></td><td><code>p</code> holds in every state of the behaviour.</td></tr>
    <tr><td><code>eventually(p)</code></td><td><code>&#9671;p</code></td><td><code>p</code> holds in at least one state of the behaviour.</td></tr>
    <tr><td><code>leads_to(p, q)</code></td><td><code>p ~&gt; q</code></td><td>Whenever <code>p</code> becomes true, <code>q</code> eventually becomes true (<code>&#9633;(p &rArr; &#9671;q)</code>).</td></tr>
  </tbody>
</table>

<h2 id="stuttering">Why Stuttering Requires Fairness</h2>
<p>Every specification has semantics <code>Init &and; &#9633;[Next]<sub>vars</sub> &and; Fairness</code>. The bracketed <code>[Next]<sub>vars</sub></code> always allows <strong>stuttering steps</strong> (leaving <code>vars</code> unchanged) so that refinement works cleanly. Without a <code>Fairness</code> clause, a behaviour can legally stop taking actions forever — violating any liveness <code>Property</code>.</p>

<h2 id="weak-fairness">Weak Fairness (<code>weak_fairness</code>)</h2>
<p><code>weak_fairness(s.release())</code> (TLA⁺ <code>WF<sub>vars</sub>(release)</code>) asserts: <em>if <code>release()</code> stays <strong>continuously</strong> enabled, it must eventually happen.</em></p>
{
                _code(
                    "python",
                    '''@spec(
    positive_capacity=Assume(lambda s: s.capacity > 0),
    init=Init(lambda s: s.available == s.capacity),
    bounded=Invariant(lambda s: 0 <= s.available <= s.capacity),
    fair=Fairness(lambda s: weak_fairness(s.release())),
    progress=Property(lambda s: leads_to(s.available == 0, s.available > 0)),
)''',
                    tour="tour/temporal/3.html",
                )
            }
<p>Inside <code>Fairness</code> and <code>enabled(...)</code>, write actions as method calls on <code>s</code> (e.g., <code>s.release()</code> or <code>s.acquire(p)</code>). Pass <code>on=e</code> to customize the subscript (<code>WF<sub>e</sub>(A)</code>); omitting <code>on</code> defaults to all state and ghost variables.</p>

<h2 id="strong-fairness">Strong Fairness (<code>strong_fairness</code>)</h2>
<p>Weak fairness is not enough when an action is repeatedly enabled and disabled by competing processes. In a 3-process <code>Mutex</code>, while <code>p1</code> waits, <code>p2</code> can repeatedly acquire and release the lock — disabling <code>acquire(p1)</code> each time <code>p2</code> holds it, so <code>acquire(p1)</code> is never <em>continuously</em> enabled.</p>
<p><code>strong_fairness(s.acquire(p))</code> (TLA⁺ <code>SF<sub>vars</sub>(acquire(p))</code>) asserts: <em>if <code>acquire(p)</code> is enabled <strong>infinitely often</strong>, it must eventually happen.</em></p>
{
                _code(
                    "python",
                    '''fair=Fairness(lambda s: all(strong_fairness(s.acquire(p)) and weak_fairness(s.release(p)) for p in s.procs)),
starvation_free=Property(lambda s: all(leads_to(p in s.waiting, s.holder == p) for p in s.procs)),''',
                    tour="tour/temporal/4.html",
                )
            }

<h2 id="enabled">Checking Action Enablement with <code>enabled</code></h2>
<p><code>enabled(s.action(args))</code> is a <strong>Level-1 (state) expression</strong>, so you can even use it inside an <code>Invariant</code> — for instance, asserting deadlock freedom explicitly:</p>
{
                _code(
                    "python",
                    '''never_stuck=Invariant(
    lambda s: any(enabled(s.request(p)) or enabled(s.acquire(p)) or enabled(s.release(p)) for p in s.procs)
)''',
                    tour="tour/temporal/1.html",
                )
            }
""",
        },
        {
            "section": "Concepts",
            "tab": "concepts",
            "slug": "concepts/refinement",
            "title": "Refinement (Refines[A])",
            "description": "Prove that a concrete Python implementation refines an abstract specification using Refines[A].",
            "keywords": "refinement refines abstract concrete ringbuffer boundedqueue mapping",
            "body": f"""
<p>Often you want to specify a system cleanly at a high level (e.g., a <code>BoundedQueue[T]</code> represented as an immutable <code>tuple[T, ...]</code>) and then implement it efficiently with a different internal representation (e.g., a circular-array <code>RingBuffer[T]</code> with <code>buf</code>, <code>head</code>, and <code>size</code>).</p>

<h2 id="refinement-mapping">Writing a Refinement Mapping</h2>
<p>Add a method annotated <code>-&gt; Refines[AbstractSpec]</code> that returns <code>Refines(v=expr, ...)</code>, mapping each constant and variable of the abstract specification onto an expression over the concrete class's state:</p>
{
                _code(
                    "python",
                    '''class RingBuffer(Generic[T]):
    capacity: Constant[Positive]
    buf: State[tuple[T | None, ...]]
    head: State[int]
    size: State[int]
    ...

    def refines_queue(self) -> Refines[BoundedQueue[T]]:
        return Refines(
            capacity=self.capacity,
            items=tuple(self.buf[(self.head + i) % self.capacity] for i in range(self.size)),
        )''',
                    title="examples/bounded_queue.py",
                    tour="tour/models/1.html",
                )
            }

<h2 id="what-refinement-proves">What Refinement Verifies</h2>
<p>Under the mapping, <code>Refines[A]</code> claims <code>C!Spec &rArr; A&#772;!Spec</code>, checking all four obligations:</p>
<ol>
  <li><strong>Init:</strong> Every concrete initial state maps to a valid abstract initial state of <code>A</code>.</li>
  <li><strong>Step:</strong> Every concrete step maps either to a valid step of <code>A!Next</code> or to a stuttering step that leaves <code>A!vars</code> unchanged (<code>&#9633;[A!Next]<sub>A!vars</sub></code>).</li>
  <li><strong>Fairness:</strong> Concrete fairness implies every <code>Fairness</code> clause of <code>A</code>.</li>
  <li><strong>Claims:</strong> Every <code>Invariant</code>, <code>ActionInvariant</code>, and <code>Property</code> of <code>A</code> holds on every concrete behaviour.</li>
</ol>
<p>Omitting any variable or constant of <code>A</code> in the returned <code>Refines(...)</code> is rejected statically as <code>missing-mapping</code>.</p>

<h2 id="testable-in-python">Real Python at Runtime</h2>
<p>Because <code>refines_queue()</code> is ordinary Python returning a <code>Refines</code> value (whose <code>.mapping</code> holds the mapped fields), unit tests and property tests can call it directly at runtime to compare a concrete instance against an abstract reference model.</p>
""",
        },
        {
            "section": "Concepts",
            "tab": "concepts",
            "slug": "concepts/models",
            "title": "Models, Domains & Symmetry",
            "description": "Configure finite models with Model, domain resolution rules, Symmetry sets, constraints, and clause slicing.",
            "keywords": "model cfg constants domains symmetry state_constraint action_constraint check_deadlock",
            "body": f"""
<p>A <code>Model</code> is the Python equivalent of a TLC <code>.cfg</code> file: it binds constants and gives finite domains to the types a specification or contract quantifies over.</p>
{
                _code(
                    "python",
                    '''from temporal_typing import Model, Symmetry

PROCS = frozenset({Proc("p1"), Proc("p2"), Proc("p3")})

full_model = Model(Mutex, constants={"procs": PROCS}, domains={Proc: PROCS})
safety_model = Model(Mutex, constants={"procs": Symmetry(PROCS)}, domains={Proc: PROCS}, properties=())
bounded_model = Model(Counter, state_constraint=lambda s: s.x < 5)''',
                    tour="tour/models/3.html",
                )
            }

<h2 id="model-fields"><code>Model</code> Configuration Fields</h2>
<table>
  <thead><tr><th>Field</th><th>Default</th><th>Meaning</th></tr></thead>
  <tbody>
    <tr><td><code>spec</code></td><td><em>required</em></td><td>The specification class or contract function to check.</td></tr>
    <tr><td><code>constants</code></td><td><code>{{}}</code></td><td>Mapping from <code>Constant</code> field name to concrete value (falls back to class-level defaults).</td></tr>
    <tr><td><code>domains</code></td><td><code>{{}}</code></td><td>Mapping from type (class, alias, or <code>TypeVar</code>) to a finite collection (<code>range</code>, <code>frozenset</code>, <code>list</code>).</td></tr>
    <tr><td><code>actions</code></td><td><code>None</code></td><td>Sequence of action names included in <code>Next</code> (all when <code>None</code>).</td></tr>
    <tr><td><code>invariants</code></td><td><code>None</code></td><td>Sequence of <code>Invariant</code> / <code>ActionInvariant</code> names to check (all when <code>None</code>).</td></tr>
    <tr><td><code>properties</code></td><td><code>None</code></td><td>Sequence of <code>Property</code> names to check (all when <code>None</code>; pass <code>()</code> to skip liveness).</td></tr>
    <tr><td><code>state_constraint</code></td><td><code>None</code></td><td>Level-1 predicate bounding exploration (<code>CONSTRAINT</code>).</td></tr>
    <tr><td><code>action_constraint</code></td><td><code>None</code></td><td>Level-2 predicate bounding explored steps (<code>ACTION_CONSTRAINT</code>).</td></tr>
    <tr><td><code>check_deadlock</code></td><td><code>True</code></td><td>Whether a reachable state with zero enabled actions is <code>FAIL deadlock</code>. Set <code>False</code> for terminating protocols.</td></tr>
  </tbody>
</table>

<h2 id="domain-resolution">Domain Resolution Order</h2>
<p><code>domains</code> is always keyed by <strong>type</strong> (never by parameter name). When resolving a parameter's type, the front-end checks in strict priority order:</p>
<ol>
  <li>An exact entry for the type as written, alias included (e.g. <code>Positive</code>).</li>
  <li>For <code>Optional[T]</code> / <code>T | None</code>: the domain of <code>T</code> plus <code>None</code>.</li>
  <li>Inherently finite types: <code>bool</code>, <code>Literal[...]</code>, and <code>Enum</code> need no entry.</li>
  <li>The underlying base type under any <code>Where</code> clauses (e.g. <code>int</code> for <code>Positive</code>), then narrowed by every <code>Where</code> predicate.</li>
</ol>
{
                _admonition(
                    "important",
                    "No invented domains",
                    "<p>A checker never guesses a domain (such as silently picking <code>range(-5, 5)</code> for <code>int</code>). Any quantified parameter without a resolved domain is an immediate <code>ERROR [missing-domain]</code>; an empty domain after <code>Where</code> narrowing is <code>ERROR [vacuous]</code>.</p>",
                )
            }

<h2 id="symmetry">Symmetry Reduction</h2>
<p>Wrapping a set of <code>ModelValue</code>s in <code>Symmetry(S)</code> tells the checker that permutations of <code>S</code> are behaviourally equivalent (TLA⁺ <code>SYMMETRY Permutations(S)</code>), dramatically shrinking the state space (e.g., 160 states &rarr; 49 states in Two-Phase Commit).</p>
{
                _admonition(
                    "warning",
                    "Symmetry and liveness",
                    "<p>Symmetry reduction is unsound for temporal properties and refinement because permuting states can hide unfair cycles. If a model uses <code>Symmetry</code> while checking any <code>Property</code> or <code>Refines</code>, the checker drops symmetry and emits <code>WARN [symmetry-dropped]</code>. Define a separate <code>safety_model = Model(..., constants={...Symmetry(...)}, properties=())</code> to combine fast symmetric safety checks with full liveness checks.</p>",
                )
            }
""",
        },
        {
            "section": "Concepts",
            "tab": "concepts",
            "slug": "concepts/semantics",
            "title": "TLA⁺ Semantics & Levels",
            "description": "Formal TLA+ semantics of every temporal-typing declaration and the four TLA+ expression levels.",
            "keywords": "tla+ semantics levels constant state action temporal formula spec next vars",
            "body": """
<p>Every <code>temporal-typing</code> specification defines the standard TLA⁺ canonical formula from Lamport's <em>Specifying Systems</em>:</p>
<div class="formula-box"><code>Spec &equiv; Init &and; &#9633;[Next]<sub>vars</sub> &and; Fairness</code></div>
<p>where <code>vars</code> is the tuple of all <code>State</code> and <code>Ghost</code> variables, <code>Next</code> is the disjunction of every existentially-quantified action <code>A<sup>&exist;</sup></code> over its parameter domains, and <code>Fairness</code> is the conjunction of all <code>Fairness</code> clauses. Every <code>Assume</code>, <code>Invariant</code>, <code>ActionInvariant</code>, and <code>Property</code> is a claim checked against <code>Spec</code>.</p>

<h2 id="levels">The Four Expression Levels</h2>
<p>Every expression has a TLA⁺ level (0 through 3), and each clause enforces a maximum allowed level. Exceeding a clause's level is rejected statically as <code>level-error</code>:</p>
<table>
  <thead><tr><th>Level</th><th>Name</th><th>Allowed Constructs</th><th>Clauses</th></tr></thead>
  <tbody>
    <tr><td><strong>0</strong></td><td>Constant</td><td>Constants, constant operators</td><td><code>Assume</code>, <code>Where</code> on <code>Constant</code></td></tr>
    <tr><td><strong>1</strong></td><td>State</td><td>Level 0 + state/ghost variables, <code>choose</code>, <code>enabled</code></td><td><code>Init</code>, <code>Invariant</code>, <code>Requires</code>, <code>Where</code> elsewhere, <code>Pure</code>, <code>state_constraint</code></td></tr>
    <tr><td><strong>2</strong></td><td>Action</td><td>Level 1 + <code>prime</code>, <code>unchanged</code>, <code>result</code></td><td><code>Action</code>, <code>ActionInvariant</code>, <code>Ensures</code>, <code>action_constraint</code></td></tr>
    <tr><td><strong>3</strong></td><td>Temporal</td><td>Level 2 + <code>always</code>, <code>eventually</code>, <code>leads_to</code>, <code>weak_fairness</code>, <code>strong_fairness</code></td><td><code>Property</code>, <code>Fairness</code></td></tr>
  </tbody>
</table>
<p>Note that <code>weak_fairness</code> and <code>strong_fairness</code> are restricted to <code>Fairness</code> clauses only (using them in <code>Property</code> or elsewhere is <code>misplaced-clause</code>).</p>

<h2 id="declaration-mapping">Declaration-to-TLA⁺ Mapping</h2>
<table>
  <thead><tr><th>Python Declaration</th><th>TLA⁺ Meaning</th></tr></thead>
  <tbody>
    <tr><td><code>c: Constant[T]</code></td><td><code>CONSTANT c</code></td></tr>
    <tr><td><code>v: State[T]</code>, <code>g: Ghost[T]</code></td><td><code>VARIABLE v</code>, <code>VARIABLE g</code></td></tr>
    <tr><td><code>Assume(p)</code></td><td><code>ASSUME p</code></td></tr>
    <tr><td><code>Init(p)</code> + defaults</td><td><code>Init</code> conjunction</td></tr>
    <tr><td><code>Invariant(p)</code></td><td><code>&#9633;p</code></td></tr>
    <tr><td><code>ActionInvariant(p)</code></td><td><code>&#9633;[p]<sub>vars</sub></code></td></tr>
    <tr><td><code>Property(p)</code></td><td>Temporal property <code>p</code></td></tr>
    <tr><td><code>Fairness(p)</code></td><td>Fairness conjunct in <code>Spec</code></td></tr>
    <tr><td><code>all(p(x) for x in S)</code> / <code>any(...)</code></td><td><code>&forall; x &isin; S : p(x)</code> / <code>&exist; x &isin; S : p(x)</code></td></tr>
    <tr><td><code>def m(self) -&gt; Refines[A]</code></td><td><code>INSTANCE A WITH ...</code> and <code>C!Spec &rArr; A&#772;!Spec</code></td></tr>
  </tbody>
</table>
""",
        },
        {
            "section": "Concepts",
            "tab": "concepts",
            "slug": "concepts/diagnostics",
            "title": "Checker Spec & Diagnostics",
            "description": "The 4-stage checker pipeline, supported Python subset, verdict kinds, and all 26 diagnostic codes.",
            "keywords": "checker diagnostics error codes warning python subset unsupported level-error no-init verdict",
            "body": """
<p>Every conforming checker (including <a href="https://github.com/soasme/tanny" target="_blank" rel="noopener">Tanny</a>) implements the four-stage pipeline defined in <code>docs/checker.md</code>:</p>
<ol>
  <li><strong>Read:</strong> Parse Python source without importing or executing it, resolve scopes and imports, extract units, and emit static diagnostics. <em>(Implemented by <code>temporal_typing.frontend</code> and <code>python -m temporal_typing</code>.)</em></li>
  <li><strong>Translate:</strong> Give each valid <code>Model</code> its exact TLA⁺ semantics with Python operator behaviour.</li>
  <li><strong>Check:</strong> Explore the finite state space (or input domains for contracts) and verify every obligation.</li>
  <li><strong>Report:</strong> Emit one verdict per model (<code>PASS</code>, <code>FAIL</code>, or <code>ERROR</code>) with Python-level traces.</li>
</ol>

<h2 id="python-subset">Supported Python Subset</h2>
<p>Predicates and action/contract bodies accept a well-defined subset of Python given its exact Python meaning:</p>
<ul>
  <li><strong>Accepted:</strong> <code>int</code>, <code>bool</code>, <code>str</code>, <code>None</code>, <code>tuple</code>, <code>list</code>, <code>frozenset</code>, <code>set</code>, <code>dict</code>, <code>ModelValue</code>; integer arithmetic (<code>+</code>, <code>-</code>, <code>*</code>, <code>//</code>, <code>%</code>), comparisons, comprehensions, common builtins (<code>len</code>, <code>min</code>, <code>max</code>, <code>sum</code>, <code>abs</code>, <code>all</code>, <code>any</code>, <code>range</code>); in bodies: assignment, in-place mutation of state lists/sets/dicts, <code>if</code>/<code>elif</code>/<code>else</code>, <code>for</code>, <code>while</code>, <code>assert</code>, <code>raise</code>, <code>return</code>.</li>
  <li><strong>Rejected (<code>unsupported</code>):</strong> float division <code>/</code>, <code>try</code>/<code>except</code>, <code>with</code>, generators/<code>yield</code>, <code>async</code>/<code>await</code>, I/O, and calls into external libraries.</li>
</ul>

<h2 id="verdicts">Verdicts &amp; Failure Kinds</h2>
<table>
  <thead><tr><th>FAIL Kind</th><th>What It Names</th></tr></thead>
  <tbody>
    <tr><td><code>assumption</code></td><td>The failing <code>Assume</code> clause or <code>Constant</code> <code>Where</code></td></tr>
    <tr><td><code>invariant</code></td><td>The failing <code>Invariant</code> or variable <code>Where</code></td></tr>
    <tr><td><code>action-invariant</code></td><td>The failing <code>ActionInvariant</code></td></tr>
    <tr><td><code>conformance</code></td><td>The action, parameter values, and failing conjunct (<code>Action</code>, <code>Ensures</code>, or frame)</td></tr>
    <tr><td><code>contract</code></td><td>The function, argument values, and failing return result</td></tr>
    <tr><td><code>assertion</code></td><td>The action and line number of the failing <code>assert</code></td></tr>
    <tr><td><code>refinement</code></td><td>The abstract spec and failing obligation (<code>init</code>, <code>step</code>, <code>fairness</code>, <code>invariant</code>, <code>property</code>)</td></tr>
    <tr><td><code>property</code></td><td>The failing temporal <code>Property</code> (with lasso cycle trace)</td></tr>
    <tr><td><code>deadlock</code></td><td>The deadlocked state with no enabled actions</td></tr>
    <tr><td><code>runtime</code></td><td>A reachable runtime error (<code>IndexError</code>, <code>KeyError</code>, <code>ZeroDivisionError</code>, <code>raise</code>)</td></tr>
  </tbody>
</table>

<h2 id="diagnostic-codes">All 26 Diagnostic Codes</h2>
<table>
  <thead><tr><th>Code</th><th>Severity</th><th>When Emitted</th></tr></thead>
  <tbody>
    <tr><td><code>syntax-error</code></td><td>error</td><td>File cannot be read, parsed, or compiled by Python</td></tr>
    <tr><td><code>unresolved-import</code></td><td>error</td><td>Imported specification, base, or refined class cannot be found in search roots</td></tr>
    <tr><td><code>duplicate-module</code></td><td>error</td><td>Two files share the same Python module name</td></tr>
    <tr><td><code>unknown-name</code></td><td>error</td><td>Unbound name, read-before-bind, unknown member, or unknown name in <code>Model</code></td></tr>
    <tr><td><code>bad-binding</code></td><td>error</td><td>Clause lambda parameter binds nothing, wrong signature, or override alters action params</td></tr>
    <tr><td><code>bad-clause</code></td><td>error</td><td>Predicate is not a lambda/module-level function, non-string description, or bare <code>@spec</code></td></tr>
    <tr><td><code>role-conflict</code></td><td>error</td><td>Two roles on one field, <code>ClassVar</code> with role, <code>Pure</code> on field, or role changed in subclass</td></tr>
    <tr><td><code>level-error</code></td><td>error</td><td>Expression exceeds clause's TLA⁺ level (e.g., <code>prime</code> in <code>Invariant</code>)</td></tr>
    <tr><td><code>misplaced-clause</code></td><td>error</td><td>Clause in wrong place (e.g., <code>Requires</code> without <code>Action</code>, <code>@dataclass(slots=True)</code> above <code>@spec</code>)</td></tr>
    <tr><td><code>duplicate-clause</code></td><td>error</td><td>Duplicate clause name, two <code>Action</code>s/<code>Modifies</code>, <code>@spec</code> applied twice</td></tr>
    <tr><td><code>no-init</code></td><td>error</td><td>Variable has neither default nor <code>Init</code> clause mentioning it</td></tr>
    <tr><td><code>no-actions</code></td><td>error</td><td>Model has zero actions</td></tr>
    <tr><td><code>no-transition</code></td><td>error</td><td><code>Action()</code> with no predicate and a <code>...</code> body</td></tr>
    <tr><td><code>missing-type</code></td><td>error</td><td>Action or contract parameter lacks a type annotation</td></tr>
    <tr><td><code>missing-domain</code></td><td>error</td><td>Quantified parameter type has no domain in <code>Model.domains</code></td></tr>
    <tr><td><code>unbound-constant</code></td><td>error</td><td><code>Constant</code> with no default is missing from <code>Model.constants</code></td></tr>
    <tr><td><code>vacuous</code></td><td>error</td><td>Resolved domain is empty (or no initial state exists)</td></tr>
    <tr><td><code>bad-domain</code></td><td>error</td><td>Domain/constant value mismatches type, not finite, or <code>Symmetry</code> holds non-<code>ModelValue</code></td></tr>
    <tr><td><code>bad-model</code></td><td>error</td><td>Invalid <code>Model</code> field or target is neither a specification nor a contract</td></tr>
    <tr><td><code>unsupported</code></td><td>error</td><td>Python construct outside the verifiable subset</td></tr>
    <tr><td><code>bad-write</code></td><td>error</td><td>Body writes a <code>Constant</code>, <code>Modifies</code> names a constant, or <code>Pure</code> mutates state</td></tr>
    <tr><td><code>missing-mapping</code></td><td>error</td><td><code>Refines[A]</code> omits a variable or constant of <code>A</code></td></tr>
    <tr><td><code>bad-arity</code></td><td>error</td><td>Operator, action, or builtin called with wrong argument count</td></tr>
    <tr><td><code>unannotated-mutator</code></td><td>warning</td><td>Public method mutates state but is not annotated as an <code>Action</code></td></tr>
    <tr><td><code>symmetry-dropped</code></td><td>warning</td><td><code>Symmetry</code> dropped because the model checks a <code>Property</code> or <code>Refines</code></td></tr>
    <tr><td><code>unused-domain</code></td><td>warning</td><td>Entry in <code>Model.domains</code> is not used by any parameter</td></tr>
  </tbody>
</table>
""",
        },
        # =====================================================================
        # SECTION 3: API REFERENCE
        # =====================================================================
        {
            "section": "API Reference",
            "tab": "api",
            "slug": "api/roles",
            "title": "Roles & Type Annotations",
            "description": "API reference for Role, Constant, State, Ghost, Pure, and Where.",
            "keywords": "api role constant state ghost pure where annotated",
            "body": "\n".join(
                [
                    "<p>Field and return-type role markers from <code>temporal_typing</code>. Every role is an ordinary <code>typing.Annotated</code> alias.</p>",
                    _api(
                        "Constant",
                        "Constant[T] = Annotated[T, Role.CONSTANT]",
                        "<p>Declares a TLA⁺ <code>CONSTANT</code> on a specification class. Fixed by <code>Model.constants</code> (or a class-level default) and identical in every state. Assigning to a constant inside an action body is <code>bad-write</code>.</p>",
                        badge="Level 0",
                        tla="CONSTANT c",
                        example="class Semaphore:\n    capacity: Constant[int]",
                    ),
                    _api(
                        "State",
                        "State[T] = Annotated[T, Role.STATE]",
                        "<p>Declares a TLA⁺ <code>VARIABLE</code> kept by the implementation. Included in <code>vars</code>. A class-level default (<code>x: State[int] = 0</code>) contributes <code>x = 0</code> to <code>Init</code>.</p>",
                        badge="Level 1",
                        tla="VARIABLE v",
                        example="@dataclass\nclass Counter:\n    x: State[int] = 0",
                    ),
                    _api(
                        "Ghost",
                        "Ghost[T] = Annotated[T, Role.GHOST]",
                        "<p>Declares a specification-only TLA⁺ <code>VARIABLE</code> (such as a history ledger or prophecy variable). Included in <code>vars</code>. Method bodies do not need to update ghost variables; the checker derives their next value from the <code>Action</code> predicate.</p>",
                        badge="Level 1",
                        tla="VARIABLE g",
                        example="ledger: Ghost[tuple[int, ...]] = ()",
                    ),
                    _api(
                        "Pure",
                        "Pure[T] = Annotated[T, Role.PURE]",
                        "<p>Marks a method, <code>@property</code>, or function return type as a side-effect-free operator. Predicates may read <code>Pure</code> operators (e.g. <code>s.available</code>). Mutating state inside a <code>Pure</code> body is rejected as <code>bad-write</code>.</p>",
                        badge="Level 1",
                        tla="Op == expr",
                        example="@property\ndef available(self) -> Pure[int]:\n    return self.balance + self.credit_limit",
                    ),
                    _api(
                        "Where",
                        "Where(predicate: Callable[..., Any], description: str | None = None)",
                        "<p>Refines a type as a set comprehension <code>{x &isin; T : predicate(x)}</code> inside <code>Annotated[T, Where(...)]</code>. Meaning depends on position: assumption on <code>Constant</code>, invariant on <code>State</code>/<code>Ghost</code>, guard on parameters, obligation on return types.</p>",
                        badge="Level 0 / 1",
                        tla="{x \\in T : P(x)}",
                        params=[
                            ("predicate", "Callable[[T], bool]", "Unary predicate narrowing values of T."),
                            ("description", "str | None", "Optional human-readable name shown in diagnostics."),
                        ],
                        example='Positive = Annotated[int, Where(lambda x: x > 0, "positive")]',
                    ),
                    _api(
                        "Role",
                        "class Role(Enum)",
                        "<p>Metadata enum backing <code>Constant</code>, <code>State</code>, <code>Ghost</code>, and <code>Pure</code>: members are <code>Role.CONSTANT</code>, <code>Role.STATE</code>, <code>Role.GHOST</code>, and <code>Role.PURE</code>.</p>",
                    ),
                ]
            ),
        },
        {
            "section": "API Reference",
            "tab": "api",
            "slug": "api/clauses",
            "title": "Clauses & Decorators",
            "description": "API reference for @spec, clauses_of, class clauses, method clauses, and Refines.",
            "keywords": "api spec clauses_of assume init invariant actioninvariant property fairness action requires ensures modifies refines",
            "body": "\n".join(
                [
                    "<p>Class-level clauses attach via <code>@spec(name=Clause(...))</code>; method-level clauses live in the method's <code>Annotated[...]</code> return type.</p>",
                    '<h2 id="class-decorators">Class Decorators</h2>',
                    _api(
                        "spec",
                        "@spec(**clauses: _ClassClause)",
                        "<p>Attaches named class clauses (<code>Assume</code>, <code>Init</code>, <code>Invariant</code>, <code>ActionInvariant</code>, <code>Property</code>, <code>Fairness</code>) to a class without modifying its attributes or type. Must sit above <code>@dataclass(slots=True)</code>.</p>",
                        example="@spec(init=Init(lambda s: s.x == 0), small=Invariant(lambda s: s.x < 5))\nclass Counter:\n    x: State[int]",
                    ),
                    _api(
                        "clauses_of",
                        "clauses_of(cls: type) -> Mapping[str, _ClassClause]",
                        "<p>Returns the read-only mapping of clauses attached directly to <code>cls</code> by <code>@spec</code> (inherited clauses belong to their defining base classes).</p>",
                    ),
                    '<h2 id="class-clauses">Class Clauses</h2>',
                    _api(
                        "Assume",
                        "Assume(predicate, description=None)",
                        "<p>Assumes <code>predicate(s)</code> over constants before state exploration.</p>",
                        badge="Level 0",
                        tla="ASSUME P",
                    ),
                    _api(
                        "Init",
                        "Init(predicate, description=None)",
                        "<p>Constrains the initial state(s). Multiple <code>Init</code> clauses and field defaults are conjoined.</p>",
                        badge="Level 1",
                        tla="Init == P",
                    ),
                    _api(
                        "Invariant",
                        "Invariant(predicate, description=None)",
                        "<p>Claims <code>predicate(s)</code> holds in every reachable state.</p>",
                        badge="Level 1",
                        tla="[]P",
                    ),
                    _api(
                        "ActionInvariant",
                        "ActionInvariant(predicate, description=None)",
                        "<p>Claims <code>predicate(s)</code> (using <code>s.x</code> and <code>prime(s.x)</code>) holds on every transition step.</p>",
                        badge="Level 2",
                        tla="[][P]_vars",
                    ),
                    _api(
                        "Property",
                        "Property(predicate, description=None)",
                        "<p>Claims a temporal formula (using <code>always</code>, <code>eventually</code>, <code>leads_to</code>) holds of every behaviour.</p>",
                        badge="Level 3",
                        tla="PROPERTY P",
                    ),
                    _api(
                        "Fairness",
                        "Fairness(predicate, description=None)",
                        "<p>Adds scheduler fairness assumptions built from <code>weak_fairness</code> and <code>strong_fairness</code> to <code>Spec</code>.</p>",
                        badge="Level 3",
                        tla="Spec == Init /\\ [][Next]_vars /\\ Fair",
                    ),
                    '<h2 id="method-clauses">Method &amp; Contract Clauses</h2>',
                    _api(
                        "Action",
                        "Action(predicate=None, description=None)",
                        "<p>Declares a method as an action. With a predicate and <code>...</code> body, the predicate is the transition; with <code>Action()</code> and a body, the body is the transition; with both, the body must conform to the predicate.</p>",
                        badge="Level 2",
                        tla="Action",
                    ),
                    _api(
                        "Requires",
                        "Requires(predicate, description=None)",
                        "<p>Action enabling guard or function contract precondition. Multiple <code>Requires</code> clauses are conjoined.</p>",
                        badge="Level 1",
                    ),
                    _api(
                        "Ensures",
                        "Ensures(predicate, description=None)",
                        "<p>Postcondition over <code>s.x</code>, <code>prime(s.x)</code>, parameters, and <code>result</code>.</p>",
                        badge="Level 2",
                    ),
                    _api(
                        "Modifies",
                        "Modifies(*variables: str)",
                        "<p>Explicit action frame: the action may modify only the named state/ghost variables; all others remain unchanged.</p>",
                        badge="Frame",
                        tla="UNCHANGED <<others>>",
                    ),
                    _api(
                        "Refines",
                        "class Refines(Generic[T]): Refines(**mapping)",
                        "<p>Return type and runtime mapping for a refinement method <code>def m(self) -&gt; Refines[Abstract]</code>. Claims <code>C!Spec &rArr; Abstract!Spec</code> under the mapping.</p>",
                        tla="INSTANCE Abstract WITH v <- e",
                        example="def refines_queue(self) -> Refines[BoundedQueue[T]]:\n    return Refines(capacity=self.capacity, items=tuple(...))",
                    ),
                ]
            ),
        },
        {
            "section": "API Reference",
            "tab": "api",
            "slug": "api/primitives",
            "title": "Expression Primitives",
            "description": "API reference for prime, unchanged, enabled, implies, choose, always, eventually, leads_to, weak_fairness, strong_fairness.",
            "keywords": "api primitives prime unchanged enabled implies choose always eventually leads_to weak_fairness strong_fairness",
            "body": "\n".join(
                [
                    "<p>Declarative expression primitives used inside specification predicates. All primitives raise <code>NotImplementedError</code> if invoked at runtime by Python — checkers read them statically from source.</p>",
                    _api(
                        "implies",
                        "implies(antecedent: bool, consequent: bool) -> bool",
                        "<p>Logical implication (<code>not antecedent or consequent</code>). Valid at any level.</p>",
                        badge="Any level",
                        tla="P => Q",
                    ),
                    _api(
                        "choose",
                        "choose(domain: Iterable[T], predicate: Callable[[T], bool] | None = None) -> T",
                        "<p>Hilbert choice operator: picks one deterministic element from <code>domain</code> satisfying <code>predicate</code> (not random).</p>",
                        badge="Level 1",
                        tla="CHOOSE x \\in S : P(x)",
                    ),
                    _api(
                        "enabled",
                        "enabled(action: Any) -> bool",
                        "<p>True in the current state iff the given action call (e.g. <code>s.acquire(p)</code>) has at least one valid successor step. State-level (legal inside <code>Invariant</code>).</p>",
                        badge="Level 1",
                        tla="ENABLED A",
                    ),
                    _api(
                        "prime",
                        "prime(value: T) -> T",
                        "<p>Refers to the value of a state or ghost variable in the next state after a transition step.</p>",
                        badge="Level 2",
                        tla="x'",
                    ),
                    _api(
                        "unchanged",
                        "unchanged(*values: Any) -> bool",
                        "<p>Asserts that every listed expression keeps its pre-step value after the step.</p>",
                        badge="Level 2",
                        tla="UNCHANGED <<x, ...>>",
                    ),
                    _api(
                        "always",
                        "always(formula: bool) -> bool",
                        "<p>Temporal box operator: <code>formula</code> holds in every state of the behaviour.</p>",
                        badge="Level 3",
                        tla="[]P",
                    ),
                    _api(
                        "eventually",
                        "eventually(formula: bool) -> bool",
                        "<p>Temporal diamond operator: <code>formula</code> holds in at least one state of the behaviour.</p>",
                        badge="Level 3",
                        tla="<>P",
                    ),
                    _api(
                        "leads_to",
                        "leads_to(cause: bool, effect: bool) -> bool",
                        "<p>Temporal leads-to: whenever <code>cause</code> holds, <code>effect</code> eventually holds.</p>",
                        badge="Level 3",
                        tla="P ~> Q",
                    ),
                    _api(
                        "weak_fairness",
                        "weak_fairness(action: Any, *, on: Any = None) -> bool",
                        "<p>Weak fairness assumption inside <code>Fairness</code>: if <code>action</code> stays continuously enabled, it must eventually occur. <code>on</code> defaults to all variables.</p>",
                        badge="Level 3 (Fairness)",
                        tla="WF_vars(A)",
                    ),
                    _api(
                        "strong_fairness",
                        "strong_fairness(action: Any, *, on: Any = None) -> bool",
                        "<p>Strong fairness assumption inside <code>Fairness</code>: if <code>action</code> is enabled infinitely often, it must eventually occur. <code>on</code> defaults to all variables.</p>",
                        badge="Level 3 (Fairness)",
                        tla="SF_vars(A)",
                    ),
                ]
            ),
        },
        {
            "section": "API Reference",
            "tab": "api",
            "slug": "api/models",
            "title": "Models & Front-End API",
            "description": "API reference for Model, ModelValue, Symmetry, temporal_typing.frontend.load, Program, and the CLI.",
            "keywords": "api model modelvalue symmetry frontend load program diagnostic cli",
            "body": "\n".join(
                [
                    "<p>Model configuration classes from <code>temporal_typing</code> and the shared static front-end API in <code>temporal_typing.frontend</code>.</p>",
                    '<h2 id="model-types">Model Declarations</h2>',
                    _api(
                        "Model",
                        "Model(spec, *, constants={}, domains={}, actions=None, invariants=None, properties=None, state_constraint=None, action_constraint=None, check_deadlock=True)",
                        "<p>Frozen dataclass describing a finite model-checking configuration for a specification class or contract function.</p>",
                        params=[
                            (
                                "spec",
                                "type | Callable",
                                "Specification class decorated with <code>@spec</code> or a contract function.",
                            ),
                            ("constants", "Mapping[str, Any]", "Concrete values for <code>Constant</code> fields, by name."),
                            (
                                "domains",
                                "Mapping[Any, Iterable[Any]]",
                                "Finite collections keyed by type (class, alias, or <code>TypeVar</code>).",
                            ),
                            (
                                "actions / invariants / properties",
                                "Sequence[str] | None",
                                "Optional clause-name filters (<code>None</code> checks all; <code>()</code> checks none).",
                            ),
                            (
                                "state_constraint / action_constraint",
                                "Callable[..., bool] | None",
                                "Predicates bounding reachable states or steps.",
                            ),
                            ("check_deadlock", "bool", "Whether deadlock states fail checking (default <code>True</code>)."),
                        ],
                    ),
                    _api(
                        "ModelValue",
                        "class ModelValue(name: str)",
                        "<p>Base class for opaque, symmetric TLA⁺ model values. Subclass it to declare a distinct sort (e.g., <code>class Proc(ModelValue): pass</code>). Values compare equal only to identical sort + name.</p>",
                        example='class Proc(ModelValue):\n    pass\n\nPROCS = frozenset({Proc("p1"), Proc("p2")})',
                    ),
                    _api(
                        "Symmetry",
                        "class Symmetry(frozenset[T])",
                        "<p>A <code>frozenset</code> of <code>ModelValue</code>s declaring permutation symmetry for state-space reduction. Dropped with <code>symmetry-dropped</code> warning when checking temporal properties or refinement.</p>",
                        tla="SYMMETRY Permutations(S)",
                    ),
                    '<h2 id="frontend-api">Shared Front-End (<code>temporal_typing.frontend</code>)</h2>',
                    _api(
                        "load",
                        "temporal_typing.frontend.load(paths: Iterable[PathArg], roots: Iterable[PathArg] = ()) -> Program",
                        "<p>Reads Python files and directories statically without importing or executing them, resolves local imports, merges MRO inheritance, infers action frames, resolves domains, and collects all diagnostics.</p>",
                        example='from temporal_typing.frontend import load\n\nprogram = load(["examples/"])\nfor model in program.models:\n    if program.errors_of(model):\n        print("ERROR:", model.name, program.errors_of(model))\n    else:\n        print("READY:", model.name)',
                    ),
                    _api(
                        "Program",
                        "class Program(specs, contracts, models, diagnostics)",
                        "<p>Immutable IR returned by <code>load()</code>. Properties <code>.errors</code> and <code>.warnings</code> filter diagnostics globally; <code>.diagnostics_of(model)</code> and <code>.errors_of(model)</code> return diagnostics scoped to what a specific model reads.</p>",
                    ),
                    '<h2 id="cli">Front-End CLI</h2>',
                    _code(
                        "bash",
                        """python -m temporal_typing [--root DIR] [--json] [-q] PATH ...

# Options:
#   --root DIR   Additional import search directory
#   --json       Emit structured JSON (specs, contracts, models, diagnostics)
#   -q, --quiet  Print diagnostics only (exit 0 on 0 errors, 1 on any error)""",
                    ),
                ]
            ),
        },
        # =====================================================================
        # SECTION 4: EXAMPLES & REFERENCE
        # =====================================================================
        {
            "section": "Examples",
            "tab": "examples",
            "slug": "examples",
            "title": "Examples Gallery",
            "description": "All eight annotated specifications from examples/ with verdicts and interactive Tour links.",
            "keywords": "examples hour_clock die_hard bank_account bounded_queue contracts mutex semaphore two_phase_commit",
            "body": _load_examples_page(),
        },
        {
            "section": "Reference",
            "tab": "get-started",
            "slug": "benchmarks",
            "title": "Performance & Benchmarks",
            "description": "Front-end parse and validation benchmarks and zero-runtime-cost design.",
            "keywords": "benchmarks performance speed timing front-end",
            "body": _load_benchmarks_page(),
        },
        {
            "section": "Reference",
            "tab": "get-started",
            "slug": "changelog",
            "title": "Changelog & Roadmap",
            "description": "Release history and roadmap toward 1.0.0.",
            "keywords": "changelog releases version roadmap 0.6.0 1.0.0",
            "body": _load_changelog_page(),
        },
    ]
