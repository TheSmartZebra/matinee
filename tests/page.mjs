// A real page in a real browser for tests/test_page.py: reads one line of JSON at a time, {js} or {key, code, mod}, and answers each with one line.
//   node tests/page.mjs <browser> <folder for its profile> <address>
import { spawn } from "node:child_process";
import readline from "node:readline";
const [browser, profile, url] = process.argv.slice(2);
const p = spawn(browser, ["--headless=new", "--remote-debugging-port=0", "--user-data-dir=" + profile, "--no-first-run", "--mute-audio", "--disable-extensions", "--disable-gpu", "--no-sandbox", "about:blank"], { stdio: ["ignore", "ignore", "pipe"], detached: true });
const end = () => { try { process.kill(-p.pid, "SIGKILL"); } catch { /* it has ended */ } process.exit(); };
process.on("SIGTERM", end);
const port = await new Promise((yes, no) => { let b = ""; p.stderr.on("data", d => { b += d; const m = b.match(/ws:\/\/[^:]+:(\d+)/); if (m) yes(m[1]); }); p.on("exit", () => no(new Error(b))); setTimeout(() => no(new Error("no browser")), 30000); });
const wrong = [], say = x => process.stdout.write(JSON.stringify(x) + "\n");
let send = null;
async function tab(url) {   // a fresh one in place of the last, which is closed as a person would close it
  const last = send, t = await (await fetch(`http://127.0.0.1:${port}/json/new?about:blank`, { method: "PUT" })).json(), s = new WebSocket(t.webSocketDebuggerUrl), wait = new Map();
  await new Promise(r => { s.onopen = r; });
  let n = 0;
  const mine = (method, params = {}) => new Promise(r => {
    const id = ++n, late = setTimeout(() => { wrong.push("no answer in 30 s: " + method + " " + JSON.stringify(params).slice(0, 300)); wait.delete(id); r({}); }, 30000);
    wait.set(id, x => { clearTimeout(late); r(x); }); s.send(JSON.stringify({ id, method, params }));
  });
  s.onmessage = e => {
    const d = JSON.parse(e.data);
    if (d.id) { if (wait.has(d.id)) wait.get(d.id)(d.result || {}); wait.delete(d.id); }
    else if (d.method === "Runtime.exceptionThrown") wrong.push(d.params.exceptionDetails.exception?.description || d.params.exceptionDetails.text);
    else if (d.method === "Page.javascriptDialogOpening") mine("Page.handleJavaScriptDialog", { accept: true });
  };
  s.onclose = () => { for (const f of wait.values()) f({}); wait.clear(); };
  if (last) await last("Page.close");
  await mine("Runtime.enable"); await mine("Page.enable"); await mine("Emulation.setFocusEmulationEnabled", { enabled: true });
  await mine("Emulation.setDeviceMetricsOverride", { width: 1300, height: 900, deviceScaleFactor: 1, mobile: false });
  await mine("Page.navigate", { url }); send = mine;
}
await tab(url); say({ ready: true });
for await (const line of readline.createInterface({ input: process.stdin })) {
  const d = JSON.parse(line);
  if (d.key) {
    const k = { key: d.key, code: d.code || "", modifiers: d.mod || 0, windowsVirtualKeyCode: d.vk || d.key.toUpperCase().charCodeAt(0) };
    await send("Input.dispatchKeyEvent", { type: d.mod ? "rawKeyDown" : "keyDown", text: d.mod ? undefined : d.key, ...k }); await send("Input.dispatchKeyEvent", { type: "keyUp", ...k });
    say({ value: true });
  } else if (d.go) { await tab(d.go); say({ value: true }); }
  else if (d.wrong) say({ value: wrong.splice(0) });
  else {
    const r = await send("Runtime.evaluate", { expression: `(async () => { ${d.js} })()`, awaitPromise: true, returnByValue: true, userGesture: true });
    say(r.exceptionDetails ? { error: r.exceptionDetails.exception?.description || r.exceptionDetails.text } : { value: r.result?.value });
  }
}
end();
