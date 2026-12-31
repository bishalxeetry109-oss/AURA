#!/usr/bin/env node
/* Minimal stdio JSON debug bridge for Node.js (no DAP dependency).
 *
 * The IDE spawns this script with the target file. The bridge launches the
 * target under `--inspect-brk=0`, speaks the Chrome DevTools Protocol over the
 * printed WebSocket URL, and exchanges newline-delimited JSON commands/events
 * with the IDE using the same sentinel protocol as the Python bridge.
 */
"use strict";

const { spawn } = require("child_process");
const fs = require("fs");
const net = require("net");
const path = require("path");
const readline = require("readline");
const { pathToFileURL, fileURLToPath } = require("url");

const SENTINEL = "@@AURA_DEBUG@@";
const log = !!process.env.AURA_DEBUG_VERBOSE;
const targetArg = process.argv[2];
if (!targetArg) {
  process.stderr.write("usage: node_debug_bridge.js <script>\n");
  process.exit(2);
}

let breakpoints = {};
try {
  breakpoints = JSON.parse(process.env.AURA_DEBUG_BREAKPOINTS || "{}") || {};
} catch (_error) {
  breakpoints = {};
}

function emit(event, payload) {
  process.stdout.write(SENTINEL + JSON.stringify({ event, ...(payload || {}) }) + "\n");
}

const commandQueue = [];
const waiters = [];
function onCommand(command) {
  if (waiters.length) {
    waiters.shift()(command);
  } else {
    commandQueue.push(command);
  }
}
function nextCommand() {
  if (commandQueue.length) {
    return Promise.resolve(commandQueue.shift());
  }
  return new Promise((resolve) => waiters.push(resolve));
}

let child = null;
let socket = null;

const port = process.env.AURA_DEBUG_PORT;
if (port) {
  socket = net.createConnection({ host: "127.0.0.1", port: Number(port) });
  const rl = readline.createInterface({ input: socket });
  rl.on("line", (line) => {
    try {
      onCommand(JSON.parse(line));
    } catch (_error) {
      /* ignore malformed command */
    }
  });
  socket.on("error", () => {});
  process.stdin.on("data", (chunk) => {
    if (child && child.stdin && child.stdin.writable) {
      child.stdin.write(chunk);
    }
  });
  process.stdin.on("end", () => {
    if (child && child.stdin && child.stdin.writable) {
      child.stdin.end();
    }
  });
} else {
  const rl = readline.createInterface({ input: process.stdin });
  rl.on("line", (line) => {
    try {
      onCommand(JSON.parse(line));
    } catch (_error) {
      /* ignore malformed command */
    }
  });
}

let target = path.resolve(targetArg);
try {
  target = fs.realpathSync(target);
} catch (_error) {
  /* keep resolved path */
}

let ws = null;
let messageId = 0;
const pending = new Map();
let breakpointRecords = [];
let activeCallFrameId = null;
let entryReleased = false;
const scriptUrls = new Map();
const parsedScripts = new Map();

function cdp(method, params) {
  return new Promise((resolve, reject) => {
    if (!ws) {
      reject(new Error("debugger socket not connected"));
      return;
    }
    const id = ++messageId;
    pending.set(id, { resolve, reject });
    ws.send(JSON.stringify({ id, method, params: params || {} }));
  });
}

const BASE64_CHARS =
  "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

function decodeVlqSegment(segment) {
  const values = [];
  let value = 0;
  let shift = 0;
  for (let i = 0; i < segment.length; i++) {
    const digit = BASE64_CHARS.indexOf(segment[i]);
    if (digit < 0) {
      continue;
    }
    const continuation = digit & 32;
    value += (digit & 31) << shift;
    if (continuation) {
      shift += 5;
    } else {
      const negative = value & 1;
      const result = value >> 1;
      values.push(negative ? -result : result);
      value = 0;
      shift = 0;
    }
  }
  return values;
}

function decodeMappings(mappings) {
  const lines = [];
  let source = 0;
  let originalLine = 0;
  let originalColumn = 0;
  let name = 0;
  for (const lineText of String(mappings || "").split(";")) {
    const entries = [];
    let generatedColumn = 0;
    for (const segmentText of lineText.split(",")) {
      if (!segmentText) {
        continue;
      }
      const fields = decodeVlqSegment(segmentText);
      if (!fields.length) {
        continue;
      }
      generatedColumn += fields[0];
      if (fields.length >= 4) {
        source += fields[1];
        originalLine += fields[2];
        originalColumn += fields[3];
        if (fields.length >= 5) {
          name += fields[4];
        }
        entries.push({
          generatedColumn,
          source,
          originalLine,
          originalColumn,
        });
      }
    }
    lines.push(entries);
  }
  return { lines };
}

function mapOriginalToGenerated(map, originalLine) {
  if (!map || !map.lines) {
    return null;
  }
  let best = null;
  for (let generated = 0; generated < map.lines.length; generated++) {
    for (const segment of map.lines[generated]) {
      if (segment.originalLine === originalLine) {
        if (!best || generated < best.line) {
          best = { line: generated, column: segment.generatedColumn };
        }
      }
    }
  }
  return best;
}

function mapGeneratedToOriginal(map, generatedLine, generatedColumn) {
  if (!map || !map.lines) {
    return null;
  }
  let chosen = null;
  const entries = map.lines[generatedLine] || [];
  for (const segment of entries) {
    if (segment.generatedColumn <= generatedColumn) {
      chosen = segment;
    } else if (!chosen) {
      chosen = segment;
    }
  }
  if (!chosen) {
    for (let line = generatedLine - 1; line >= 0 && !chosen; line--) {
      const previous = map.lines[line] || [];
      if (previous.length) {
        chosen = previous[previous.length - 1];
      }
    }
  }
  return chosen
    ? { line: chosen.originalLine, column: chosen.originalColumn }
    : null;
}

async function loadSourceMap(sourceMapURL) {
  const raw = String(sourceMapURL || "").trim();
  if (!raw) {
    return null;
  }
  let text = "";
  if (raw.startsWith("data:")) {
    const comma = raw.indexOf(",");
    if (comma < 0) {
      return null;
    }
    const header = raw.slice(0, comma);
    const body = raw.slice(comma + 1);
    text = header.includes(";base64")
      ? Buffer.from(body, "base64").toString("utf8")
      : decodeURIComponent(body);
  } else if (raw.startsWith("file://")) {
    text = fs.readFileSync(fileURLToPath(raw), "utf8");
  } else {
    return null;
  }
  const parsed = JSON.parse(text);
  if (!parsed || !parsed.mappings) {
    return null;
  }
  parsed.decoded = decodeMappings(parsed.mappings);
  return parsed.decoded;
}

function resolveTargetFile(file) {
  try {
    return fs.realpathSync(file);
  } catch (_error) {
    return path.resolve(file);
  }
}

function fileUrls(file) {
  const resolved = resolveTargetFile(file);
  return [resolved, pathToFileURL(resolved).href];
}

async function applyMappedBreakpointsForScript(scriptId, info) {
  const matching = [];
  for (const [file, rows] of Object.entries(breakpoints || {})) {
    const variants = fileUrls(file);
    if (variants.includes(info.url)) {
      matching.push({ file, rows: rows || [] });
    }
  }
  for (const { file, rows } of matching) {
    const remaining = [];
    for (const record of breakpointRecords) {
      if (record.file === file) {
        try {
          await cdp("Debugger.removeBreakpoint", { breakpointId: record.id });
        } catch (_error) {
          /* ignore */
        }
      } else {
        remaining.push(record);
      }
    }
    breakpointRecords = remaining;
    for (const row of rows) {
      const line = typeof row === "object" && row !== null ? row.line : row;
      const condition =
        typeof row === "object" && row !== null ? String(row.condition || "") : "";
      const mapped = info.map
        ? mapOriginalToGenerated(info.map, Math.max(0, Number(line) - 1))
        : { line: Math.max(0, Number(line) - 1), column: 0 };
      if (!mapped) {
        continue;
      }
      try {
        const result = await cdp("Debugger.setBreakpoint", {
          location: {
            scriptId,
            lineNumber: mapped.line,
            columnNumber: mapped.column || 0,
          },
          condition,
        });
        if (result && result.breakpointId) {
          breakpointRecords.push({ id: result.breakpointId, file });
        }
      } catch (_error) {
        /* ignore individual breakpoint failures */
      }
    }
  }
}

async function handleScriptParsed(params) {
  const scriptId = params.scriptId;
  if (!scriptId) {
    return;
  }
  const info = { url: String(params.url || ""), map: null };
  parsedScripts.set(scriptId, info);
  if (params.url) {
    scriptUrls.set(scriptId, params.url);
  }
  if (params.sourceMapURL) {
    try {
      info.map = await loadSourceMap(params.sourceMapURL);
    } catch (_error) {
      info.map = null;
    }
  }
  const isTypeScriptScript = /\.(ts|tsx|mts|cts)$/.test(info.url);
  if (info.map || isTypeScriptScript) {
    try {
      await applyMappedBreakpointsForScript(scriptId, info);
    } catch (_error) {
      /* ignore source map breakpoint failures */
    }
  }
}

async function applyBreakpoints(mapping) {
  for (const record of breakpointRecords) {
    try {
      await cdp("Debugger.removeBreakpoint", { breakpointId: record.id });
    } catch (_error) {
      /* ignore */
    }
  }
  breakpointRecords = [];
  for (const [file, rows] of Object.entries(mapping || {})) {
    const urls = fileUrls(file);
    const isTypeScript = /\.(ts|tsx|mts|cts)$/.test(urls[0]);
    const mappedScripts = [];
    for (const [scriptId, info] of parsedScripts.entries()) {
      const isTypeScriptScript = /\.(ts|tsx|mts|cts)$/.test(info.url);
      if ((info.map || isTypeScriptScript) && urls.includes(info.url)) {
        mappedScripts.push([scriptId, info]);
      }
    }
    for (const row of rows || []) {
      const line = typeof row === "object" && row !== null ? row.line : row;
      const condition =
        typeof row === "object" && row !== null ? String(row.condition || "") : "";
      let appliedMapped = false;
      for (const [scriptId, info] of mappedScripts) {
        const mapped = info.map
          ? mapOriginalToGenerated(info.map, Math.max(0, Number(line) - 1))
          : { line: Math.max(0, Number(line) - 1), column: 0 };
        if (!mapped) {
          continue;
        }
        try {
          const result = await cdp("Debugger.setBreakpoint", {
            location: {
              scriptId,
              lineNumber: mapped.line,
              columnNumber: mapped.column || 0,
            },
            condition,
          });
          if (result && result.breakpointId) {
            breakpointRecords.push({ id: result.breakpointId, file });
            appliedMapped = true;
          }
        } catch (_error) {
          /* ignore */
        }
      }
      if (appliedMapped || isTypeScript) {
        continue;
      }
      const urlVariants = isTypeScript ? urls : [urls[1]];
      for (const url of urlVariants) {
        try {
          const result = await cdp("Debugger.setBreakpointByUrl", {
            url,
            lineNumber: Math.max(0, Number(line) - 1),
            condition,
          });
          if (result && result.breakpointId) {
            breakpointRecords.push({ id: result.breakpointId, file });
          }
        } catch (_error) {
          /* a single bad breakpoint should not abort the session */
        }
      }
    }
  }
  return breakpointRecords.length;
}

function summarizeValue(remote) {
  if (!remote) {
    return "undefined";
  }
  if (Object.prototype.hasOwnProperty.call(remote, "value")) {
    try {
      return JSON.stringify(remote.value);
    } catch (_error) {
      return String(remote.value);
    }
  }
  if (remote.description) {
    return String(remote.description);
  }
  return String(remote.type || "undefined");
}

async function collectVariables(frame) {
  const out = {};
  if (!frame) {
    return out;
  }
  for (const scope of frame.scopeChain || []) {
    if (!["local", "module", "block"].includes(scope.type)) {
      continue;
    }
    if (!scope.object || !scope.object.objectId) {
      continue;
    }
    try {
      const result = await cdp("Runtime.getProperties", {
        objectId: scope.object.objectId,
        ownProperties: true,
      });
      for (const prop of result.result || []) {
        if (!prop || !prop.name || prop.name.startsWith(":")) {
          continue;
        }
        out[prop.name] = summarizeValue(prop.value);
      }
    } catch (_error) {
      /* ignore scope failures */
    }
  }
  return out;
}

function mapFrames(params) {
  const frames = [];
  for (const frame of params.callFrames || []) {
    const scriptId = frame.location && frame.location.scriptId;
    const info = scriptId ? parsedScripts.get(scriptId) : null;
    const url = frame.url || (info && info.url) || (scriptId ? scriptUrls.get(scriptId) || "" : "");
    let file = url;
    if (url.startsWith("file://")) {
      try {
        file = fileURLToPath(url);
      } catch (_error) {
        /* keep url */
      }
    } else if (!path.isAbsolute(url)) {
      continue;
    }
    let line = frame.location ? frame.location.lineNumber + 1 : 1;
    if (info && info.map && frame.location) {
      const mapped = mapGeneratedToOriginal(
        info.map,
        frame.location.lineNumber,
        frame.location.columnNumber || 0
      );
      if (mapped) {
        line = mapped.line + 1;
      }
    }
    frames.push({
      file,
      line,
      name: frame.functionName || "<anonymous>",
    });
  }
  return frames;
}

async function handlePaused(params) {
  if (!entryReleased || params.reason === "Break on start") {
    entryReleased = true;
    try {
      await cdp("Debugger.resume");
    } catch (_error) {
      /* ignore */
    }
    return;
  }
  const callFrames = params.callFrames || [];
  const top = callFrames[0] || null;
  if (log) {
    process.stderr.write(
      "[bridge] frames=" +
        JSON.stringify(callFrames.slice(0, 2).map((f) => ({
          url: f.url,
          line: f.location && f.location.lineNumber,
          name: f.functionName,
        }))) +
        "\n"
    );
  }
  const frames = mapFrames(params);
  if (!frames.length) {
    try {
      await cdp("Debugger.resume");
    } catch (_error) {
      /* ignore */
    }
    return;
  }
  activeCallFrameId = top ? top.callFrameId : null;
  const variables = await collectVariables(top);
  emit("stopped", {
    reason: params.reason === "other" ? "breakpoint" : params.reason || "breakpoint",
    frames,
    variables,
  });
  while (true) {
    const command = await nextCommand();
    const name = String(command.cmd || "continue");
    try {
      if (name === "continue" || name === "c") {
        await cdp("Debugger.resume");
        return;
      }
      if (name === "next" || name === "n") {
        await cdp("Debugger.stepOver");
        return;
      }
      if (name === "step" || name === "s") {
        await cdp("Debugger.stepInto");
        return;
      }
      if (name === "return" || name === "r") {
        await cdp("Debugger.stepOut");
        return;
      }
      if (name === "evaluate") {
        const expression = String(command.expression || "");
        try {
          const result = await cdp("Debugger.evaluateOnCallFrame", {
            callFrameId: activeCallFrameId,
            expression,
            generatePreview: true,
          });
          if (result.exceptionDetails) {
            emit("evaluated", {
              ok: false,
              value: result.exceptionDetails.text || "Error",
              expression,
            });
          } else {
            emit("evaluated", {
              ok: true,
              value: summarizeValue(result.result),
              expression,
            });
          }
        } catch (error) {
          emit("evaluated", {
            ok: false,
            value: String((error && error.message) || error),
            expression,
          });
        }
        continue;
      }
      if (name === "breakpoints") {
        await applyBreakpoints(command.breakpoints || {});
        emit("breakpoints", { ok: true });
        continue;
      }
      if (name === "pause_on_exceptions") {
        await cdp("Debugger.setPauseOnExceptions", {
          state: command.enabled ? "uncaught" : "none",
        });
        emit("pause_on_exceptions", { ok: true, enabled: !!command.enabled });
        continue;
      }
      if (name === "quit") {
        try {
          child.kill();
        } catch (_error) {
          /* ignore */
        }
        process.exit(0);
      }
    } catch (error) {
      process.stderr.write(String((error && error.message) || error) + "\n");
      try {
        await cdp("Debugger.resume");
      } catch (_error) {
        /* ignore */
      }
      return;
    }
  }
}

function connectInspector(url) {
  ws = new WebSocket(url);
  ws.addEventListener("open", async () => {
    try {
      await cdp("Runtime.enable");
      await cdp("Debugger.enable");
      if (process.env.AURA_DEBUG_PAUSE_EXCEPTIONS === "1") {
        try {
          await cdp("Debugger.setPauseOnExceptions", { state: "uncaught" });
        } catch (_error) {
          /* ignore */
        }
      }
      const applied = await applyBreakpoints(breakpoints);
      if (log) {
        process.stderr.write(
          "[bridge] connected breakpoints=" + JSON.stringify(applied) + "\n"
        );
      }
      entryReleased = true;
      try {
        await cdp("Runtime.runIfWaitingForDebugger");
      } catch (error) {
        if (log) {
          process.stderr.write("[bridge] runIfWaiting error=" + ((error && error.message) || error) + "\n");
        }
      }
      try {
        await cdp("Debugger.resume");
      } catch (error) {
        if (log) {
          process.stderr.write("[bridge] resume error=" + ((error && error.message) || error) + "\n");
        }
      }
    } catch (error) {
      process.stderr.write(String((error && error.message) || error) + "\n");
    }
  });
  ws.addEventListener("message", (event) => {
    let message;
    try {
      message = JSON.parse(String(event.data));
    } catch (_error) {
      return;
    }
    if (message.id && pending.has(message.id)) {
      const waiter = pending.get(message.id);
      pending.delete(message.id);
      if (message.error) {
        waiter.reject(new Error(message.error.message || "CDP error"));
      } else {
        waiter.resolve(message.result || {});
      }
      return;
    }
    if (message.method === "Debugger.scriptParsed") {
      handleScriptParsed(message.params || {}).catch((error) => {
        process.stderr.write(String((error && error.message) || error) + "\n");
      });
      return;
    }
    if (message.method === "Debugger.paused") {
      if (log) {
        process.stderr.write(
          "[bridge] paused reason=" + (message.params && message.params.reason) + "\n"
        );
      }
      handlePaused(message.params || {}).catch((error) => {
        process.stderr.write(String((error && error.message) || error) + "\n");
      });
    }
  });
  ws.addEventListener("error", () => {
    process.stderr.write("Debugger WebSocket error\n");
  });
}

function findDependency(startDir, name) {
  let dir = startDir;
  for (;;) {
    const candidate = path.join(dir, "node_modules", name, "package.json");
    if (fs.existsSync(candidate)) {
      return true;
    }
    const parent = path.dirname(dir);
    if (parent === dir) {
      return false;
    }
    dir = parent;
  }
}

function findTsconfig(startDir) {
  let dir = startDir;
  while (dir) {
    const candidate = path.join(dir, "tsconfig.json");
    if (fs.existsSync(candidate)) {
      return candidate;
    }
    const parent = path.dirname(dir);
    if (parent === dir) {
      return "";
    }
    dir = parent;
  }
  return "";
}

const isTypeScript = /\.(ts|tsx|mts|cts)$/.test(target);
const isTsx = /\.tsx$/.test(target);
const hasTsxLoader = isTypeScript && findDependency(path.dirname(target), "tsx");
const tsconfigPath = isTypeScript ? findTsconfig(path.dirname(target)) : "";
const supportsTransformTypes = !!(
  process.allowedNodeEnvironmentFlags &&
  process.allowedNodeEnvironmentFlags.has("--experimental-transform-types")
);

const exitHook = path.join(__dirname, "node_debug_exit_hook.js");
const launchArgs = ["--inspect-brk=0", "--require", exitHook];
if (isTypeScript && (isTsx || !supportsTransformTypes) && hasTsxLoader) {
  launchArgs.push("--import", "tsx");
} else if (isTypeScript && supportsTransformTypes) {
  launchArgs.push("--experimental-transform-types");
}
if (
  isTypeScript &&
  !hasTsxLoader &&
  tsconfigPath &&
  findDependency(path.dirname(target), "tsconfig-paths")
) {
  launchArgs.push("--require", "tsconfig-paths/register");
}
if (isTsx && !hasTsxLoader && log) {
  process.stderr.write(
    "[bridge] .tsx needs the tsx package in node_modules; trying Node's native loader\n"
  );
}
launchArgs.push(target);
const launchEnv = { ...process.env };
if (tsconfigPath) {
  launchEnv.TS_NODE_PROJECT = tsconfigPath;
  launchEnv.TSX_TSCONFIG_PATH = tsconfigPath;
}
child = spawn(process.execPath, launchArgs, {
  cwd: path.dirname(target),
  env: launchEnv,
  stdio: ["pipe", "pipe", "pipe"],
});

let inspectorBuffer = "";
let inspectorConnected = false;
child.stderr.on("data", (chunk) => {
  const text = chunk.toString();
  if (!inspectorConnected) {
    inspectorBuffer += text;
    const match = inspectorBuffer.match(/Debugger listening on (ws:\/\/\S+)/);
    if (match) {
      inspectorConnected = true;
      connectInspector(match[1]);
      return;
    }
    if (text.includes("Error")) {
      process.stderr.write(text);
    }
  } else {
    if (text.includes("Waiting for the debugger to disconnect")) {
      try {
        if (ws) {
          ws.close();
        }
      } catch (_error) {
        /* ignore */
      }
    } else {
      process.stderr.write(text);
    }
  }
});
child.stdout.on("data", (chunk) => {
  process.stdout.write(chunk);
});
child.on("exit", (code) => {
  emit("finished", { exit: typeof code === "number" ? code : 0 });
  process.exit(0);
});
child.on("error", (error) => {
  process.stderr.write(String((error && error.message) || error) + "\n");
  emit("finished", { exit: 1 });
  process.exit(1);
});
