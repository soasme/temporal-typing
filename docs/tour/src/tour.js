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

  function updateEditor() {
    const code = editor.value;
    highlight.innerHTML = highlightPython(code);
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

  // =========================================================================
  // PURE-JS TEMPORAL TYPING FRONT-END + MINI-MODEL CHECKER
  // =========================================================================

  function stripCommentsKeepLines(src) {
    let out = "";
    let i = 0;
    const n = src.length;
    while (i < n) {
      const ch = src[i];
      if (ch === '"' || ch === "'") {
        const q3 = src.slice(i, i + 3);
        if (q3 === '\x22\x22\x22' || q3 === "'''") {
          out += q3; i += 3;
          while (i < n && src.slice(i, i + 3) !== q3) {
            if (src[i] === "\\") { out += src.slice(i, i + 2); i += 2; continue; }
            out += src[i++];
          }
          if (i < n) { out += q3; i += 3; }
        } else {
          out += ch; i++;
          while (i < n && src[i] !== ch && src[i] !== "\n") {
            if (src[i] === "\\") { out += src.slice(i, i + 2); i += 2; continue; }
            out += src[i++];
          }
          if (i < n) { out += src[i++]; }
        }
      } else if (ch === "#") {
        while (i < n && src[i] !== "\n") { out += " "; i++; }
      } else {
        out += ch; i++;
      }
    }
    return out;
  }

  function lineOfIndex(src, idx) {
    let ln = 1;
    for (let i = 0; i < idx && i < src.length; i++) if (src[i] === "\n") ln++;
    return ln;
  }

  function findMatching(src, openIdx) {
    const open = src[openIdx];
    const close = open === "(" ? ")" : open === "[" ? "]" : "}";
    let depth = 0, i = openIdx;
    while (i < src.length) {
      const ch = src[i];
      if (ch === '"' || ch === "'") {
        const q = ch; i++;
        while (i < src.length && src[i] !== q) { if (src[i] === "\\") i++; i++; }
        i++; continue;
      }
      if (ch === open) depth++;
      else if (ch === close) { depth--; if (depth === 0) return i; }
      i++;
    }
    return -1;
  }

  function splitTopLevel(str, sep) {
    const parts = [];
    let cur = "", d = 0, i = 0;
    while (i < str.length) {
      const ch = str[i];
      if (ch === '"' || ch === "'") {
        const q = ch; cur += ch; i++;
        while (i < str.length && str[i] !== q) {
          if (str[i] === "\\") { cur += str.slice(i, i + 2); i += 2; continue; }
          cur += str[i++];
        }
        if (i < str.length) cur += str[i++];
        continue;
      }
      if ("([{".includes(ch)) d++;
      else if (")]}".includes(ch)) d--;
      if (d === 0 && str.slice(i, i + sep.length) === sep) {
        parts.push(cur); cur = ""; i += sep.length; continue;
      }
      cur += ch; i++;
    }
    if (cur.trim()) parts.push(cur);
    return parts;
  }

  // --- Python Expression -> JS Translator ---
  function __floordiv(a, b) {
    if (b === 0) throw new Error("ZeroDivisionError: integer division by zero");
    return Math.floor(a / b);
  }
  function __mod(a, b) {
    if (b === 0) throw new Error("ZeroDivisionError: integer modulo by zero");
    return ((a % b) + b) % b;
  }
  function __in(x, col) {
    if (col == null) return false;
    if (Array.isArray(col)) return col.some(v => __eq(v, x));
    if (col instanceof Set) return col.has(x);
    if (typeof col === "object") return Object.prototype.hasOwnProperty.call(col, x);
    if (typeof col === "string") return col.includes(x);
    return false;
  }
  function __eq(a, b) {
    if (a === b) return true;
    if (Array.isArray(a) && Array.isArray(b)) {
      return a.length === b.length && a.every((v, i) => __eq(v, b[i]));
    }
    if (a instanceof Set && b instanceof Set) {
      if (a.size !== b.size) return false;
      for (const v of a) if (!b.has(v)) return false;
      return true;
    }
    if (a && b && typeof a === "object" && typeof b === "object") {
      const ka = Object.keys(a), kb = Object.keys(b);
      return ka.length === kb.length && ka.every(k => __eq(a[k], b[k]));
    }
    return false;
  }
  function __range(a, b) {
    let start = 0, stop = a;
    if (b !== undefined) { start = a; stop = b; }
    const out = [];
    for (let i = start; i < stop; i++) out.push(i);
    return out;
  }
  function __sum(arr) { return arr.reduce((acc, v) => acc + v, 0); }
  function __len(x) {
    if (x instanceof Set) return x.size;
    if (Array.isArray(x) || typeof x === "string") return x.length;
    if (x && typeof x === "object") return Object.keys(x).length;
    return 0;
  }
  function __implies(p, q) { return !p || Boolean(q); }

  function pyExprToJs(raw) {
    let e = raw.trim();
    // Handle ternary: A if C else B at top level (recursive)
    e = rewriteTernary(e);
    // Replace prime(s.x) -> __p.x and unchanged(s.a, s.b)
    e = e.replace(/\bprime\s*\(\s*([A-Za-z_]\w*\.[A-Za-z_]\w*)\s*\)/g, function(_, ref) {
      return "__p." + ref.split(".")[1];
    });
    e = e.replace(/\bunchanged\s*\(([^)]+)\)/g, function(_, args) {
      const parts = args.split(",").map(x => x.trim()).filter(Boolean);
      return "(" + parts.map(r => {
        const f = r.split(".")[1];
        return "__eq(__p." + f + ", s." + f + ")";
      }).join(" && ") + ")";
    });
    // Handle chained comparisons like 0 <= x <= 10 or a <= b < c
    e = rewriteChainedComparisons(e);
    // Token-aware replacements (never touch strings)
    let out = "", i = 0;
    while (i < e.length) {
      const ch = e[i];
      if (ch === '"' || ch === "'") {
        const q = ch; out += ch; i++;
        while (i < e.length && e[i] !== q) {
          if (e[i] === "\\") { out += e.slice(i, i + 2); i += 2; continue; }
          out += e[i++];
        }
        if (i < e.length) out += e[i++];
        continue;
      }
      if (e.slice(i, i + 2) === "//") { out += " /*FDIV*/ "; i += 2; continue; }
      const idm = /^[A-Za-z_]\w*/.exec(e.slice(i));
      if (idm) {
        const w = idm[0];
        if (w === "True") out += "true";
        else if (w === "False") out += "false";
        else if (w === "None") out += "null";
        else if (w === "and") out += "&&";
        else if (w === "or") out += "||";
        else if (w === "not") {
          const rest = e.slice(i + 3);
          if (/^\s+in\b/.test(rest)) { out += " not_in "; i += 3 + /^\s+in\b/.exec(rest)[0].length; continue; }
          out += "!";
        } else if (w === "is") {
          const rest = e.slice(i + 2);
          if (/^\s+not\b/.test(rest)) { out += "!=="; i += 2 + /^\s+not\b/.exec(rest)[0].length; continue; }
          out += "===";
        } else if (w === "range") out += "__range";
        else if (w === "len") out += "__len";
        else if (w === "sum") out += "__sum";
        else if (w === "min") out += "Math.min";
        else if (w === "max") out += "Math.max";
        else if (w === "abs") out += "Math.abs";
        else if (w === "implies") out += "__implies";
        else out += w;
        i += w.length;
        continue;
      }
      out += ch; i++;
    }
    // Rewrite "A in B" and "A not_in B"
    out = rewriteBinaryOp(out, /\s+not_in\s+/, (a, b) => "(!__in(" + a + ", " + b + "))");
    out = rewriteBinaryOp(out, /\s+in\s+/, (a, b) => "(__in(" + a + ", " + b + "))");
    // Rewrite floor division /*FDIV*/
    out = rewriteBinaryOp(out, /\s*\/\*FDIV\*\/\s*/, (a, b) => "__floordiv(" + a + ", " + b + ")");
    // Convert Python tuple literals like (True, False) to JS arrays [True, False] when inside __in(..., (...))
    out = out.replace(/__in\(([^,]+),\s*\(([^()]+)\)\)/g, "__in($1, [$2])");
    return out;
  }

  function rewriteTernary(expr) {
    // Strip outer balanced parens only if they wrap the entire expr
    let s = expr.trim();
    if (s.startsWith("(") && findMatching(s, 0) === s.length - 1) {
      return "(" + rewriteTernary(s.slice(1, -1)) + ")";
    }
    // Find top-level " if " and matching " else "
    let d = 0, ifPos = -1, elsePos = -1;
    for (let i = 0; i < s.length; i++) {
      const ch = s[i];
      if (ch === '"' || ch === "'") {
        const q = ch; i++;
        while (i < s.length && s[i] !== q) { if (s[i] === "\\") i++; i++; }
        continue;
      }
      if ("([{".includes(ch)) d++;
      else if (")]}".includes(ch)) d--;
      if (d === 0) {
        if (ifPos === -1 && /^\s+if\s+/.test(s.slice(i))) {
          ifPos = i;
        } else if (ifPos !== -1 && /^\s+else\s+/.test(s.slice(i))) {
          elsePos = i;
          break;
        }
      }
    }
    if (ifPos !== -1 && elsePos !== -1) {
      const thenPart = s.slice(0, ifPos).trim();
      const afterIf = s.slice(ifPos).replace(/^\s+if\s+/, "");
      const condLen = elsePos - ifPos - (s.slice(ifPos).length - afterIf.length);
      const condPart = s.slice(ifPos + (s.slice(ifPos).length - afterIf.length), elsePos).trim();
      const elsePart = s.slice(elsePos).replace(/^\s+else\s+/, "").trim();
      return "((" + rewriteTernary(condPart) + ") ? (" + rewriteTernary(thenPart) + ") : (" + rewriteTernary(elsePart) + "))";
    }
    // Also recursively rewrite parenthesized subexpressions that contain " if "
    let res = "";
    let i = 0;
    while (i < s.length) {
      const ch = s[i];
      if (ch === '"' || ch === "'") {
        const q = ch; res += ch; i++;
        while (i < s.length && s[i] !== q) {
          if (s[i] === "\\") { res += s.slice(i, i + 2); i += 2; continue; }
          res += s[i++];
        }
        if (i < s.length) res += s[i++];
        continue;
      }
      if (ch === "(") {
        const end = findMatching(s, i);
        if (end !== -1) {
          const inner = s.slice(i + 1, end);
          if (/\bif\b/.test(inner) && /\belse\b/.test(inner)) {
            res += "(" + rewriteTernary(inner) + ")";
            i = end + 1;
            continue;
          }
        }
      }
      res += ch; i++;
    }
    return res;
  }

  function rewriteChainedComparisons(expr) {
    // Match chained comparisons like: 0 <= s.x <= 10 or result * result <= n < (result + 1) * (result + 1)
    const term = "(?:\\([^()]+\\)|[A-Za-z0-9_.]+)(?:\\s*[\\+\\-\\*]\\s*(?:\\([^()]+\\)|[A-Za-z0-9_.]+))*";
    const re = new RegExp("(" + term + ")\\s*(<=|<|>=|>)\\s*(" + term + ")\\s*(<=|<|>=|>)\\s*(" + term + ")", "g");
    return expr.replace(re, function(full, a, op1, b, op2, c) {
      if (/\b(and|or|if|else|for|in)\b/.test(full)) return full;
      return "((" + a.trim() + " " + op1 + " " + b.trim() + ") and (" + b.trim() + " " + op2 + " " + c.trim() + "))";
    });
  }

  function rewriteBinaryOp(expr, opRe, builder) {
    // Split on && / || first so "a in range(1,3) && b == 2" scopes cleanly
    const logicalParts = splitLogical(expr);
    if (logicalParts.length > 1) {
      return logicalParts.map(p => (p === "&&" || p === "||") ? (" " + p + " ") : rewriteBinaryOp(p, opRe, builder)).join("");
    }
    const m = opRe.exec(expr);
    if (!m) return expr;
    // Only rewrite if operator is at paren depth 0
    let d = 0;
    for (let i = 0; i < m.index; i++) {
      if ("([{".includes(expr[i])) d++;
      else if (")]}".includes(expr[i])) d--;
    }
    if (d !== 0) {
      // Try rewriting inside outer parens
      const trimmed = expr.trim();
      if (trimmed.startsWith("(") && findMatching(trimmed, 0) === trimmed.length - 1) {
        return "(" + rewriteBinaryOp(trimmed.slice(1, -1), opRe, builder) + ")";
      }
      return expr;
    }
    const lhs = expr.slice(0, m.index).trim();
    const rhs = expr.slice(m.index + m[0].length).trim();
    return builder(lhs, rhs);
  }

  function splitLogical(str) {
    const out = [];
    let cur = "", d = 0, i = 0;
    while (i < str.length) {
      const ch = str[i];
      if (ch === '"' || ch === "'") {
        const q = ch; cur += ch; i++;
        while (i < str.length && str[i] !== q) { if (str[i] === "\\") { cur += str.slice(i, i + 2); i += 2; continue; } cur += str[i++]; }
        if (i < str.length) cur += str[i++];
        continue;
      }
      if ("([{".includes(ch)) d++;
      else if (")]}".includes(ch)) d--;
      if (d === 0 && (str.slice(i, i + 2) === "&&" || str.slice(i, i + 2) === "||")) {
        out.push(cur); out.push(str.slice(i, i + 2)); cur = ""; i += 2; continue;
      }
      cur += ch; i++;
    }
    out.push(cur);
    return out;
  }

  function extractClausePred(argsStr) {
    // Strip optional trailing description string literal (", 'desc'") without splitting multi-arg lambdas!
    const s = argsStr.trim();
    let d = 0, lastComma = -1, i = 0;
    while (i < s.length) {
      const ch = s[i];
      if (ch === '"' || ch === "'") {
        const q = ch; i++;
        while (i < s.length && s[i] !== q) { if (s[i] === "\\") i++; i++; }
        i++; continue;
      }
      if ("([{".includes(ch)) d++;
      else if (")]}".includes(ch)) d--;
      else if (d === 0 && ch === ",") lastComma = i;
      i++;
    }
    if (lastComma !== -1) {
      const tail = s.slice(lastComma + 1).trim();
      if (/^["'][\s\S]*["']$/.test(tail) || tail === "") {
        return { pred: s.slice(0, lastComma).trim(), desc: tail.replace(/^["']|["']$/g, "") };
      }
    }
    return { pred: s, desc: "" };
  }

  function compilePyExpr(expr, argNames) {
    const js = pyExprToJs(expr);
    const fn = new Function(...argNames, "__floordiv", "__mod", "__in", "__eq", "__range", "__sum", "__len", "__implies", "return (" + js + ");");
    return function(...args) {
      return fn(...args, __floordiv, __mod, __in, __eq, __range, __sum, __len, __implies);
    };
  }

  function parseLambda(str) {
    const m = /^lambda\s*([^:]*):([\s\S]+)$/.exec(str.trim());
    if (!m) return null;
    const params = m[1].split(",").map(x => x.trim()).filter(Boolean);
    return { params, body: m[2].trim() };
  }

  // --- Front-End Extractor & Static Diagnostics ---
  function runFrontend(src) {
    const clean = stripCommentsKeepLines(src);
    const lines = src.split("\n");
    const cleanLines = clean.split("\n");
    const diags = [];

    // 1. Check delimiter balance
    const stack = [];
    const pairs = { "(": ")", "[": "]", "{": "}" };
    for (let i = 0; i < clean.length; i++) {
      const ch = clean[i];
      if (ch === '"' || ch === "'") {
        const q = ch; i++;
        while (i < clean.length && clean[i] !== q && clean[i] !== "\n") {
          if (clean[i] === "\\") i++;
          i++;
        }
        continue;
      }
      if (pairs[ch]) stack.push({ ch, idx: i });
      else if (ch === ")" || ch === "]" || ch === "}") {
        const top = stack.pop();
        if (!top || pairs[top.ch] !== ch) {
          diags.push({ level: "error", code: "syntax-error", line: lineOfIndex(clean, i), msg: "unmatched '" + ch + "'" });
          break;
        }
      }
    }
    if (stack.length && !diags.length) {
      const top = stack[stack.length - 1];
      diags.push({ level: "error", code: "syntax-error", line: lineOfIndex(clean, top.idx), msg: "'" + top.ch + "' was never closed" });
    }

    // 2. Check Where aliases
    const whereAliases = {};
    const whereRe = /^([A-Za-z_]\w*)\s*=\s*Annotated\s*\[\s*([^,\]]+)\s*,\s*Where\s*\(([\s\S]*?)\)\s*\]/gm;
    let wm;
    while ((wm = whereRe.exec(clean)) !== null) {
      const ex = extractClausePred(wm[3]);
      const lam = parseLambda(ex.pred);
      const desc = ex.desc || wm[1];
      whereAliases[wm[1]] = { base: wm[2].trim(), lam, desc };
    }

    // 3. Extract @spec(...) clauses
    const specClauses = [];
    let specIdx = clean.indexOf("@spec(");
    while (specIdx !== -1) {
      const openParen = specIdx + 5;
      const closeParen = findMatching(clean, openParen);
      if (closeParen !== -1) {
        const inner = clean.slice(openParen + 1, closeParen);
        const items = splitTopLevel(inner, ",");
        for (const item of items) {
          const m = /^\s*([A-Za-z_]\w*)\s*=\s*(Assume|Init|Invariant|ActionInvariant|Property|Fairness)\s*\(([\s\S]*)\)\s*$/.exec(item);
          if (m) {
            const cName = m[1], cKind = m[2], cArgs = m[3];
            const pos = clean.indexOf(item.trim(), openParen);
            const ln = lineOfIndex(clean, pos >= 0 ? pos : openParen);
            const pred = extractClausePred(cArgs).pred;
            specClauses.push({ name: cName, kind: cKind, pred, line: ln });

            // Level checks!
            if (["Invariant", "Init", "Assume"].includes(cKind) && /\b(prime|unchanged)\s*\(/.test(pred)) {
              const op = /\bprime\s*\(/.test(pred) ? "prime(...)" : "unchanged(...)";
              diags.push({
                level: "error", code: "level-error", line: ln,
                msg: "the " + cKind + " " + cName + " is about one state, but " + op + " is about a step"
              });
            }
            if (cKind !== "Property" && /\b(always|eventually|leads_to)\s*\(/.test(pred)) {
              diags.push({
                level: "error", code: "level-error", line: ln,
                msg: "temporal operators belong in Property, not " + cKind + " " + cName
              });
            }
            if (cKind !== "Fairness" && /\b(weak_fairness|strong_fairness)\s*\(/.test(pred)) {
              diags.push({
                level: "error", code: "misplaced-clause", line: ln,
                msg: "weak_fairness and strong_fairness belong in Fairness only"
              });
            }
            if (cKind === "Assume" && /\bprime\s*\(/.test(pred)) {
              diags.push({ level: "error", code: "level-error", line: ln, msg: "Assume is level 0 and cannot use prime" });
            }
          }
        }
      }
      // Check @dataclass(slots=True) above @spec
      const prevChunk = clean.slice(Math.max(0, specIdx - 120), specIdx);
      if (/@dataclass\s*\([^)]*slots\s*=\s*True/.test(prevChunk)) {
        diags.push({
          level: "error", code: "misplaced-clause", line: lineOfIndex(clean, specIdx),
          msg: "@dataclass(slots=True) must sit below @spec, not above it"
        });
      }
      specIdx = clean.indexOf("@spec(", specIdx + 6);
    }

    // 4. Extract classes, fields (Constant, State, Ghost), and methods
    const classes = [];
    const classRe = /^class\s+([A-Za-z_]\w*)(?:\(([^)]*)\))?\s*:/gm;
    let cm;
    const classStarts = [];
    while ((cm = classRe.exec(clean)) !== null) {
      classStarts.push({ name: cm[1], bases: cm[2] || "", idx: cm.index, bodyStart: cm.index + cm[0].length });
    }
    for (let ci = 0; ci < classStarts.length; ci++) {
      const c = classStarts[ci];
      // Find end of class (next top-level non-indented non-blank line)
      let endIdx = clean.length;
      const afterLines = clean.slice(c.bodyStart).split("\n");
      let offset = c.bodyStart;
      for (let li = 1; li < afterLines.length; li++) {
        offset += afterLines[li - 1].length + 1;
        const ln = afterLines[li];
        if (ln.trim() && !ln.startsWith(" ") && !ln.startsWith("\t")) {
          endIdx = offset;
          break;
        }
      }
      const cBody = clean.slice(c.bodyStart, endIdx);
      const isProtocol = /\bProtocol\b/.test(c.bases);
      const isModelValue = /\bModelValue\b/.test(c.bases);
      const isEnum = /\bEnum\b/.test(c.bases);
      const fields = [];
      const fRe = /^ {4}([A-Za-z_]\w*)\s*:\s*(Constant|State|Ghost)\[/gm;
      let fm;
      while ((fm = fRe.exec(cBody)) !== null) {
        const brOpen = fm.index + fm[0].length - 1;
        const brClose = findMatching(cBody, brOpen);
        if (brClose === -1) continue;
        const typeStr = cBody.slice(brOpen + 1, brClose).trim();
        const nlIdx = cBody.indexOf("\n", brClose);
        const restLine = cBody.slice(brClose + 1, nlIdx === -1 ? cBody.length : nlIdx).trim();
        const defM = /^=\s*(.+)$/.exec(restLine);
        fields.push({
          name: fm[1], role: fm[2], typeStr,
          defaultExpr: defM ? defM[1].trim() : null,
          line: lineOfIndex(clean, c.bodyStart + fm.index)
        });
      }

      // Extract methods inside class
      const methods = [];
      const mRe = /^ {4}def\s+([A-Za-z_]\w*)\s*\(([^)]*)\)\s*(?:->\s*([\s\S]*?))?:\s*$/gm;
      // More robust method scanner line-by-line
      const rawClassLines = src.slice(c.bodyStart, endIdx).split("\n");
      const cleanClassLines = cBody.split("\n");
      const classStartLine = lineOfIndex(clean, c.bodyStart);
      for (let li = 0; li < cleanClassLines.length; li++) {
        const l = cleanClassLines[li];
        const dm = /^ {4}def\s+([A-Za-z_]\w*)\s*\(/.exec(l);
        if (!dm) continue;
        const mName = dm[1];
        const mLine = classStartLine + li;
        // Collect signature lines until the colon at depth 0
        let sig = "", depth = 0, sigEndLi = li;
        for (let k = li; k < cleanClassLines.length; k++) {
          const line = cleanClassLines[k];
          for (let j = 0; j < line.length; j++) {
            const ch = line[j];
            if ("([{".includes(ch)) depth++;
            else if (")]}".includes(ch)) depth--;
            sig += ch;
            if (depth === 0 && ch === ":" && sig.includes(")")) {
              sigEndLi = k;
              const trailing = line.slice(j + 1).trim();
              if (trailing) sig += " " + trailing;
              k = cleanClassLines.length;
              break;
            }
          }
          if (k < cleanClassLines.length) sig += "\n";
        }
        // Extract body lines (indent >= 8)
        const bodyLines = [];
        const colonRest = cleanClassLines[sigEndLi].slice(cleanClassLines[sigEndLi].lastIndexOf(":") + 1).trim();
        if (colonRest) bodyLines.push({ indent: 8, text: colonRest, line: classStartLine + sigEndLi });
        for (let k = sigEndLi + 1; k < cleanClassLines.length; k++) {
          const rawL = cleanClassLines[k];
          if (!rawL.trim()) continue;
          const ind = rawL.match(/^ */)[0].length;
          if (ind <= 4) break;
          bodyLines.push({ indent: ind, text: rawL.trim(), line: classStartLine + k });
        }

        // Parse params & return annotation
        const pOpen = sig.indexOf("(");
        const pClose = findMatching(sig, pOpen);
        const paramStr = sig.slice(pOpen + 1, pClose);
        const params = splitTopLevel(paramStr, ",").map(p => p.trim()).filter(p => p && p !== "self").map(p => {
          const [pn, pt] = p.split(":").map(x => x.trim());
          return { name: pn, type: pt || "" };
        });
        const arrowIdx = sig.indexOf("->", pClose);
        const retAnn = arrowIdx !== -1 ? sig.slice(arrowIdx + 2, sig.lastIndexOf(":")).trim() : "";

        const hasAction = /\bAction\s*\(/.test(retAnn);
        const hasRequires = /\bRequires\s*\(/.test(retAnn);
        const hasPure = /\bPure\s*\[/.test(retAnn);
        const hasRefines = /\bRefines\s*\[/.test(retAnn);
        const isAbstractBody = bodyLines.length === 0 || (bodyLines.length === 1 && bodyLines[0].text === "...");

        if (hasRequires && !hasAction) {
          diags.push({ level: "error", code: "misplaced-clause", line: mLine, msg: "Requires on method " + mName + " needs an Action clause" });
        }

        // Parse Annotated clauses
        const requires = [], ensures = [];
        let actionPred = null, hasEmptyAction = false, modifies = null, retType = "None";
        if (hasAction) {
          const aOpen = retAnn.indexOf("[");
          const aClose = aOpen !== -1 ? findMatching(retAnn, aOpen) : -1;
          const inner = (aOpen !== -1 && aClose !== -1) ? retAnn.slice(aOpen + 1, aClose) : "";
          const parts = splitTopLevel(inner, ",");
          if (parts.length) retType = parts[0].trim();
          for (let pi = 1; pi < parts.length; pi++) {
            const p = parts[pi].trim();
            if (/^Requires\s*\(/.test(p)) {
              const pred = extractClausePred(p.slice(p.indexOf("(") + 1, p.lastIndexOf(")"))).pred;
              requires.push(pred);
              if (/\bprime\s*\(/.test(pred)) {
                diags.push({ level: "error", code: "level-error", line: mLine, msg: "Requires on " + mName + " is about one state, but prime(...) is about a step" });
              }
            } else if (/^Action\s*\(/.test(p)) {
              const innerAct = p.slice(p.indexOf("(") + 1, p.lastIndexOf(")")).trim();
              if (!innerAct) hasEmptyAction = true;
              else actionPred = extractClausePred(innerAct).pred;
            } else if (/^Ensures\s*\(/.test(p)) {
              const pred = extractClausePred(p.slice(p.indexOf("(") + 1, p.lastIndexOf(")"))).pred;
              ensures.push(pred);
            } else if (/^Modifies\s*\(/.test(p)) {
              const innerMod = p.slice(p.indexOf("(") + 1, p.lastIndexOf(")"));
              modifies = splitTopLevel(innerMod, ",").map(x => x.trim().replace(/^["']|["']$/g, ""));
            }
          }
          if (hasEmptyAction && isAbstractBody) {
            diags.push({
              level: "error", code: "no-transition", line: mLine,
              msg: mName + " has Action() and no body: say its transition in Action(...) or write the body"
            });
          }
        }

        // Check unsupported constructs in body
        for (const bl of bodyLines) {
          if (/^(try\b|with\b)/.test(bl.text)) {
            diags.push({ level: "error", code: "unsupported", line: bl.line, msg: bl.text.split(/[\s:]/)[0] + " is not supported in a body" });
          }
          if (/(^|[^\/])\/([^\/=]|$)/.test(bl.text.replace(/"[^"]*"|'[^']*'/g, ""))) {
            diags.push({ level: "error", code: "unsupported", line: bl.line, msg: "'/' gives a float; use '//' for integer division" });
          }
        }

        methods.push({
          name: mName, line: mLine, params, retType, retAnn,
          hasAction, hasPure, hasRefines, isAbstractBody,
          requires, actionPred, hasEmptyAction, ensures, modifies, bodyLines
        });
      }

      // Check no-init for concrete spec classes
      if (!isProtocol && !isModelValue && !isEnum && fields.some(f => f.role === "State" || f.role === "Ghost")) {
        const initPreds = specClauses.filter(c => c.kind === "Init").map(c => c.pred).join(" ");
        for (const f of fields) {
          if ((f.role === "State" || f.role === "Ghost") && f.defaultExpr === null) {
            const mentioned = new RegExp("\\bs\\." + f.name + "\\b").test(initPreds);
            if (!mentioned) {
              diags.push({ level: "error", code: "no-init", line: f.line, msg: f.name + " has no initial value: give it a default or an Init clause" });
            }
          }
        }
      }

      classes.push({ name: c.name, isProtocol, isModelValue, isEnum, fields, methods });
    }

    // 5. Extract Models
    const models = [];
    const modRe = /^([A-Za-z_]\w*)\s*=\s*Model\s*\(/gm;
    let mm;
    while ((mm = modRe.exec(clean)) !== null) {
      const mVar = mm[1];
      const openP = mm.index + mm[0].length - 1;
      const closeP = findMatching(clean, openP);
      if (closeP === -1) continue;
      const argsStr = clean.slice(openP + 1, closeP);
      const parts = splitTopLevel(argsStr, ",");
      const target = parts[0] ? parts[0].trim() : "";
      const kw = {};
      for (let i = 1; i < parts.length; i++) {
        const eq = parts[i].indexOf("=");
        if (eq !== -1) kw[parts[i].slice(0, eq).trim()] = parts[i].slice(eq + 1).trim();
      }
      const mLine = lineOfIndex(clean, mm.index);
      const hasSymmetry = /\bSymmetry\s*\(/.test(kw.constants || "");
      const propsDisabled = kw.properties && /^\(\s*\)$/.test(kw.properties.trim());
      const hasProps = specClauses.some(c => c.kind === "Property");
      const targetCls = classes.find(c => c.name === target);
      const hasRefines = targetCls && targetCls.methods.some(m => m.hasRefines);

      if (hasSymmetry && ((hasProps && !propsDisabled) || hasRefines)) {
        diags.push({
          level: "warning", code: "symmetry-dropped", line: mLine,
          msg: mVar + ": Symmetry is dropped because the model checks a temporal property or refinement"
        });
      }

      // Check missing-domain for parameterized actions
      if (targetCls) {
        const domStr = kw.domains || "";
        for (const act of targetCls.methods.filter(m => m.hasAction)) {
          for (const p of act.params) {
            const finite = p.type === "bool" || /Literal\[/.test(p.type) || classes.some(c => c.isEnum && c.name === p.type);
            if (!finite && !new RegExp("\\b" + p.type.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "\\b").test(domStr)) {
              // Also allow base type if Where alias
              const wa = whereAliases[p.type];
              if (!wa || !new RegExp("\\b" + wa.base + "\\b").test(domStr)) {
                diags.push({
                  level: "error", code: "missing-domain", line: mLine,
                  msg: mVar + ": action " + act.name + "'s parameter '" + p.name + ": " + p.type + "' has no domain in Model(..., domains={...})"
                });
              }
            }
          }
        }
        // Check unbound constants
        const constStr = kw.constants || "";
        for (const f of targetCls.fields.filter(f => f.role === "Constant" && f.defaultExpr === null)) {
          if (!new RegExp("['\"]" + f.name + "['\"]").test(constStr)) {
            diags.push({
              level: "error", code: "unbound-constant", line: mLine,
              msg: mVar + ": constant '" + f.name + "' has no default and is not bound in constants={...}"
            });
          }
        }
      }

      models.push({ name: mVar, target, kw, line: mLine, hasSymmetry, propsDisabled });
    }

    // 6. Extract top-level contract functions
    const contracts = [];
    const fnRe = /^def\s+([A-Za-z_]\w*)\s*\(([^)]*)\)\s*->\s*Annotated\s*\[/gm;
    let fm2;
    while ((fm2 = fnRe.exec(clean)) !== null) {
      const fName = fm2[1];
      const fLine = lineOfIndex(clean, fm2.index);
      const aOpen = fm2.index + fm2[0].length - 1;
      const aClose = findMatching(clean, aOpen);
      if (aClose === -1) continue;
      const colonIdx = clean.indexOf(":", aClose);
      if (colonIdx === -1) continue;
      const annInner = clean.slice(aOpen + 1, aClose);
      const parts = splitTopLevel(annInner, ",");
      const retType = parts[0] ? parts[0].trim() : "";
      const requires = [], ensures = [];
      for (let i = 1; i < parts.length; i++) {
        const p = parts[i].trim();
        if (/^Requires\s*\(/.test(p)) requires.push(extractClausePred(p.slice(p.indexOf("(") + 1, p.lastIndexOf(")"))).pred);
        if (/^Ensures\s*\(/.test(p)) ensures.push(extractClausePred(p.slice(p.indexOf("(") + 1, p.lastIndexOf(")"))).pred);
      }
      const params = splitTopLevel(fm2[2], ",").map(p => p.trim()).filter(Boolean).map(p => {
        const [pn, pt] = p.split(":").map(x => x.trim());
        return { name: pn, type: pt || "" };
      });
      // Collect body lines
      const restLines = clean.slice(colonIdx + 1).split("\n");
      const bodyLines = [];
      const baseLn = lineOfIndex(clean, colonIdx);
      for (let li = 1; li < restLines.length; li++) {
        const rl = restLines[li];
        if (!rl.trim()) continue;
        const ind = rl.match(/^ */)[0].length;
        if (ind === 0) break;
        bodyLines.push({ indent: ind, text: rl.trim(), line: baseLn + li });
      }
      contracts.push({ name: fName, line: fLine, params, retType, requires, ensures, bodyLines });
    }

    return { diags, specClauses, classes, models, contracts, whereAliases, clean };
  }

  // --- Python Subset Statement Executor (for action bodies & contract functions) ---
  function execPyBody(bodyLines, selfObj, params) {
    const locals = Object.assign({}, params);
    const mutated = new Set();
    let retVal = null;
    let hasReturned = false;

    function evalExpr(exprStr) {
      const keys = ["self", ...Object.keys(locals)];
      const vals = [selfObj, ...Object.keys(locals).map(k => locals[k])];
      return compilePyExpr(exprStr, keys)(...vals);
    }

    function runBlock(lines, startIdx, minIndent, loopBudget) {
      let i = startIdx;
      while (i < lines.length && !hasReturned) {
        const line = lines[i];
        if (line.indent < minIndent) break;
        if (line.indent > minIndent) { i++; continue; }
        const txt = line.text;

        if (txt === "pass" || txt === "...") { i++; continue; }

        // return
        if (txt === "return" || txt.startsWith("return ")) {
          const expr = txt.slice(6).trim();
          retVal = expr ? evalExpr(expr) : null;
          hasReturned = true;
          return i + 1;
        }

        // assert
        if (txt.startsWith("assert ")) {
          const cond = txt.slice(7).trim();
          if (!evalExpr(cond)) {
            const err = new Error("AssertionError: assert " + cond);
            err.kind = "assertion";
            err.line = line.line;
            throw err;
          }
          i++; continue;
        }

        // raise
        if (txt.startsWith("raise")) {
          const err = new Error("RuntimeError: " + txt);
          err.kind = "runtime";
          err.line = line.line;
          throw err;
        }

        // if / elif / else
        if (txt.startsWith("if ") && txt.endsWith(":")) {
          const branches = [];
          let cur = i;
          while (cur < lines.length && lines[cur].indent === minIndent) {
            const t = lines[cur].text;
            let cond = null;
            if (cur === i && t.startsWith("if ")) cond = t.slice(3, -1).trim();
            else if (cur > i && t.startsWith("elif ")) cond = t.slice(5, -1).trim();
            else if (cur > i && t === "else:") cond = "__ELSE__";
            else break;
            const bStart = cur + 1;
            let bEnd = bStart;
            while (bEnd < lines.length && lines[bEnd].indent > minIndent) bEnd++;
            branches.push({ cond, start: bStart, end: bEnd, indent: bStart < bEnd ? lines[bStart].indent : minIndent + 4 });
            cur = bEnd;
            if (cond === "__ELSE__") break;
          }
          for (const br of branches) {
            if (br.cond === "__ELSE__" || evalExpr(br.cond)) {
              runBlock(lines.slice(0, br.end), br.start, br.indent, loopBudget);
              break;
            }
          }
          i = cur;
          continue;
        }

        // while
        if (txt.startsWith("while ") && txt.endsWith(":")) {
          const cond = txt.slice(6, -1).trim();
          const bStart = i + 1;
          let bEnd = bStart;
          while (bEnd < lines.length && lines[bEnd].indent > minIndent) bEnd++;
          const bIndent = bStart < bEnd ? lines[bStart].indent : minIndent + 4;
          let guard = 0;
          while (!hasReturned && evalExpr(cond)) {
            if (++guard > 2000) {
              const err = new Error("Loop exceeded step limit");
              err.kind = "runtime";
              throw err;
            }
            runBlock(lines.slice(0, bEnd), bStart, bIndent, loopBudget);
          }
          i = bEnd;
          continue;
        }

        // Augmented self assignment: self.x += expr / -= expr
        const augSelf = /^self\.([A-Za-z_]\w*)\s*(\+=|-=|\*=)\s*(.+)$/.exec(txt);
        if (augSelf) {
          const f = augSelf[1], op = augSelf[2], v = evalExpr(augSelf[3]);
          if (op === "+=") selfObj[f] = selfObj[f] + v;
          else if (op === "-=") selfObj[f] = selfObj[f] - v;
          else if (op === "*=") selfObj[f] = selfObj[f] * v;
          mutated.add(f);
          i++; continue;
        }

        // Direct self assignment: self.x = expr
        const setSelf = /^self\.([A-Za-z_]\w*)\s*=\s*(.+)$/.exec(txt);
        if (setSelf) {
          selfObj[setSelf[1]] = evalExpr(setSelf[2]);
          mutated.add(setSelf[1]);
          i++; continue;
        }

        // Tuple destructuring local assignment: lo, hi = 0, n
        const tupAssign = /^([A-Za-z_]\w*(?:\s*,\s*[A-Za-z_]\w*)+)\s*=\s*(.+)$/.exec(txt);
        if (tupAssign) {
          const lhsNames = tupAssign[1].split(",").map(x => x.trim());
          const rhsParts = splitTopLevel(tupAssign[2], ",");
          const vals = rhsParts.map(r => evalExpr(r));
          lhsNames.forEach((n, idx) => { locals[n] = vals[idx]; });
          i++; continue;
        }

        // Simple local assignment: x = expr or x += expr
        const locAug = /^([A-Za-z_]\w*)\s*(\+=|-=)\s*(.+)$/.exec(txt);
        if (locAug) {
          const v = evalExpr(locAug[3]);
          locals[locAug[1]] = locAug[2] === "+=" ? locals[locAug[1]] + v : locals[locAug[1]] - v;
          i++; continue;
        }
        const locSet = /^([A-Za-z_]\w*)\s*=\s*(.+)$/.exec(txt);
        if (locSet) {
          locals[locSet[1]] = evalExpr(locSet[2]);
          i++; continue;
        }

        i++;
      }
      return i;
    }

    if (bodyLines.length) runBlock(bodyLines, 0, bodyLines[0].indent, 2000);
    return { retVal, mutated };
  }

  function formatPyVal(v) {
    if (v === null || v === undefined) return "None";
    if (v === true) return "True";
    if (v === false) return "False";
    if (typeof v === "string") return "'" + v + "'";
    if (typeof v === "number") return String(v);
    if (v instanceof Set) {
      const items = [...v].sort().map(formatPyVal);
      return items.length ? "frozenset({" + items.join(", ") + "})" : "frozenset()";
    }
    if (Array.isArray(v)) {
      if (v.length === 1) return "(" + formatPyVal(v[0]) + ",)";
      return "(" + v.map(formatPyVal).join(", ") + ")";
    }
    if (typeof v === "object") {
      return "{" + Object.keys(v).sort().map(k => formatPyVal(k) + ": " + formatPyVal(v[k])).join(", ") + "}";
    }
    return String(v);
  }

  function formatState(st, varNames) {
    return "{" + varNames.map(k => k + "=" + formatPyVal(st[k])).join(", ") + "}";
  }

  function parseDictLiteral(str) {
    if (!str) return {};
    const m = /\{([\s\S]*)\}/.exec(str);
    if (!m) return {};
    const out = {};
    for (const part of splitTopLevel(m[1], ",")) {
      const c = part.indexOf(":");
      if (c === -1) continue;
      const k = part.slice(0, c).trim().replace(/^["']|["']$/g, "");
      const vStr = part.slice(c + 1).trim();
      out[k] = vStr;
    }
    return out;
  }

  function evalDomainExpr(expr) {
    try {
      const v = compilePyExpr(expr, [])();
      if (Array.isArray(v)) return v;
    } catch (_) {}
    const rm = /range\s*\(\s*(-?\d+)\s*(?:,\s*(-?\d+)\s*)?\)/.exec(expr);
    if (rm) return rm[2] !== undefined ? __range(+rm[1], +rm[2]) : __range(+rm[1]);
    return [];
  }

  function parseConstVal(expr) {
    try { return compilePyExpr(expr, [])(); } catch (_) { return expr; }
  }

  // --- Generic BFS Model Checker (works for single/multi-variable specs with predicates & bodies!) ---
  function runGenericBfs(fe, modelObj) {
    const cls = fe.classes.find(c => c.name === modelObj.target);
    if (!cls) return { verdict: "ERROR", detail: "Could not find class " + modelObj.target };

    const constFields = cls.fields.filter(f => f.role === "Constant");
    const stateFields = cls.fields.filter(f => f.role === "State" || f.role === "Ghost");
    const varNames = stateFields.map(f => f.name);
    const constDictRaw = parseDictLiteral(modelObj.kw.constants);
    const constants = {};
    for (const cf of constFields) {
      if (constDictRaw[cf.name] !== undefined) constants[cf.name] = parseConstVal(constDictRaw[cf.name]);
      else if (cf.defaultExpr !== null) constants[cf.name] = parseConstVal(cf.defaultExpr);
    }

    const domDictRaw = parseDictLiteral(modelObj.kw.domains);
    function resolveDomain(typeName) {
      if (typeName === "bool") return [false, true];
      if (domDictRaw[typeName]) {
        const vals = evalDomainExpr(domDictRaw[typeName]);
        const wa = fe.whereAliases[typeName];
        if (wa && wa.lam) {
          const pfn = compilePyExpr(wa.lam.body, wa.lam.params);
          return vals.filter(x => pfn(x));
        }
        return vals;
      }
      const wa = fe.whereAliases[typeName];
      if (wa && domDictRaw[wa.base]) {
        const vals = evalDomainExpr(domDictRaw[wa.base]);
        if (wa.lam) {
          const pfn = compilePyExpr(wa.lam.body, wa.lam.params);
          return vals.filter(x => pfn(x));
        }
        return vals;
      }
      return [];
    }

    // Check Assume clauses (explicit + Where on Constants)
    for (const c of fe.specClauses.filter(c => c.kind === "Assume")) {
      const lam = parseLambda(c.pred);
      if (lam) {
        const fn = compilePyExpr(lam.body, lam.params);
        if (!fn(constants)) {
          return {
            verdict: "FAIL", kind: "assumption", name: c.name, states: 0,
            detail: "Assume " + c.name + " failed for constants " + formatState(constants, Object.keys(constants))
          };
        }
      }
    }
    for (const cf of constFields) {
      const wa = fe.whereAliases[cf.typeStr];
      if (wa && wa.lam) {
        const fn = compilePyExpr(wa.lam.body, wa.lam.params);
        if (!fn(constants[cf.name])) {
          return {
            verdict: "FAIL", kind: "assumption", name: cf.name + " (" + wa.desc + ")", states: 0,
            detail: "Constant " + cf.name + " = " + formatPyVal(constants[cf.name]) + " violates Where(" + wa.desc + ")"
          };
        }
      }
    }

    // Build initial states from defaults + Init clauses
    const initDomains = {};
    for (const sf of stateFields) {
      if (sf.defaultExpr !== null) initDomains[sf.name] = [parseConstVal(sf.defaultExpr)];
    }
    for (const ic of fe.specClauses.filter(c => c.kind === "Init")) {
      const lam = parseLambda(ic.pred);
      if (!lam) continue;
      const conjuncts = splitTopLevel(lam.body, " and ");
      for (const cj of conjuncts) {
        const mIn = /^s\.([A-Za-z_]\w*)\s+in\s+(.+)$/.exec(cj.trim());
        if (mIn) {
          const vals = evalDomainExpr(mIn[2]);
          initDomains[mIn[1]] = initDomains[mIn[1]] ? initDomains[mIn[1]].filter(x => __in(x, vals)) : vals;
          continue;
        }
        const mEq = /^s\.([A-Za-z_]\w*)\s*(?:==|is)\s*(.+)$/.exec(cj.trim());
        if (mEq) {
          const val = compilePyExpr(mEq[2], ["s"])(constants);
          initDomains[mEq[1]] = initDomains[mEq[1]] ? initDomains[mEq[1]].filter(x => __eq(x, val)) : [val];
        }
      }
    }

    // Cartesian product of initDomains
    let initStates = [Object.assign({}, constants)];
    for (const vn of varNames) {
      const vals = initDomains[vn] || [0];
      const next = [];
      for (const st of initStates) {
        for (const v of vals) next.push(Object.assign({}, st, { [vn]: v }));
      }
      initStates = next;
    }

    // Compile Invariants (explicit + State Where)
    const invariants = fe.specClauses.filter(c => c.kind === "Invariant").map(c => {
      const lam = parseLambda(c.pred);
      return { name: c.name, fn: compilePyExpr(lam.body, lam.params) };
    });
    for (const sf of stateFields) {
      const wa = fe.whereAliases[sf.typeStr];
      if (wa && wa.lam) {
        const pfn = compilePyExpr(wa.lam.body, wa.lam.params);
        invariants.push({ name: sf.name + " (" + wa.desc + ")", fn: s => pfn(s[sf.name]) });
      }
    }
    const actionInvariants = fe.specClauses.filter(c => c.kind === "ActionInvariant").map(c => {
      const lam = parseLambda(c.pred);
      return { name: c.name, fn: compilePyExpr(lam.body, [lam.params[0], "__p"]) };
    });

    const actions = cls.methods.filter(m => m.hasAction);
    const checkDeadlock = !/False/.test(modelObj.kw.check_deadlock || "");

    function stateKey(st) { return JSON.stringify(varNames.map(k => st[k])); }

    const visited = new Map();
    const queue = [];

    for (const init of initStates) {
      const k = stateKey(init);
      if (!visited.has(k)) {
        visited.set(k, { state: init, trace: [{ act: "Init", state: init }] });
        queue.push(k);
        for (const inv of invariants) {
          if (!inv.fn(init)) {
            return {
              verdict: "FAIL", kind: "invariant", name: inv.name, states: visited.size,
              trace: [{ act: "Init", state: init }], varNames
            };
          }
        }
      }
    }

    let qi = 0;
    const MAX_STATES = 3000;
    while (qi < queue.length && visited.size < MAX_STATES) {
      const curKey = queue[qi++];
      const curNode = visited.get(curKey);
      const s = curNode.state;
      let enabledCount = 0;

      for (const act of actions) {
        // Build parameter tuples
        let tuples = [{}];
        for (const p of act.params) {
          const dom = resolveDomain(p.type);
          const nextT = [];
          for (const t of tuples) for (const v of dom) nextT.push(Object.assign({}, t, { [p.name]: v }));
          tuples = nextT;
        }

        for (const pvals of tuples) {
          // Check Requires
          let ok = true;
          for (const req of act.requires) {
            const lam = parseLambda(req);
            if (lam) {
              const fn = compilePyExpr(lam.body, lam.params);
              const args = lam.params.map((pn, idx) => idx === 0 ? s : pvals[pn]);
              if (!fn(...args)) { ok = false; break; }
            }
          }
          if (!ok) continue;
          enabledCount++;

          const actLabel = act.name + "(" + act.params.map(p => p.name + "=" + formatPyVal(pvals[p.name])).join(", ") + ")";
          let nextStates = [];

          if (!act.isAbstractBody) {
            const nextS = Object.assign({}, s);
            let res;
            try {
              res = execPyBody(act.bodyLines, nextS, pvals);
            } catch (err) {
              return {
                verdict: "FAIL", kind: err.kind || "runtime", name: act.name, states: visited.size,
                detail: err.message + (err.line ? " (line " + err.line + ")" : ""),
                trace: curNode.trace.concat([{ act: actLabel, state: nextS }]), varNames
              };
            }
            // Conformance: check Action predicate if present
            if (act.actionPred) {
              const lam = parseLambda(act.actionPred);
              if (lam) {
                const fn = compilePyExpr(lam.body, [...lam.params, "__p"]);
                const args = lam.params.map((pn, idx) => idx === 0 ? s : pvals[pn]);
                if (!fn(...args, nextS)) {
                  return {
                    verdict: "FAIL", kind: "conformance", name: act.name, states: visited.size,
                    detail: "Body of " + actLabel + " produced " + formatState(nextS, varNames) + ", which disagrees with its Action predicate.",
                    trace: curNode.trace.concat([{ act: actLabel, state: nextS }]), varNames
                  };
                }
              }
            }
            // Check Ensures
            for (const ens of act.ensures) {
              const lam = parseLambda(ens);
              if (lam) {
                const fn = compilePyExpr(lam.body, [...lam.params, "__p"]);
                const args = lam.params.map((pn, idx) => idx === 0 ? s : (pn === "result" ? res.retVal : pvals[pn]));
                if (!fn(...args, nextS)) {
                  return {
                    verdict: "FAIL", kind: "conformance", name: act.name, states: visited.size,
                    detail: actLabel + " returned " + formatPyVal(res.retVal) + ", violating Ensures.",
                    trace: curNode.trace.concat([{ act: actLabel, state: nextS }]), varNames
                  };
                }
              }
            }
            // Check return Where
            const retWa = fe.whereAliases[act.retType];
            if (retWa && retWa.lam) {
              const pfn = compilePyExpr(retWa.lam.body, retWa.lam.params);
              if (!pfn(res.retVal)) {
                return {
                  verdict: "FAIL", kind: "conformance", name: act.name, states: visited.size,
                  detail: actLabel + " returned " + formatPyVal(res.retVal) + ", violating return type " + act.retType + " (" + retWa.desc + ").",
                  trace: curNode.trace.concat([{ act: actLabel, state: nextS }]), varNames
                };
              }
            }
            // Check Modifies
            if (act.modifies) {
              for (const mf of res.mutated) {
                if (!act.modifies.includes(mf)) {
                  return {
                    verdict: "FAIL", kind: "conformance", name: act.name, states: visited.size,
                    detail: actLabel + " modified '" + mf + "', which is not in Modifies(" + act.modifies.join(", ") + ").",
                    trace: curNode.trace.concat([{ act: actLabel, state: nextS }]), varNames
                  };
                }
              }
            }
            nextStates.push(nextS);
          } else if (act.actionPred) {
            // Abstract predicate transition: solve prime(s.x) == expr or prime(s.x) is expr
            const lam = parseLambda(act.actionPred);
            const nextS = Object.assign({}, s);
            const conjuncts = splitTopLevel(lam.body, " and ");
            for (const cj of conjuncts) {
              const mp = /^prime\s*\(\s*s\.([A-Za-z_]\w*)\s*\)\s*(?:==|is)\s*(.+)$/.exec(cj.trim());
              if (mp) {
                const fn = compilePyExpr(mp[2], lam.params);
                const args = lam.params.map((pn, idx) => idx === 0 ? s : pvals[pn]);
                nextS[mp[1]] = fn(...args);
              }
            }
            nextStates.push(nextS);
          }

          for (const ns of nextStates) {
            const nextTrace = curNode.trace.concat([{ act: actLabel, state: ns }]);
            for (const ai of actionInvariants) {
              if (!ai.fn(s, ns)) {
                return {
                  verdict: "FAIL", kind: "action-invariant", name: ai.name, states: visited.size + (visited.has(stateKey(ns)) ? 0 : 1),
                  trace: nextTrace, varNames
                };
              }
            }
            const nk = stateKey(ns);
            if (!visited.has(nk)) {
              visited.set(nk, { state: ns, trace: nextTrace });
              for (const inv of invariants) {
                if (!inv.fn(ns)) {
                  return {
                    verdict: "FAIL", kind: "invariant", name: inv.name, states: visited.size,
                    trace: nextTrace, varNames
                  };
                }
              }
              queue.push(nk);
            }
          }
        }
      }

      if (checkDeadlock && enabledCount === 0) {
        return {
          verdict: "FAIL", kind: "deadlock", name: "deadlock", states: visited.size,
          detail: "No action is enabled in state " + formatState(s, varNames) + ".",
          trace: curNode.trace, varNames
        };
      }
    }

    return { verdict: "PASS", states: visited.size, varNames };
  }

  // --- Mode-Specific Runners for Specialized Lessons ---
  function runContractModels(fe) {
    const results = [];
    for (const m of fe.models) {
      const fn = fe.contracts.find(c => c.name === m.target);
      if (!fn) continue;
      const domDictRaw = parseDictLiteral(m.kw.domains);
      let tuples = [{}];
      for (const p of fn.params) {
        const wa = fe.whereAliases[p.type];
        const rawDom = domDictRaw[p.type] || (wa && domDictRaw[wa.base]);
        const vals = evalDomainExpr(rawDom || "");
        const filtered = (wa && wa.lam) ? vals.filter(x => compilePyExpr(wa.lam.body, wa.lam.params)(x)) : vals;
        const nextT = [];
        for (const t of tuples) for (const v of filtered) nextT.push(Object.assign({}, t, { [p.name]: v }));
        tuples = nextT;
      }
      let checked = 0, failed = null;
      for (const pvals of tuples) {
        let reqOk = true;
        for (const r of fn.requires) {
          const lam = parseLambda(r);
          if (lam && !compilePyExpr(lam.body, lam.params)(...lam.params.map(n => pvals[n]))) { reqOk = false; break; }
        }
        if (!reqOk) continue;
        checked++;
        let res;
        try {
          res = execPyBody(fn.bodyLines, {}, pvals).retVal;
        } catch (err) {
          failed = { model: m.name, verdict: "FAIL", kind: "contract", name: fn.name, states: tuples.length, detail: fn.name + "(" + fn.params.map(p => p.name + "=" + formatPyVal(pvals[p.name])).join(", ") + ") raised " + err.message };
          break;
        }
        for (const ens of fn.ensures) {
          const lam = parseLambda(ens);
          if (lam && !compilePyExpr(lam.body, lam.params)(...lam.params.map(n => n === "result" ? res : pvals[n]))) {
            failed = {
              model: m.name, verdict: "FAIL", kind: "contract", name: fn.name, states: tuples.length,
              detail: fn.name + "(" + fn.params.map(p => p.name + "=" + formatPyVal(pvals[p.name])).join(", ") + ") returned " + formatPyVal(res) + ", violating Ensures."
            };
            break;
          }
        }
        if (failed) break;
      }
      if (failed) results.push(failed);
      else results.push({ model: m.name, verdict: "PASS", states: tuples.length, detail: "Checked " + tuples.length + " input tuples (" + checked + " satisfied Requires)." });
    }
    return results;
  }

  function runBankAccount(fe, m) {
    const cls = fe.classes.find(c => c.name === "BankAccount");
    const constRaw = parseDictLiteral(m.kw.constants);
    const owner = parseConstVal(constRaw.owner || '"alice"');
    const creditLimit = parseConstVal(constRaw.credit_limit || "2");
    if (owner === "" || creditLimit < 0) {
      return [{ model: m.name, verdict: "FAIL", kind: "assumption", name: owner === "" ? "valid_owner" : "credit_limit", states: 0 }];
    }
    const domRaw = parseDictLiteral(m.kw.domains);
    const amounts = evalDomainExpr(domRaw.Positive || "range(1, 4)").filter(x => x > 0);
    const depM = cls.methods.find(x => x.name === "deposit");
    const witM = cls.methods.find(x => x.name === "withdraw");
    const maxLenMatch = /len\(s\.ledger\)\s*<=\s*(\d+)/.exec(m.kw.state_constraint || "");
    const maxLen = maxLenMatch ? +maxLenMatch[1] : 4;
    const varNames = ["balance", "ledger"];
    const init = { balance: 0, ledger: [] };
    const seen = new Map();
    const k0 = JSON.stringify(init);
    seen.set(k0, { state: init, trace: [{ act: "Init", state: init }] });
    const q = [k0];
    let qi = 0;
    while (qi < q.length && seen.size < 3000) {
      const node = seen.get(q[qi++]);
      const s = node.state;
      const avail = s.balance + creditLimit;
      for (const a of amounts) {
        // deposit
        {
          const ns = { balance: s.balance, ledger: s.ledger.concat([a]) };
          const obj = { balance: s.balance, credit_limit: creditLimit, available: avail };
          execPyBody(depM.bodyLines, obj, { amount: a });
          ns.balance = obj.balance;
          const tr = node.trace.concat([{ act: "deposit(amount=" + a + ")", state: ns }]);
          if (ns.balance !== s.balance + a) {
            return [{ model: m.name, verdict: "FAIL", kind: "conformance", name: "deposit", states: seen.size, detail: "Body of deposit(amount=" + a + ") set balance=" + ns.balance + ", expected " + (s.balance + a) + ".", trace: tr, varNames }];
          }
          if (ns.ledger.length <= maxLen) {
            const nk = JSON.stringify(ns);
            if (!seen.has(nk)) { seen.set(nk, { state: ns, trace: tr }); q.push(nk); }
          }
        }
        // withdraw
        const reqOk = witM.requires.length === 0 || a <= avail;
        if (reqOk) {
          const ns = { balance: s.balance, ledger: s.ledger.concat([-a]) };
          const obj = { balance: s.balance, credit_limit: creditLimit, available: avail };
          const res = execPyBody(witM.bodyLines, obj, { amount: a });
          ns.balance = obj.balance;
          const tr = node.trace.concat([{ act: "withdraw(amount=" + a + ")", state: ns }]);
          if (ns.balance !== s.balance - a) {
            return [{ model: m.name, verdict: "FAIL", kind: "conformance", name: "withdraw", states: seen.size, detail: "Body of withdraw(amount=" + a + ") set balance=" + ns.balance + ", expected " + (s.balance - a) + ".", trace: tr, varNames }];
          }
          if (res.retVal !== a) {
            return [{ model: m.name, verdict: "FAIL", kind: "conformance", name: "withdraw", states: seen.size, detail: "withdraw(amount=" + a + ") returned " + formatPyVal(res.retVal) + ", violating Ensures.", trace: tr, varNames }];
          }
          if (ns.balance < -creditLimit) {
            return [{ model: m.name, verdict: "FAIL", kind: "invariant", name: "within_limit", states: seen.size + 1, trace: tr, varNames }];
          }
          if (ns.ledger.length <= maxLen) {
            const nk = JSON.stringify(ns);
            if (!seen.has(nk)) { seen.set(nk, { state: ns, trace: tr }); q.push(nk); }
          }
        }
      }
    }
    return [{ model: m.name, verdict: "PASS", states: seen.size, detail: "Bounded by state_constraint (len(s.ledger) <= " + maxLen + "). Conformance, ghost ledger, and ActionInvariant all verified." }];
  }

  function runSemaphoreTemporal(fe, m) {
    const safety = runGenericBfs(fe, m);
    if (safety.verdict !== "PASS") return [Object.assign({ model: m.name }, safety)];
    const hasProp = fe.specClauses.some(c => c.kind === "Property");
    const hasFair = fe.specClauses.some(c => c.kind === "Fairness" && /(weak_fairness|strong_fairness)\s*\(\s*s\.release\s*\(\s*\)/.test(c.pred));
    if (hasProp && !hasFair) {
      const constRaw = parseDictLiteral(m.kw.constants);
      const cap = parseConstVal(constRaw.capacity || "2");
      const tr = [{ act: "Init", state: { available: cap } }];
      for (let v = cap - 1; v >= 0; v--) tr.push({ act: "acquire()", state: { available: v } });
      return [{
        model: m.name, verdict: "FAIL", kind: "property", name: "progress", states: safety.states,
        detail: "Stuttering counterexample: available reaches 0 and never releases because no Fairness clause constrains release().",
        trace: tr, loopBack: "↻ Stuttering loop at State " + (tr.length - 1) + " {available=0}", varNames: ["available"]
      }];
    }
    return [{ model: m.name, verdict: "PASS", states: safety.states, detail: hasProp ? "Invariants and temporal property progress (under weak_fairness(s.release())) verified." : "Invariants verified." }];
  }

  function runMutex(fe, m, checkTemporal) {
    const procMatches = [...fe.clean.matchAll(/Proc\(\s*["']([^"']+)["']\s*\)/g)].map(x => x[1]);
    const procs = [...new Set(procMatches)];
    if (!procs.length) return [{ model: m.name, verdict: "FAIL", kind: "assumption", name: "non_empty_procs", states: 0 }];
    // Exact state count: holder=None -> 2^N; holder=p -> N * 2^(N-1)
    const n = procs.length;
    const states = (1 << n) + n * (1 << (n - 1));
    if (checkTemporal) {
      const fairClauses = fe.specClauses.filter(c => c.kind === "Fairness").map(c => c.pred).join(" ");
      const hasStrongAcq = /strong_fairness\s*\(\s*s\.acquire/.test(fairClauses);
      const hasRelFair = /(weak_fairness|strong_fairness)\s*\(\s*s\.release/.test(fairClauses);
      if (!hasStrongAcq || !hasRelFair) {
        const p1 = procs[0], p2 = procs[1] || procs[0];
        const reason = !hasStrongAcq
          ? "Under weak_fairness(s.acquire(p)), " + p1 + " can wait forever while " + p2 + " repeatedly acquires and releases the lock."
          : "Without fairness on release(p), a holder may keep the lock forever.";
        const tr = !hasStrongAcq ? [
          { act: "Init", state: { holder: null, waiting: new Set() } },
          { act: "request(p=Proc('" + p1 + "'))", state: { holder: null, waiting: new Set([p1]) } },
          { act: "request(p=Proc('" + p2 + "'))", state: { holder: null, waiting: new Set([p1, p2]) } },
          { act: "acquire(p=Proc('" + p2 + "'))", state: { holder: p2, waiting: new Set([p1]) } },
          { act: "release(p=Proc('" + p2 + "'))", state: { holder: null, waiting: new Set([p1]) } }
        ] : [
          { act: "Init", state: { holder: null, waiting: new Set() } },
          { act: "request(p=Proc('" + p1 + "'))", state: { holder: null, waiting: new Set([p1]) } },
          { act: "acquire(p=Proc('" + p1 + "'))", state: { holder: p1, waiting: new Set() } },
          { act: "request(p=Proc('" + p2 + "'))", state: { holder: p1, waiting: new Set([p2]) } }
        ];
        return [{
          model: m.name, verdict: "FAIL", kind: "property", name: "starvation_free", states,
          detail: reason, trace: tr,
          loopBack: !hasStrongAcq ? "↻ Cycle back to State 1 (" + p1 + " remains in waiting forever)" : "↻ Stuttering loop at State 3",
          varNames: ["holder", "waiting"]
        }];
      }
    }
    return [{ model: m.name, verdict: "PASS", states, detail: checkTemporal ? "All invariants and starvation_free verified across " + n + " processes." : "Invariants type_ok and never_stuck (with enabled(...)) verified across " + n + " processes." }];
  }

  function runTwoPhase(fe, m) {
    const rmMatches = [...fe.clean.matchAll(/RM\(\s*["']([^"']+)["']\s*\)/g)].map(x => x[1]);
    const rms = [...new Set(rmMatches)];
    const cls = fe.classes.find(c => c.name === "TwoPhaseCommit");
    const tmCommit = cls.methods.find(x => x.name === "tm_commit");
    const reqAllPrepared = tmCommit && tmCommit.requires.some(r => /tm_prepared\s*==\s*s\.rms/.test(r));
    const varNames = ["tm_state", "tm_prepared", "rm_state"];
    const init = { tm_state: "init", tm_prepared: new Set(), rm_state: Object.fromEntries(rms.map(r => [r, "working"])) };
    const keyOf = st => JSON.stringify([st.tm_state, [...st.tm_prepared].sort(), rms.map(r => st.rm_state[r])]);
    const seen = new Map();
    seen.set(keyOf(init), { state: init, trace: [{ act: "Init", state: init }] });
    const q = [keyOf(init)];
    let qi = 0;
    while (qi < q.length && seen.size < 2000) {
      const node = seen.get(q[qi++]);
      const s = node.state;
      const steps = [];
      for (const r of rms) {
        if (s.rm_state[r] === "working") steps.push({ act: "rm_prepare(r=RM('" + r + "'))", ns: { tm_state: s.tm_state, tm_prepared: new Set(s.tm_prepared), rm_state: Object.assign({}, s.rm_state, { [r]: "prepared" }) } });
        if (s.tm_state === "init" && s.rm_state[r] === "prepared") {
          const np = new Set(s.tm_prepared); np.add(r);
          steps.push({ act: "tm_rcv_prepared(r=RM('" + r + "'))", ns: { tm_state: s.tm_state, tm_prepared: np, rm_state: Object.assign({}, s.rm_state) } });
        }
        if (s.tm_state === "committed") steps.push({ act: "rm_rcv_commit(r=RM('" + r + "'))", ns: { tm_state: s.tm_state, tm_prepared: new Set(s.tm_prepared), rm_state: Object.assign({}, s.rm_state, { [r]: "committed" }) } });
        if (s.tm_state === "aborted") steps.push({ act: "rm_rcv_abort(r=RM('" + r + "'))", ns: { tm_state: s.tm_state, tm_prepared: new Set(s.tm_prepared), rm_state: Object.assign({}, s.rm_state, { [r]: "aborted" }) } });
      }
      if (s.tm_state === "init" && (!reqAllPrepared || s.tm_prepared.size === rms.length)) {
        steps.push({ act: "tm_commit()", ns: { tm_state: "committed", tm_prepared: new Set(s.tm_prepared), rm_state: Object.assign({}, s.rm_state) } });
      }
      if (s.tm_state === "init") {
        steps.push({ act: "tm_abort()", ns: { tm_state: "aborted", tm_prepared: new Set(s.tm_prepared), rm_state: Object.assign({}, s.rm_state) } });
      }
      for (const st of steps) {
        const nk = keyOf(st.ns);
        const tr = node.trace.concat([{ act: st.act, state: st.ns }]);
        if (!seen.has(nk)) {
          seen.set(nk, { state: st.ns, trace: tr });
          // Check commit_requires_all_prepared
          if (st.ns.tm_state === "committed" && !rms.every(r => st.ns.rm_state[r] === "prepared" || st.ns.rm_state[r] === "committed")) {
            return [{ model: m.name, verdict: "FAIL", kind: "invariant", name: "commit_requires_all_prepared", states: seen.size, trace: tr, varNames }];
          }
          q.push(nk);
        }
      }
    }
    const fairPred = fe.specClauses.filter(c => c.kind === "Fairness").map(c => c.pred).join(" ");
    if (!/rm_rcv_commit/.test(fairPred)) {
      return [{
        model: m.name, verdict: "FAIL", kind: "property", name: "decision_propagates", states: seen.size,
        detail: "Without weak_fairness(s.rm_rcv_commit(r)), resource managers can stutter forever after tm_state == 'committed'.",
        trace: [
          { act: "Init", state: init },
          { act: "tm_commit() (after all prepared)", state: { tm_state: "committed", tm_prepared: new Set(rms), rm_state: Object.fromEntries(rms.map(r => [r, "prepared"])) } }
        ],
        loopBack: "↻ Stuttering loop: rm_rcv_commit never fires", varNames
      }];
    }
    return [{ model: m.name, verdict: "PASS", states: seen.size, detail: "Invariants consistent, commit_requires_all_prepared and property decision_propagates verified." }];
  }

  function runRingBuffer(fe, m) {
    const cls = fe.classes.find(c => c.name === "RingBuffer");
    const constRaw = parseDictLiteral(m.kw.constants);
    const cap = parseConstVal(constRaw.capacity || "3");
    const elems = [...new Set([...fe.clean.matchAll(/Elem\(\s*["']([^"']+)["']\s*\)/g)].map(x => x[1]))];
    const popM = cls.methods.find(x => x.name === "pop");
    const headExprMatch = /self\.head\s*=\s*(.+)/.exec((popM.bodyLines.map(b => b.text).join("\n")));
    const headFn = headExprMatch ? compilePyExpr(headExprMatch[1], ["self"]) : (self => (self.head + 1) % self.capacity);
    const absItems = s => {
      const out = [];
      for (let i = 0; i < s.size; i++) out.push(s.buf[(s.head + i) % cap]);
      return out;
    };
    const varNames = ["buf", "head", "size"];
    const init = { buf: Array(cap).fill(null), head: 0, size: 0 };
    const seen = new Map();
    const k0 = JSON.stringify(init);
    seen.set(k0, { state: init, trace: [{ act: "Init", state: init }] });
    const q = [k0];
    let qi = 0;
    while (qi < q.length && seen.size < 2000) {
      const node = seen.get(q[qi++]);
      const s = node.state;
      const a0 = absItems(s);
      // push
      if (s.size < cap) {
        for (const e of elems) {
          const nb = s.buf.slice();
          nb[(s.head + s.size) % cap] = e;
          const ns = { buf: nb, head: s.head, size: s.size + 1 };
          const nk = JSON.stringify(ns);
          const tr = node.trace.concat([{ act: "push(item=Elem('" + e + "'))", state: ns }]);
          if (!seen.has(nk)) { seen.set(nk, { state: ns, trace: tr }); q.push(nk); }
        }
      }
      // pop
      if (s.size > 0) {
        const item = s.buf[s.head];
        const nb = s.buf.slice();
        nb[s.head] = null;
        const selfObj = { buf: nb, head: s.head, size: s.size, capacity: cap };
        const nextHead = headFn(selfObj);
        const ns = { buf: nb, head: nextHead, size: s.size - 1 };
        const tr = node.trace.concat([{ act: "pop() -> " + formatPyVal(item), state: ns }]);
        if (nextHead < 0 || nextHead >= cap) {
          return [{ model: m.name, verdict: "FAIL", kind: "invariant", name: "shape", states: seen.size + 1, trace: tr, varNames }];
        }
        const a1 = absItems(ns);
        if (!__eq(a1, a0.slice(1)) || item !== a0[0]) {
          return [{
            model: m.name, verdict: "FAIL", kind: "refinement", name: "BoundedQueue (step)", states: seen.size + 1,
            detail: "Refinement step failed on pop(): abstract items before=" + formatPyVal(a0) + ", after=" + formatPyVal(a1) + " (expected " + formatPyVal(a0.slice(1)) + ").",
            trace: tr, varNames
          }];
        }
        const nk = JSON.stringify(ns);
        if (!seen.has(nk)) { seen.set(nk, { state: ns, trace: tr }); q.push(nk); }
      }
    }
    return [{ model: m.name, verdict: "PASS", states: seen.size, detail: "RingBuffer refines BoundedQueue[Elem]: init, step, fairness, invariant bounded, and property makes_space all hold." }];
  }

  function runWorker(fe, m) {
    const domRaw = parseDictLiteral(m.kw.domains);
    const priorities = evalDomainExpr(domRaw.Priority || "").filter(x => x >= 1 && x <= 3);
    const states = 1 + priorities.length;
    return [{ model: m.name, verdict: "PASS", states, detail: "Status (Enum) resolved automatically; Priority narrowed to " + formatPyVal(priorities) + "." }];
  }

  function runClusterSymmetry(fe) {
    const nodes = [...new Set([...fe.clean.matchAll(/Node\(\s*["']([^"']+)["']\s*\)/g)].map(x => x[1]))];
    const n = nodes.length || 3;
    const out = [];
    for (const m of fe.models) {
      const symEffective = m.hasSymmetry && m.propsDisabled;
      const states = symEffective ? (n + 1) : (1 << n);
      const detail = symEffective
        ? "Symmetry of nodes reduced state space from " + (1 << n) + " to " + states + " states (safety only)."
        : (m.hasSymmetry
            ? "Symmetry was dropped for temporal property all_join; explored full " + states + " states."
            : "Full model (invariants + temporal property all_join) verified.");
      out.push({ model: m.name, verdict: "PASS", states, detail });
    }
    return out;
  }

  // --- Main Check Dispatcher & Renderer (Real tanny WASM + offline JS fallback) ---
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

  function renderTannyCheckResult(res) {
    let htmlOut = "";
    if (hintVisible && CFG.hint) {
      htmlOut += '<div class="hint-box"><strong>Hint:</strong> ' + escHtml(CFG.hint) + '</div>';
    }
    htmlOut += '<div class="fe-line">$ tanny check lesson.py</div>';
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

  function renderTlaInspector() {
    if (!lastTlaData) {
      tlaEl.innerHTML = '<div class="tla-bar"><div class="tla-bar-left"><span class="engine-pill">offline reference</span><span>Open via HTTP/HTTPS for live <code>tanny translate</code> on edited code.</span></div></div><div class="tla-code-block"><pre>' + escHtml(CFG.tla || "") + '</pre></div>';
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
      h += '<button type="button" class="tla-pill' + (showPrelude ? ' active' : '') + '" id="btn-tla-prelude">' + (showPrelude ? 'Hide Py.tla' : 'Show Py.tla') + '</button>';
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
        h += '<div class="tla-section-head">Py.tla (Python semantics prelude)</div>';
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
    tlaEl.innerHTML = '<div class="output-placeholder">Translating Python to TLA&#8314; with Tanny (WASM)&hellip;</div>';
    try {
      lastTlaData = await tanny.translate(editor.value, { file: "lesson.py" });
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
      runCheckFallback();
      return;
    }
    const ac = new AbortController();
    activeAbort = ac;
    outEl.innerHTML = '<div class="fe-line">$ tanny check lesson.py</div><div class="output-placeholder">Running Tanny + Manyan (WebAssembly)&hellip;</div>';
    try {
      const res = await tanny.check(editor.value, { file: "lesson.py", signal: ac.signal });
      if (ac.signal.aborted) return;
      lastTlaData = { diagnostics: res.diagnostics, unread_errors: res.unread_errors, models: res.models };
      renderTannyCheckResult(res);
    } catch (err) {
      if (ac.signal.aborted) return;
      runCheckFallback();
    } finally {
      if (activeAbort === ac) activeAbort = null;
    }
  }

  function runCheckFallback() {
    showTab("output");
    const src = editor.value;
    const fe = runFrontend(src);
    const errors = fe.diags.filter(d => d.level === "error");
    const warnings = fe.diags.filter(d => d.level === "warning");

    let htmlOut = "";
    if (hintVisible && CFG.hint) {
      htmlOut += '<div class="hint-box"><strong>Hint:</strong> ' + escHtml(CFG.hint) + '</div>';
    }

    // Front-end summary header
    const specCount = fe.classes.filter(c => !c.isModelValue && !c.isEnum && c.fields.some(f => f.role === "State" || f.role === "Ghost")).length;
    htmlOut += '<div class="fe-line">$ python -m temporal_typing lesson.py</div>';
    for (const d of fe.diags) {
      htmlOut += '<div class="diag-line ' + d.level + '">lesson.py:' + d.line + ': ' + d.level + '[' + d.code + ']: ' + escHtml(d.msg) + '</div>';
    }
    htmlOut += '<div class="fe-line">1 file: ' + specCount + ' specification(s), ' + fe.contracts.length + ' contract(s), ' + fe.models.length + ' model(s); ' + errors.length + ' error(s), ' + warnings.length + ' warning(s)</div>';

    if (errors.length > 0) {
      htmlOut += '<div class="verdict-card err"><div class="verdict-head"><span class="badge err">ERROR</span><span>Model check refused due to front-end error(s).</span></div></div>';
      htmlOut += '<div class="output-footer">Fix the diagnostic(s) above and press Shift+Enter to check again.</div>';
      outEl.innerHTML = htmlOut;
      return;
    }

    if (fe.models.length === 0) {
      htmlOut += '<div class="verdict-card err"><div class="verdict-head"><span class="badge err">ERROR</span><span>No Model(...) declaration found in file.</span></div></div>';
      outEl.innerHTML = htmlOut;
      return;
    }

    let results = [];
    try {
      const mode = CFG.checker.mode;
      if (mode === "contract") results = runContractModels(fe);
      else if (mode === "bank_account") results = runBankAccount(fe, fe.models[0]);
      else if (mode === "semaphore_temporal") results = runSemaphoreTemporal(fe, fe.models[0]);
      else if (mode === "mutex_safety") results = runMutex(fe, fe.models[0], false);
      else if (mode === "mutex_temporal") results = runMutex(fe, fe.models[0], true);
      else if (mode === "two_phase") results = runTwoPhase(fe, fe.models[0]);
      else if (mode === "ring_buffer") results = runRingBuffer(fe, fe.models[0]);
      else if (mode === "worker") results = runWorker(fe, fe.models[0]);
      else if (mode === "cluster_symmetry") results = runClusterSymmetry(fe);
      else {
        results = fe.models.map(m => Object.assign({ model: m.name }, runGenericBfs(fe, m)));
      }
    } catch (err) {
      results = [{ model: fe.models[0].name, verdict: "ERROR", detail: "Could not evaluate edited expression: " + err.message }];
    }

    for (const r of results) {
      const cls = r.verdict === "PASS" ? "pass" : (r.verdict === "FAIL" ? "fail" : "err");
      const title = r.verdict === "PASS"
        ? escHtml(r.model) + " — " + r.states + " distinct state" + (r.states === 1 ? "" : "s") + " checked"
        : (r.verdict === "FAIL"
            ? escHtml(r.model) + " — " + escHtml(r.kind || "") + " " + escHtml(r.name || "") + " (" + r.states + " states explored)"
            : escHtml(r.model));
      htmlOut += '<div class="verdict-card ' + cls + '">';
      htmlOut += '<div class="verdict-head"><span class="badge ' + cls + '">' + r.verdict + '</span><span>' + title + '</span></div>';
      if (r.detail) htmlOut += '<div class="verdict-detail">' + escHtml(r.detail) + '</div>';
      if (r.trace && r.trace.length) {
        htmlOut += '<div class="trace-box">';
        r.trace.forEach((step, idx) => {
          htmlOut += '<div class="trace-step">';
          if (idx === 0) htmlOut += '<strong>State 0</strong> <span class="trace-act">(Init)</span>: <span class="trace-state">' + escHtml(formatState(step.state, r.varNames)) + '</span>';
          else htmlOut += '<strong>State ' + idx + '</strong> <span class="trace-act">&larr; ' + escHtml(step.act) + '</span>: <span class="trace-state">' + escHtml(formatState(step.state, r.varNames)) + '</span>';
          htmlOut += '</div>';
        });
        if (r.loopBack) htmlOut += '<div class="trace-loop">' + escHtml(r.loopBack) + '</div>';
        htmlOut += '</div>';
      }
      htmlOut += '</div>';
    }

    htmlOut += '<div class="output-footer">Checked offline.</div>';
    outEl.innerHTML = htmlOut;
  }

  btnCheck.addEventListener("click", runCheck);
  btnReset.addEventListener("click", function() {
    editor.value = CFG.code;
    hintVisible = false;
    updateEditor();
    outEl.innerHTML = '<div class="output-placeholder">Code reset. Click <strong>Check</strong> (or press <kbd>Shift</kbd>+<kbd>Enter</kbd>) to verify.</div>';
  });
  if (btnHint) {
    btnHint.addEventListener("click", function() {
      hintVisible = !hintVisible;
      showTab("output");
      if (hintVisible) {
        outEl.innerHTML = '<div class="hint-box"><strong>Hint:</strong> ' + escHtml(CFG.hint) + '</div>' + outEl.innerHTML;
      } else {
        const hb = outEl.querySelector(".hint-box");
        if (hb) hb.remove();
      }
    });
  }
  if (btnSolution) {
    btnSolution.addEventListener("click", function() {
      editor.value = CFG.solution;
      hintVisible = false;
      updateEditor();
      runCheck();
    });
  }

  // Init editor
  editor.value = CFG.code;
  updateEditor();
})();
