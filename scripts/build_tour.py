"""Render A Tour of Temporal Typing from docs/tour/src/ into a site directory.

docs/tour/src/modules.json lists the modules; their lessons are the
directories docs/tour/src/lessons/<module>/1, 2, .... A lesson's lesson.md
is its title, as front matter, and its prose in Markdown, rendered as the
docs' pages are. Its code is in Python and in TypeScript, as are its hint
and solution where it has them.

What the prose says of one language only is marked with the class py or ts:
<span class="py">...</span> inline, a line {: .py } under a paragraph or a
list item, a fence ```py for code, and <div class="py" markdown="1"> around
anything else. A callout is <div class="callout try" markdown="span">.
"""

from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "docs" / "tour" / "src"


@dataclass(frozen=True)
class Module:
    slug: str
    title: str
    description: str
    count: int


# The languages a lesson is in, and the extension of each one's files
LANGS = {"python": "py", "ts": "ts"}


@dataclass(frozen=True)
class Code:
    """A lesson in one language."""

    code: str
    hint: str | None
    solution: str | None


@dataclass(frozen=True)
class Lesson:
    module: Module
    num: int
    title: str
    prose: str
    tla: str
    langs: dict[str, Code]

    @property
    def path(self) -> str:
        return f"{self.module.slug}/{self.num}.html"


def _read(d: Path, name: str) -> str | None:
    return (d / name).read_text(encoding="utf-8") if (d / name).is_file() else None


FRONT_MATTER = re.compile(r"---\ntitle: (.+)\n---\n")


def prose(text: str) -> tuple[str, str]:
    """A lesson.md's title and its prose as HTML."""
    m = FRONT_MATTER.match(text)
    if not m:
        raise ValueError("a lesson.md starts with ---, title: ..., ---")
    body = markdown.markdown(text[m.end() :], extensions=["tables", "fenced_code", "attr_list", "md_in_html"])
    # a fence ```py or ```ts is code in that language only
    body = re.sub(
        r'<pre><code class="language-(py|ts)">([\s\S]*?)\n?</code></pre>', r'<pre class="\1"><code>\2</code></pre>', body
    )
    return m[1], body + "\n"


def lessons() -> list[Lesson]:
    """Every lesson of the tour, in order."""
    out: list[Lesson] = []
    for m in json.loads((SRC / "modules.json").read_text(encoding="utf-8")):
        dirs = sorted((d for d in (SRC / "lessons" / m["slug"]).iterdir() if d.is_dir()), key=lambda d: int(d.name))
        module = Module(m["slug"], m["title"], m["description"], len(dirs))
        for num, d in enumerate(dirs, 1):
            assert d.name == str(num), f"{d}: lessons are numbered 1, 2, ..."
            title, body = prose((d / "lesson.md").read_text(encoding="utf-8"))
            out.append(
                Lesson(
                    module=module,
                    num=num,
                    title=title,
                    prose=body,
                    tla=(d / "lesson.tla").read_text(encoding="utf-8"),
                    langs={
                        lang: Code(
                            code=(d / f"lesson.{ext}").read_text(encoding="utf-8"),
                            hint=_read(d, f"hint.{ext}.txt"),
                            solution=_read(d, f"solution.{ext}"),
                        )
                        for lang, ext in LANGS.items()
                    },
                )
            )
    return out


def _href(frm: Lesson, to: Lesson) -> str:
    """The link from one lesson's page to another's."""
    return f"{to.num}.html" if frm.module == to.module else f"../{to.path}"


def _toc(all_lessons: list[Lesson], cur: Lesson) -> str:
    parts = ['    <a class="toc-overview" href="../index.html">Tour Overview &amp; All Modules</a>\n']
    for module in dict.fromkeys(lesson.module for lesson in all_lessons):
        items = []
        for lesson in all_lessons:
            if lesson.module != module:
                continue
            current = ' class="current"' if lesson == cur else ""
            items.append(
                f'<li><a href="{_href(cur, lesson)}"{current}><span class="toc-num">{lesson.num}.</span>'
                f"<span>{html.escape(lesson.title, quote=False)}</span></a></li>"
            )
        parts.append(
            f'<div class="toc-mod">\n<div class="toc-mod-title">{html.escape(module.title, quote=False)}</div>\n'
            '<ul class="toc-list">\n' + "\n".join(items) + "\n</ul></div>\n"
        )
    return "".join(parts)


def _pager(all_lessons: list[Lesson], i: int) -> str:
    cur = all_lessons[i]
    if i > 0:
        p = all_lessons[i - 1]
        prev = f'<a class="pager-btn" href="{_href(cur, p)}" title="Previous (PageUp): {html.escape(p.title)}">&larr; Prev</a>'
    else:
        prev = '<span class="pager-btn disabled">&larr; Prev</span>'
    if i + 1 < len(all_lessons):
        n = all_lessons[i + 1]
        nxt = f'<a class="pager-btn" href="{_href(cur, n)}" title="Next (PageDown): {html.escape(n.title)}">Next &rarr;</a>'
    else:
        nxt = '<a class="pager-btn" href="../index.html" title="Back to Tour Overview">Overview &rarr;</a>'
    return f'        {prev}\n        <span class="pager-pos">{i + 1} / {len(all_lessons)}</span>\n        {nxt}\n'


def _page(template: str, all_lessons: list[Lesson], i: int) -> str:
    lesson = all_lessons[i]
    module = lesson.module
    config = {
        "module": module.slug,
        "num": lesson.num,
        "title": lesson.title,
        "langs": {lang: {"code": c.code, "hint": c.hint, "solution": c.solution} for lang, c in lesson.langs.items()},
        "tla": lesson.tla,
        "prevUrl": _href(lesson, all_lessons[i - 1]) if i > 0 else None,
        "nextUrl": _href(lesson, all_lessons[i + 1]) if i + 1 < len(all_lessons) else None,
    }
    hint = '<button class="btn" id="btn-hint" type="button">Hint</button>' if lesson.langs["python"].hint else ""
    solution = '<button class="btn" id="btn-solution" type="button">Solution</button>' if lesson.langs["python"].solution else ""
    mod_title = html.escape(module.title)
    title = html.escape(lesson.title)
    values = {
        "style": (SRC / "tour.css").read_text(encoding="utf-8"),
        "script": (SRC / "tour.js").read_text(encoding="utf-8"),
        "config": json.dumps(config).replace("</", "<\\/"),
        "title": title,
        "prose": lesson.prose,
        "pager": _pager(all_lessons, i),
        "toc": _toc(all_lessons, lesson),
        "tla": html.escape(lesson.tla),
        "buttons": f"          {hint}\n          {solution}\n",
        "description": f"{mod_title} — {title}: interactive Temporal Typing lesson with in-browser Tanny WebAssembly model checking and TLA+ translation.",
        "module_description": html.escape(module.description),
        "path": lesson.path,
        "crumb": f"{mod_title} &middot; {lesson.num}/{module.count}",
        "kicker": f"{mod_title} &middot; Page {lesson.num} of {module.count}",
    }
    out = template
    for key, value in values.items():
        out = out.replace("{{" + key + "}}", value)
    return out


def build(out_dir: Path) -> int:
    """Write every lesson's page under out_dir; return how many."""
    template = (SRC / "template.html").read_text(encoding="utf-8")
    all_lessons = lessons()
    for i, lesson in enumerate(all_lessons):
        dest = out_dir / lesson.path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(_page(template, all_lessons, i), encoding="utf-8")
    return len(all_lessons)
