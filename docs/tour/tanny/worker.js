import { runManyan } from "./engine.js";

const node = typeof process === "object" && process.versions?.node;
const port = node ? (await import("node:worker_threads")).parentPort : self;

const handle = async ({ module, args, files }) => {
  try {
    port.postMessage(await runManyan(module, args, files));
  } catch (e) {
    port.postMessage({ error: e?.message ?? String(e) });
  }
};

if (node) port.on("message", handle);
else port.addEventListener("message", (e) => handle(e.data));
