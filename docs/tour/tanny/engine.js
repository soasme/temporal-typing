// One run of manyan in this thread: a fresh instance of the module on files in memory.

import createManyan from "./manyan.mjs";

const RESULT = "/result.json";

export async function runManyan(module, args, files) {
  let at = 0;
  const output = [];
  const m = await createManyan({
    noInitialRun: true,
    instantiateWasm: (imports, done) => {
      WebAssembly.instantiate(module, imports).then((i) => done(i, module));
      return {};
    },
    preRun: [
      (m) =>
        m.FS.init(
          () => (at < 0 ? null : null),
          (c) => output.push(c),
          (c) => output.push(c),
        ),
    ],
  });
  m.FS.mkdir("/work");
  for (const [path, data] of Object.entries(files)) {
    const parts = path.split("/");
    for (let i = 1; i < parts.length; i++) {
      const dir = "/work/" + parts.slice(0, i).join("/");
      if (!m.FS.analyzePath(dir).exists) m.FS.mkdir(dir);
    }
    m.FS.writeFile("/work/" + path, data);
  }
  m.FS.chdir("/work");
  let status;
  try {
    status = m.callMain(["-result", RESULT, ...args]);
  } catch (e) {
    if (e instanceof RangeError) {
      throw new Error("manyan: the thread's stack ran out");
    }
    if (e?.name !== "ExitStatus") throw e;
    status = e.status;
  }
  const text = m.FS.analyzePath(RESULT).exists ? m.FS.readFile(RESULT, { encoding: "utf8" }) : "";
  const result = text ? JSON.parse(text) : null;
  const outText = new TextDecoder().decode(new Uint8Array(output.map((c) => c & 255)));
  return { status, output: outText, result };
}
