(function() {
  const CFG = window.TOUR_CONFIG;
  const editor = document.getElementById("code-input");
  const highlight = document.getElementById("code-highlight");
  const gutter = document.getElementById("gutter");
  const editorWrap = document.getElementById("editor-wrap");
  const outEl = document.getElementById("output-scroll");
  const tlaEl = document.getElementById("tla-pane");
  const btnCheck = document.getElementById("btn-check");
  const btnReset = document.getElementById("btn-reset");
  const btnHint = document.getElementById("btn-hint");
  const btnSolution = document.getElementById("btn-solution");
  const btnSyntax = document.getElementById("btn-syntax");
  const tabOutput = document.getElementById("tab-output");
  const tabTla = document.getElementById("tab-tla");
  const btnToc = document.getElementById("btn-toc");
  const tocDrawer = document.getElementById("toc-drawer");
  const tocBackdrop = document.getElementById("drawer-backdrop");
  const tocClose = document.getElementById("toc-close");

  let syntaxOn = true;
  let hintVisible = false;

  // The language the lesson is shown in, and the code edited in each
  const FILE = { python: "lesson.py", ts: "lesson.ts" };
  let lang = document.documentElement.dataset.lang === "ts" ? "ts" : "python";
  const edited = {};
  const cur = () => CFG.langs[lang];

  // --- Utilities ---
  function escHtml(s) {
    return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  }

  // --- Python Syntax Highlighter ---
  const PY_KW = new Set([
    "from","import","as","class","def","return","if","elif","else","for","while",
    "in","not","and","or","is","pass","assert","raise","lambda","True","False","None","with","try","except"
  ]);
  const TT_KW = new Set([
    "Action","ActionInvariant","Assume","Constant","Ensures","Fairness","Ghost",
    "Init","Invariant","Model","ModelValue","Modifies","Property","Pure","Refines",
    "Requires","State","Symmetry","Where","spec","prime","unchanged","enabled",
    "implies","choose","always","eventually","leads_to","weak_fairness","strong_fairness"
  ]);
  const PY_BI = new Set([
    "int","bool","str","tuple","list","set","frozenset","dict","range","len","min","max",
    "sum","abs","all","any","Annotated","Protocol","Generic","TypeVar","Literal","Enum","dataclass"
  ]);

  function highlightPython(code) {
    const tokenRe = /(#[^\n]*)|(\x22\x22\x22[\s\S]*?\x22\x22\x22|'''[\s\S]*?'''|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*')|(@[A-Za-z_]\w*)|(\b\d+\b)|(\b[A-Za-z_]\w*\b)/g;
    let out = "";
    let last = 0;
    let m;
    while ((m = tokenRe.exec(code)) !== null) {
      if (m.index > last) out += escHtml(code.slice(last, m.index));
      const [full, cmt, str, dec, num, ident] = m;
      if (cmt) out += '<span class="tok-cmt">' + escHtml(cmt) + '</span>';
      else if (str) out += '<span class="tok-str">' + escHtml(str) + '</span>';
      else if (dec) out += '<span class="tok-dec">' + escHtml(dec) + '</span>';
      else if (num) out += '<span class="tok-num">' + escHtml(num) + '</span>';
      else if (ident) {
        if (PY_KW.has(ident)) out += '<span class="tok-kw">' + escHtml(ident) + '</span>';
        else if (TT_KW.has(ident)) out += '<span class="tok-tt">' + escHtml(ident) + '</span>';
        else if (PY_BI.has(ident)) out += '<span class="tok-bi">' + escHtml(ident) + '</span>';
        else out += escHtml(ident);
      }
      last = tokenRe.lastIndex;
    }
    if (last < code.length) out += escHtml(code.slice(last));
    return out + "\n";
  }

  // --- TypeScript Syntax Highlighter ---
  const TS_KW = new Set([
    "import","from","export","const","let","var","class","abstract","extends","implements","function","return",
    "if","else","for","of","in","while","do","break","continue","new","this","super","type","interface","readonly",
    "void","true","false","undefined","null","typeof","keyof","as","throw","get","set","static","private","public"
  ]);
  const TT_TS = new Set([
    "spec","action","init","invariant","actionInvariant","assume","property","fairness","requires","ensures",
    "modifies","refines","contract","prime","unchanged","enabled","implies","always","eventually","leadsTo",
    "weakFairness","strongFairness","forall","exists","choose","equal","range","symmetry","modelValue","assert",
    "Model","State","Constant","Ghost","Pure","Where","ModelValue"
  ]);
  const TS_BI = new Set(["number","string","boolean","bigint","unknown","never","Set","Map","ReadonlySet","ReadonlyMap","Math"]);

  function highlightTs(code) {
    const tokenRe = /(\/\/[^\n]*|\/\*[\s\S]*?\*\/)|("(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`)|(@[A-Za-z_]\w*)|(\b\d+n?\b)|(\b[A-Za-z_$][\w$]*\b)/g;
    let out = "";
    let last = 0;
    let m;
    while ((m = tokenRe.exec(code)) !== null) {
      if (m.index > last) out += escHtml(code.slice(last, m.index));
      const [, cmt, str, dec, num, ident] = m;
      if (cmt) out += '<span class="tok-cmt">' + escHtml(cmt) + '</span>';
      else if (str) out += '<span class="tok-str">' + escHtml(str) + '</span>';
      else if (dec) out += '<span class="tok-dec">' + escHtml(dec) + '</span>';
      else if (num) out += '<span class="tok-num">' + escHtml(num) + '</span>';
      else if (TS_KW.has(ident)) out += '<span class="tok-kw">' + escHtml(ident) + '</span>';
      else if (TT_TS.has(ident)) out += '<span class="tok-tt">' + escHtml(ident) + '</span>';
      else if (TS_BI.has(ident)) out += '<span class="tok-bi">' + escHtml(ident) + '</span>';
      else out += escHtml(ident);
      last = tokenRe.lastIndex;
    }
    if (last < code.length) out += escHtml(code.slice(last));
    return out + "\n";
  }

  function updateEditor() {
    const code = editor.value;
    highlight.innerHTML = lang === "ts" ? highlightTs(code) : highlightPython(code);
    const lines = code.split("\n").length;
    let g = "";
    for (let i = 1; i <= lines; i++) g += i + "\n";
    gutter.textContent = g;
    syncScroll();
  }

  function syncScroll() {
    highlight.scrollTop = editor.scrollTop;
    highlight.scrollLeft = editor.scrollLeft;
    gutter.scrollTop = editor.scrollTop;
  }

  editor.addEventListener("input", updateEditor);
  editor.addEventListener("scroll", syncScroll);
  editor.addEventListener("keydown", function(e) {
    if (e.key === "Enter" && e.shiftKey) {
      e.preventDefault();
      runCheck();
      return;
    }
    if (e.key === "Tab") {
      e.preventDefault();
      const s = editor.selectionStart, end = editor.selectionEnd;
      const val = editor.value;
      if (e.shiftKey) {
        const lineStart = val.lastIndexOf("\n", s - 1) + 1;
        if (val.slice(lineStart, lineStart + 4) === "    ") {
          editor.value = val.slice(0, lineStart) + val.slice(lineStart + 4);
          editor.selectionStart = Math.max(lineStart, s - 4);
          editor.selectionEnd = Math.max(lineStart, end - 4);
          updateEditor();
        }
      } else {
        editor.value = val.slice(0, s) + "    " + val.slice(end);
        editor.selectionStart = editor.selectionEnd = s + 4;
        updateEditor();
      }
    }
  });

  // --- Tabs, Syntax Toggle, TOC Drawer, Keyboard Navigation ---
  btnSyntax.addEventListener("click", function() {
    syntaxOn = !syntaxOn;
    btnSyntax.classList.toggle("active", syntaxOn);
    editorWrap.classList.toggle("no-syntax", !syntaxOn);
  });

  function showTab(which) {
    const isOut = which === "output";
    tabOutput.classList.toggle("active", isOut);
    tabTla.classList.toggle("active", !isOut);
    outEl.style.display = isOut ? "block" : "none";
    tlaEl.style.display = isOut ? "none" : "block";
  }
  tabOutput.addEventListener("click", () => showTab("output"));
  tabTla.addEventListener("click", () => runTranslate());

  function setToc(open) {
    tocDrawer.classList.toggle("open", open);
    tocBackdrop.classList.toggle("open", open);
  }
  btnToc.addEventListener("click", () => setToc(true));
  tocClose.addEventListener("click", () => setToc(false));
  tocBackdrop.addEventListener("click", () => setToc(false));

  document.addEventListener("keydown", function(e) {
    if (e.key === "Escape") { setToc(false); return; }
    if (e.key === "Enter" && e.shiftKey && document.activeElement !== editor) {
      e.preventDefault();
      runCheck();
      return;
    }
    if (e.key === "PageUp" && CFG.prevUrl) {
      e.preventDefault();
      window.location.href = CFG.prevUrl;
    } else if (e.key === "PageDown" && CFG.nextUrl) {
      e.preventDefault();
      window.location.href = CFG.nextUrl;
    }
  });

  // --- Resizable Splitters ---
  (function initSplitters() {
    const vSplit = document.getElementById("v-splitter");
    const hSplit = document.getElementById("h-splitter");
    const leftPane = document.getElementById("left-pane");
    const workspace = document.getElementById("workspace");
    const outputWrap = document.getElementById("output-wrap");
    const rightPane = document.getElementById("right-pane");

    let dragV = false, dragH = false;
    vSplit.addEventListener("mousedown", function(e) {
      dragV = true; vSplit.classList.add("dragging"); e.preventDefault();
    });
    hSplit.addEventListener("mousedown", function(e) {
      dragH = true; hSplit.classList.add("dragging"); e.preventDefault();
    });
    window.addEventListener("mousemove", function(e) {
      if (dragV) {
        const rect = workspace.getBoundingClientRect();
        const pct = Math.max(24, Math.min(68, ((e.clientX - rect.left) / rect.width) * 100));
        leftPane.style.width = pct + "%";
      } else if (dragH) {
        const rect = rightPane.getBoundingClientRect();
        const outH = Math.max(110, Math.min(rect.height - 190, rect.bottom - e.clientY));
        outputWrap.style.flex = "0 0 " + outH + "px";
      }
    });
    window.addEventListener("mouseup", function() {
      dragV = false; dragH = false;
      vSplit.classList.remove("dragging");
      hSplit.classList.remove("dragging");
    });
  })();

  // --- Checking: Tanny in WebAssembly, on Python or on the TypeScript front-end's Temporal IR ---
  let tannyModPromise = null;
  let activeAbort = null;
  let lastTlaData = null;
  let selectedModelIdx = 0;
  let showPrelude = false;

  function canUseWasm() {
    try {
      return typeof window !== "undefined" && window.location && window.location.protocol !== "file:";
    } catch (_) {
      return false;
    }
  }

  function loadTannyWasm() {
    if (!canUseWasm()) return Promise.resolve(null);
    if (!tannyModPromise) {
      tannyModPromise = import("../tanny/index.js").catch(() => null);
    }
    return tannyModPromise;
  }

  // The TypeScript front-end, with TypeScript's compiler: loaded the first time a TypeScript lesson is checked
  let frontendPromise = null;
  function loadFrontend() {
    if (!frontendPromise) frontendPromise = import("../frontend.js");
    return frontendPromise;
  }

  /** What Tanny reads of the editor: the Python file, or the IR document of the TypeScript file. */
  async function tannyInput() {
    if (lang === "python") return { source: editor.value, file: "lesson.py" };
    const fe = await loadFrontend();
    return { source: fe.toJson(fe.read({ "lesson.ts": editor.value })), file: "lesson.json" };
  }

  const NO_WASM = '<div class="diag-line error">Tanny runs here in WebAssembly, which this page cannot load from a file. '
    + 'Serve the site over HTTP (<code>python -m http.server</code> in its directory) and open it from there.</div>';

  function renderTannyCheckResult(res) {
    let htmlOut = "";
    if (hintVisible && cur().hint) {
      htmlOut += '<div class="hint-box"><strong>Hint:</strong> ' + escHtml(cur().hint) + '</div>';
    }
    htmlOut += '<div class="fe-line">$ tanny check ' + FILE[lang] + '</div>';
    for (const u of (res.unread_errors || [])) {
      htmlOut += '<div class="diag-line error">' + escHtml(u) + '</div>';
    }
    if (!res.verdicts.length && !(res.unread_errors && res.unread_errors.length)) {
      htmlOut += '<div class="verdict-card err"><div class="verdict-head"><span class="badge err">ERROR</span><span>No Model(...) declaration found in file.</span></div></div>';
    }
    for (const v of res.verdicts) {
      const cls = v.verdict === "PASS" ? "pass" : (v.verdict === "FAIL" ? "fail" : "err");
      const what = [v.kind, v.name].filter(Boolean).join(" ");
      const headText = escHtml(v.model) + (what ? " — " + escHtml(what) : "");
      htmlOut += '<div class="verdict-card ' + cls + '">';
      htmlOut += '<div class="verdict-head"><span class="badge ' + cls + '">' + escHtml(v.verdict) + '</span><span>' + headText + '</span>';
      if (v.warnings && v.warnings.length) {
        htmlOut += '<span class="badge warn">warns ' + escHtml(v.warnings.join(", ")) + '</span>';
      }
      htmlOut += '</div>';
      if (v.detail) htmlOut += '<div class="verdict-detail">' + escHtml(v.detail) + '</div>';
      if (v.trace && v.trace.length) {
        htmlOut += '<div class="trace-box">';
        for (const line of v.trace) {
          if (line.startsWith("back to state ")) {
            htmlOut += '<div class="trace-loop">&#8635; ' + escHtml(line) + '</div>';
          } else {
            const colon = line.indexOf(":");
            if (colon !== -1) {
              htmlOut += '<div class="trace-step"><span class="trace-act">' + escHtml(line.slice(0, colon)) + '</span>: <span class="trace-state">' + escHtml(line.slice(colon + 1).trim()) + '</span></div>';
            } else {
              htmlOut += '<div class="trace-step">' + escHtml(line) + '</div>';
            }
          }
        }
        htmlOut += '</div>';
      }
      htmlOut += '</div>';
    }
    htmlOut += '<div class="output-footer">Checked with Tanny.</div>';
    outEl.innerHTML = htmlOut;
  }

  const PRELUDE = { python: "Py.tla", ts: "Ir.tla" };

  function renderTlaInspector() {
    if (!lastTlaData) {
      tlaEl.innerHTML = '<div class="tla-bar"><div class="tla-bar-left"><span class="engine-pill">reference</span><span>The lesson in TLA&#8314;; serve the site over HTTP for <code>tanny translate</code> of the edited code.</span></div></div><div class="tla-code-block"><pre>' + escHtml(CFG.tla || "") + '</pre></div>';
      return;
    }
    const { diagnostics, unread_errors, models } = lastTlaData;
    if (unread_errors && unread_errors.length) {
      let h = '<div class="tla-bar"><div class="tla-bar-left"><span class="engine-pill">tanny translate · wasm</span><span>Cannot translate: syntax/front-end error</span></div></div>';
      for (const e of unread_errors) h += '<div class="diag-line error">' + escHtml(e) + '</div>';
      tlaEl.innerHTML = h;
      return;
    }
    if (!models || !models.length) {
      tlaEl.innerHTML = '<div class="tla-bar"><div class="tla-bar-left"><span class="engine-pill">tanny translate · wasm</span><span>No Model(...) found to translate.</span></div></div>';
      return;
    }
    if (selectedModelIdx >= models.length) selectedModelIdx = 0;
    const m = models[selectedModelIdx];

    let h = '<div class="tla-bar"><div class="tla-bar-left"><span class="engine-pill">tanny translate · wasm</span>';
    models.forEach((mod, i) => {
      h += '<button type="button" class="tla-pill' + (i === selectedModelIdx ? ' active' : '') + '" data-tla-model="' + i + '">' + escHtml(mod.model) + '</button>';
    });
    h += '</div><div class="tla-bar-right">';
    if (!m.error) {
      h += '<button type="button" class="tla-pill' + (showPrelude ? ' active' : '') + '" id="btn-tla-prelude">' + (showPrelude ? 'Hide ' : 'Show ') + PRELUDE[lang] + '</button>';
      h += '<button type="button" class="tla-pill" id="btn-tla-copy">Copy TLA&#8314;</button>';
    }
    h += '</div></div>';

    if (m.error) {
      h += '<div class="diag-line error">' + escHtml(m.model) + ': ' + escHtml(m.error.code) + ': ' + escHtml(m.error.detail) + '</div>';
      tlaEl.innerHTML = h;
    } else {
      let copyText = "";
      for (const [modName, modSrc] of m.modules) {
        h += '<div class="tla-section-head">' + escHtml(modName) + '.tla</div>';
        h += '<div class="tla-code-block"><pre>' + escHtml(modSrc) + '</pre></div>';
        copyText += "\\* " + modName + ".tla\n" + modSrc + "\n\n";
      }
      h += '<div class="tla-section-head">Main.cfg</div>';
      h += '<div class="tla-code-block"><pre>' + escHtml(m.cfg) + '</pre></div>';
      copyText += "\\* Main.cfg\n" + m.cfg + "\n";
      if (showPrelude && m.files && m.files["Py.tla"]) {
        h += '<div class="tla-section-head">' + PRELUDE[lang] + ' (the semantics of ' + (lang === "ts" ? "the Temporal IR" : "Python") + ')</div>';
        h += '<div class="tla-code-block"><pre>' + escHtml(m.files["Py.tla"]) + '</pre></div>';
      }
      tlaEl.innerHTML = h;
      const copyBtn = document.getElementById("btn-tla-copy");
      if (copyBtn && navigator.clipboard) {
        copyBtn.addEventListener("click", () => {
          navigator.clipboard.writeText(copyText).then(() => {
            copyBtn.textContent = "Copied!";
            setTimeout(() => { copyBtn.textContent = "Copy TLA⁺"; }, 1200);
          });
        });
      }
      const preBtn = document.getElementById("btn-tla-prelude");
      if (preBtn) {
        preBtn.addEventListener("click", () => {
          showPrelude = !showPrelude;
          renderTlaInspector();
        });
      }
    }
    tlaEl.querySelectorAll("[data-tla-model]").forEach((btn) => {
      btn.addEventListener("click", () => {
        selectedModelIdx = Number(btn.getAttribute("data-tla-model"));
        renderTlaInspector();
      });
    });
  }

  async function runTranslate() {
    showTab("tla");
    const tanny = await loadTannyWasm();
    if (!tanny) {
      lastTlaData = null;
      renderTlaInspector();
      return;
    }
    tlaEl.innerHTML = '<div class="output-placeholder">Translating ' + FILE[lang] + ' to TLA&#8314; with Tanny (WASM)&hellip;</div>';
    try {
      const input = await tannyInput();
      lastTlaData = await tanny.translate(input.source, { file: input.file });
      renderTlaInspector();
    } catch (err) {
      lastTlaData = null;
      tlaEl.innerHTML = '<div class="diag-line error">tanny translate failed: ' + escHtml(err.message || err) + '</div>';
    }
  }

  async function runCheck() {
    showTab("output");
    if (activeAbort) {
      activeAbort.abort();
      activeAbort = null;
    }
    const tanny = await loadTannyWasm();
    if (!tanny) {
      outEl.innerHTML = '<div class="fe-line">$ tanny check ' + FILE[lang] + '</div>' + NO_WASM;
      return;
    }
    const ac = new AbortController();
    activeAbort = ac;
    const reading = lang === "ts" ? "Reading it with the TypeScript front-end, then running" : "Running";
    outEl.innerHTML = '<div class="fe-line">$ tanny check ' + FILE[lang] + '</div><div class="output-placeholder">' + reading + ' Tanny + Manyan (WebAssembly)&hellip;</div>';
    try {
      const input = await tannyInput();
      if (ac.signal.aborted) return;
      const res = await tanny.check(input.source, { file: input.file, signal: ac.signal });
      if (ac.signal.aborted) return;
      lastTlaData = { diagnostics: res.diagnostics, unread_errors: res.unread_errors, models: res.models };
      renderTannyCheckResult(res);
    } catch (err) {
      if (ac.signal.aborted) return;
      outEl.innerHTML = '<div class="fe-line">$ tanny check ' + FILE[lang] + '</div><div class="diag-line error">' + escHtml(err.message || err) + '</div>';
    } finally {
      if (activeAbort === ac) activeAbort = null;
    }
  }

  btnCheck.addEventListener("click", runCheck);
  btnReset.addEventListener("click", function() {
    editor.value = cur().code;
    hintVisible = false;
    updateEditor();
    outEl.innerHTML = '<div class="output-placeholder">Code reset. Click <strong>Check</strong> (or press <kbd>Shift</kbd>+<kbd>Enter</kbd>) to verify.</div>';
  });
  if (btnHint) {
    btnHint.addEventListener("click", function() {
      hintVisible = !hintVisible;
      showTab("output");
      if (hintVisible) {
        outEl.innerHTML = '<div class="hint-box"><strong>Hint:</strong> ' + escHtml(cur().hint) + '</div>' + outEl.innerHTML;
      } else {
        const hb = outEl.querySelector(".hint-box");
        if (hb) hb.remove();
      }
    });
  }
  if (btnSolution) {
    btnSolution.addEventListener("click", function() {
      editor.value = cur().solution;
      hintVisible = false;
      updateEditor();
      runCheck();
    });
  }

  // --- The language switch: the choice is kept, as the docs' code tabs keep it ---
  function setLang(next) {
    if (next === lang) return;
    edited[lang] = editor.value;
    lang = next;
    document.documentElement.dataset.lang = lang;
    try { localStorage.setItem("tt-docs-lang", lang); } catch (_) {}
    editor.value = edited[lang] ?? cur().code;
    hintVisible = false;
    lastTlaData = null;
    updateEditor();
    showTab("output");
    outEl.innerHTML = '<div class="output-placeholder">Click <strong>Check</strong> (or press <kbd>Shift</kbd>+<kbd>Enter</kbd>) to model-check ' + FILE[lang] + ' with <strong>Tanny</strong>.</div>';
  }
  document.querySelectorAll("[data-lang-btn]").forEach((b) => b.addEventListener("click", () => setLang(b.dataset.langBtn)));

  // Init editor
  editor.value = cur().code;
  updateEditor();
})();
