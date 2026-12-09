"use strict";
// Runs mcpaudit's config checker (mcpaudit/config.py, through checker.py) in Pyodide. Nothing typed or opened here
// leaves the page; the only requests are Pyodide itself and, on request, registry lookups for package names.

const PY_FILES = ["mcpaudit/__init__.py", "mcpaudit/findings.py", "mcpaudit/config.py", "checker.py"];
const PYODIDE = "https://cdn.jsdelivr.net/pyodide/v0.27.7/full/";
const EXACT = /^v?\d+\.\d+\.\d+([.+-][0-9A-Za-z.+-]*)?$/; // same rule as mcpaudit's _EXACT_VERSION
const WHERE = {
  "claude-desktop": "Settings → Developer → Edit Config. Windows: %APPDATA%\\Claude\\claude_desktop_config.json · macOS: ~/Library/Application Support/Claude/claude_desktop_config.json",
  "claude-code": ".mcp.json in a project, or ~/.claude.json (large: it also holds your history, so you can paste just its mcpServers parts)",
  "cursor": "~/.cursor/mcp.json, or .cursor/mcp.json in a project",
  "vscode": ".vscode/mcp.json in a project, or Command Palette → MCP: Open User Configuration",
  "cline": "Cline → MCP Servers → Configure MCP Servers (cline_mcp_settings.json)",
  "windsurf": "~/.codeium/windsurf/mcp_config.json",
  "antigravity": "~/.gemini/antigravity/mcp_config.json (Manage MCP Servers → View raw config)",
  "gemini": "~/.gemini/settings.json, or .gemini/settings.json in a project",
  "other": "Any JSON or JSONC file with mcpServers or servers in it. ~ is your user folder (C:\\Users\\you on Windows)."
};
const BY_NAME = {
  "claude_desktop_config.json": "claude-desktop", ".claude.json": "claude-code", ".mcp.json": "claude-code",
  "cline_mcp_settings.json": "cline"
};
const SEVERITIES = ["critical", "high", "medium", "low"];

const $ = (id) => document.getElementById(id);
let py = null, examples = [], tokens = {}, timer = null, lastResult = null, runId = 0;

function el(tag, props, ...kids) {
  const n = document.createElement(tag);
  if (props) for (const [k, v] of Object.entries(props)) {
    if (k === "class") n.className = v; else if (k.startsWith("on")) n.addEventListener(k.slice(2), v); else n.setAttribute(k, v);
  }
  for (const k of kids) if (k != null && k !== false) n.append(k instanceof Node ? k : document.createTextNode(String(k)));
  return n;
}

function setStatus(msg, isErr, spin) {
  const s = $("status");
  s.className = "status" + (isErr ? " err" : "");
  s.replaceChildren(...(spin ? [el("span", { class: "spinner", "aria-hidden": "true" })] : []), document.createTextNode(msg));
}

// mcpaudit writes commands in backticks; show them as code.
function rich(text) { return String(text).split(/`([^`]+)`/).map((part, i) => i % 2 ? el("code", null, part) : part); }

function plural(n, word) { return n + " " + word + (n === 1 ? "" : "s"); }

function renderFinding(f) {
  return el("article", { class: "finding" },
    el("h3", null, el("span", { class: "sev " + f.severity }, f.severity), el("span", { class: "rule" }, f.rule), f.title),
    el("div", { class: "meta" }, "server ", el("code", null, f.server), f.line ? " · line " + f.line : ""),
    el("p", null, ...rich(f.detail)),
    el("p", { class: "fix" }, el("strong", null, "Fix: "), ...rich(f.fix)));
}

function render(r) {
  lastResult = r;
  const box = $("result");
  if (r.error) { box.replaceChildren(el("p", { class: "status err" }, "Could not check this: " + r.error)); return; }
  if (!r.servers.length) {
    box.replaceChildren(el("p", null, "No MCP servers found in this file."),
      el("p", { class: "muted" }, "The checker reads mcpServers, VS Code's servers and mcp.servers, and projects.*.mcpServers in ~/.claude.json."));
    return;
  }
  const out = [];
  const summary = el("div", { class: "summary" });
  const counts = SEVERITIES.filter(s => r.summary[s]);
  if (counts.length) for (const s of counts) summary.append(el("span", { class: "sev " + s }, r.summary[s] + " " + s));
  else summary.append(el("span", { class: "sev ok" }, "no findings"));
  summary.append(el("span", { class: "muted" }, " in " + plural(r.servers.length, "server") + " · " + r.client));
  out.push(summary,
    el("p", { class: "servers" }, ...r.servers.flatMap((s, i) => [i ? ", " : "", el("code", null, s.name), " (" + s.label + ")"])));

  if (r.findings.length) out.push(...r.findings.map(renderFinding));
  else out.push(el("p", null, "Nothing to fix in the configuration. That covers the config only: ",
    el("code", null, "mcpaudit scan"), " checks what each server's tools say, and ", el("code", null, "mcpaudit lock"),
    " tells you when they change."));

  if (r.lookups.length) {
    const names = r.lookups.map(l => l.name);
    out.push(el("div", { class: "pin", id: "pin" },
      el("h2", { style: "margin-top:0" }, "Pin the versions"),
      el("p", null, "Look up the current release of " + plural(names.length, "package") + " and write it into the config, the way ",
        el("code", null, "mcpaudit config --pin --write"), " does. This sends only these names to the registries: ",
        ...names.flatMap((n, i) => [i ? ", " : "", el("code", null, n)]), "."),
      el("div", { class: "row" }, el("button", { type: "button", class: "btn primary", id: "lookup", onclick: lookUp }, "Look up current versions"))));
  }
  box.replaceChildren(...out);
}

function run() {
  if (!py) return;
  const raw = $("input").value;
  if (!raw.trim()) { lastResult = null; $("result").replaceChildren(el("p", { class: "muted" }, "Choose an example, paste a config, or open a file.")); return; }
  try { render(JSON.parse(py.analyze(raw, $("kind").value, $("committed").checked))); }
  catch (e) { render({ error: "the checker failed (" + e + ")" }); }
}

function schedule() { clearTimeout(timer); timer = setTimeout(run, 250); }

// ---- version lookup (opt-in) --------------------------------------------------------------------------------------

async function latest(l) {
  const url = l.ecosystem === "npm"
    ? "https://registry.npmjs.org/" + (l.name.startsWith("@") ? "@" + encodeURIComponent(l.name.slice(1)) : encodeURIComponent(l.name)) + "/latest"
    : "https://pypi.org/pypi/" + encodeURIComponent(l.name) + "/json";
  const res = await fetch(url, { credentials: "omit", referrerPolicy: "no-referrer", headers: { Accept: "application/json" } });
  if (res.status === 404) return null;
  if (!res.ok) throw new Error("HTTP " + res.status);
  const data = await res.json();
  const v = l.ecosystem === "npm" ? data.version : (data.info || {}).version;
  return typeof v === "string" && v.length < 64 && EXACT.test(v) ? v : null;
}

async function lookUp() {
  const r = lastResult, btn = $("lookup"), id = ++runId;
  if (!r || !r.lookups) return;
  const text = $("input").value, kind = $("kind").value;
  btn.disabled = true; btn.textContent = "Looking up…";
  const versions = {};
  await Promise.all(r.lookups.map(async (l) => {
    const key = l.ecosystem + ":" + l.name.toLowerCase();
    try { versions[key] = await latest(l); } catch (e) { versions[key] = { error: e.message || String(e) }; }
  }));
  if (id !== runId || text !== $("input").value) return; // the text changed meanwhile
  let p;
  try { p = JSON.parse(py.pin(text, kind, JSON.stringify(versions))); } catch (e) { p = { error: String(e) }; }
  const box = $("pin");
  if (p.error) { box.append(el("p", { class: "status err" }, p.error)); btn.disabled = false; btn.textContent = "Try again"; return; }
  const items = p.changes.map(c => el("li", null, el("code", null, c.server), ": ", el("code", null, c.old),
    ...(c.new ? [" → ", el("code", null, c.new)] : [" — ", el("span", { class: "muted" }, c.note)])));
  const kids = [el("p", null, p.applied ? plural(p.applied, "package") + " pinned. Nothing else in the file changed." : "No package could be pinned."), el("ul", null, ...items)];
  if (p.applied) {
    kids.push(el("div", { class: "row" },
      el("button", { type: "button", class: "btn primary", onclick: () => { $("input").value = p.text; run(); $("input").focus(); } }, "Put it in the editor"),
      el("button", { type: "button", class: "btn", onclick: (ev) => copy(p.text, ev.currentTarget) }, "Copy"),
      el("button", { type: "button", class: "btn", onclick: () => download(p.text) }, "Download")),
      el("p", { class: "muted" }, "Save it over the original file, then restart the client. When you upgrade later, change the version on purpose."));
  }
  btn.closest(".row").replaceWith(...kids);
}

async function copy(text, button) {
  try { await navigator.clipboard.writeText(text); button.textContent = "Copied"; }
  catch { button.textContent = "Copy failed: select the text in the editor instead"; }
}

function download(text) {
  const names = { "claude-desktop": "claude_desktop_config.json", "claude-code": ".mcp.json", "cline": "cline_mcp_settings.json",
    "windsurf": "mcp_config.json", "antigravity": "mcp_config.json", "gemini": "settings.json" };
  const a = el("a", { href: URL.createObjectURL(new Blob([text], { type: "application/json" })), download: names[$("kind").value] || "mcp.json" });
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 10000);
}

// ---- inputs -------------------------------------------------------------------------------------------------------

function fill(text) { return text.replace(/\{\{([A-Z_]+)\}\}/g, (m, k) => tokens[k] ?? m); }

function choose(ex) {
  $("input").value = fill(ex.text);
  $("kind").value = ex.kind;
  $("committed").checked = false;
  $("note").textContent = ex.note;
  showWhere();
  document.querySelectorAll("#examples .chip").forEach(c => c.setAttribute("aria-pressed", String(c.dataset.id === ex.id)));
  run();
}

function unpress() {
  document.querySelectorAll("#examples .chip").forEach(c => c.setAttribute("aria-pressed", "false"));
  $("note").textContent = "";
}

function showWhere() { $("where").textContent = "Where to find it: " + WHERE[$("kind").value]; }

async function openFile(file) {
  if (!file) return;
  if (file.size > 2_000_000) { setStatus("That file is over 2 MB; an MCP config is usually a few KB.", true); return; }
  $("input").value = await file.text();
  const kind = BY_NAME[file.name.toLowerCase()];
  if (kind) $("kind").value = kind;
  showWhere(); unpress();
  $("note").textContent = "Opened " + file.name + " (read in this tab, not uploaded).";
  run();
}

async function boot() {
  showWhere();
  try {
    const data = await (await fetch("examples.json")).json();
    examples = data.examples;
    tokens = Object.fromEntries(Object.entries(data.tokens).map(([k, v]) => [k, v.join("")]));
    for (const ex of examples) {
      const b = el("button", { type: "button", class: "chip", "data-id": ex.id, "aria-pressed": "false" }, ex.label);
      b.addEventListener("click", () => choose(ex));
      $("examples").append(b);
    }
    choose(examples[0]);
  } catch (e) { setStatus("Could not load the examples: " + e, true); }

  try {
    if (typeof loadPyodide !== "function") throw new Error("the Pyodide script did not load");
    const pyodide = await loadPyodide({ indexURL: PYODIDE });
    pyodide.FS.mkdirTree("/home/pyodide/mcpaudit");
    for (const f of PY_FILES) {
      const res = await fetch(f);
      if (!res.ok) throw new Error("could not load " + f);
      pyodide.FS.writeFile("/home/pyodide/" + f, await res.text());
    }
    pyodide.runPython("import sys\nsys.path.insert(0, '/home/pyodide')\nimport checker");
    const mod = pyodide.pyimport("checker");
    py = { analyze: mod.analyze, pin: mod.pin };
    setStatus("Ready. Paste your own config, or open the file.");
    run();
  } catch (e) {
    setStatus("Could not start Python in the browser (" + e + "). Use the command line instead: pipx run --spec pyhroff-mcpaudit mcpaudit config", true);
  }
}

$("input").addEventListener("input", () => { unpress(); schedule(); });
$("kind").addEventListener("change", () => { showWhere(); run(); });
$("committed").addEventListener("change", run);
$("open").addEventListener("click", () => $("file").click());
$("file").addEventListener("change", (e) => { openFile(e.target.files[0]); e.target.value = ""; });
const ta = $("input");
ta.addEventListener("dragover", (e) => { e.preventDefault(); ta.classList.add("drop"); });
ta.addEventListener("dragleave", () => ta.classList.remove("drop"));
ta.addEventListener("drop", (e) => { e.preventDefault(); ta.classList.remove("drop"); openFile(e.dataTransfer.files[0]); });
boot();
