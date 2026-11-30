// tanny compiled to WebAssembly: Rust front-end + TLA+ translator (`tanny_wasm.wasm`)
// paired with Manyan (`manyan.wasm`) running in a Web Worker.

const node = typeof process === "object" && process.versions?.node;
const NodeWorker = node ? (await import("node:worker_threads")).Worker : null;
const WORKER = new URL("./worker.js", import.meta.url);
const STACK_MB = 64;

const encoder = new TextEncoder();
const decoder = new TextDecoder();

let tannyPromise;
let manyanPromise;

async function readWasmBytes(url) {
  if (node) {
    const { readFile } = await import("node:fs/promises");
    return readFile(url);
  }
  const res = await fetch(url);
  if (!res.ok) throw new Error(`failed to load ${url}: HTTP ${res.status}`);
  return res.arrayBuffer();
}

function loadTanny() {
  tannyPromise ??= (async () => {
    const bytes = await readWasmBytes(new URL("./tanny_wasm.wasm", import.meta.url));
    const { instance } = await WebAssembly.instantiate(bytes, {});
    return instance.exports;
  })();
  return tannyPromise;
}

function loadManyan() {
  manyanPromise ??= (async () => {
    const bytes = await readWasmBytes(new URL("./manyan.wasm", import.meta.url));
    return WebAssembly.compile(bytes);
  })();
  return manyanPromise;
}

async function callTanny(fnName, payload) {
  const wasm = await loadTanny();
  const inputBytes = encoder.encode(JSON.stringify(payload));
  const inPtr = wasm.alloc(inputBytes.length);
  try {
    new Uint8Array(wasm.memory.buffer, inPtr, inputBytes.length).set(inputBytes);
    const outPtr = wasm[fnName](inPtr, inputBytes.length);
    const outLen = wasm.output_len();
    const outBytes = new Uint8Array(wasm.memory.buffer, outPtr, outLen);
    return JSON.parse(decoder.decode(outBytes));
  } finally {
    wasm.dealloc(inPtr, inputBytes.length);
  }
}

async function runManyanWorker(args, files, signal) {
  const module = await loadManyan();
  signal?.throwIfAborted();
  const worker = node
    ? new NodeWorker(WORKER, { resourceLimits: { stackSizeMb: STACK_MB } })
    : new Worker(WORKER, { type: "module" });
  const on = (event, fn) => (node ? worker.on(event, fn) : worker.addEventListener(event, (e) => fn(e.data ?? e)));
  try {
    return await new Promise((resolve, reject) => {
      signal?.addEventListener("abort", () => reject(signal.reason), { once: true });
      on("message", (r) => (r.error ? reject(new Error(r.error)) : resolve(r)));
      on("error", (e) => reject(e instanceof Error ? e : new Error(e.message ?? String(e))));
      if (node) worker.on("exit", (code) => reject(new Error(`manyan worker exited with ${code}`)));
      worker.postMessage({ module, args, files });
    });
  } finally {
    worker.terminate();
  }
}

/**
 * Translate a Python `temporal-typing` file to TLA+ modules and `.cfg`.
 */
export async function translate(source, { file = "lesson.py" } = {}) {
  return callTanny("translate", { file, source });
}

/**
 * Check every `Model` in a Python `temporal-typing` source string using
 * `tanny` + `manyan.wasm`.
 */
export async function check(source, { file = "lesson.py", signal } = {}) {
  const translated = await translate(source, { file });
  const verdicts = [];

  for (const m of translated.models) {
    if (m.error) {
      const v = {
        file: m.file,
        model: m.model,
        verdict: "ERROR",
        kind: m.error.code,
        name: null,
        detail: m.error.detail,
        distinct: null,
        warnings: m.warnings,
        trace: [],
        line: `ERROR ${m.file}::${m.model}  ${m.error.code}: ${m.error.detail}`,
      };
      verdicts.push(v);
      continue;
    }

    const args = [];
    if (!m.check_deadlock) args.push("-deadlock");
    args.push("-config", "Main.cfg", "Main.tla");

    const run = await runManyanWorker(args, m.files, signal);
    const v = await callTanny("judge", {
      meta: m.meta,
      status: run.status,
      result: run.result,
      output: run.output,
    });
    verdicts.push(v);
  }

  return {
    diagnostics: translated.diagnostics,
    unread_errors: translated.unread_errors,
    models: translated.models,
    verdicts,
  };
}
