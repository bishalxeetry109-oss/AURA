/* KALI Monaco editor controller. All filesystem and LSP access goes through
 * the Python QWebChannel bridge; this script has no Node/Electron APIs. */
(function () {
  "use strict";

  var state = {
    editor: null,
    model: null,
    path: "",
    language: "plaintext",
    bridge: null,
    requestId: 0,
    pending: new Map(),
    suppressChange: false,
    diagnostics: new Map(),
    ghostDecorations: [],
    ghostText: "",
    previewDecorations: [],
    previewEdits: [],
    cursor: { line: 1, column: 1 },
    selection: { startLine: 1, startColumn: 1, endLine: 1, endColumn: 1, text: "" },
    initialized: false,
    changeTimer: 0,
    cursorTimer: 0,
    pendingChanges: [],
    changeBursts: 0
  };

  var DEFAULT_SYNTAX = {
    keyword: "#c792ea",
    string: "#c3e88d",
    comment: "#6b7385",
    number: "#f78c6c",
    function: "#82aaff",
    class: "#ffcb6b",
    operator: "#89ddff",
    text: "#d7dae0"
  };

  function uriToPath(uri) {
    if (!uri) return "";
    var raw = String(uri);
    if (raw.indexOf("file://") !== 0) return raw;
    var rest = decodeURIComponent(raw.slice("file://".length));
    if (/^\/[A-Za-z]:/.test(rest)) rest = rest.slice(1);
    return rest.replace(/\//g, "\\");
  }

  function pathToUri(path) {
    var p = String(path || "").replace(/\\/g, "/");
    if (/^[A-Za-z]:/.test(p)) p = "/" + p;
    return monaco.Uri.parse("file://" + p);
  }

  function lspSeverityToMonaco(sev) {
    switch (Number(sev || 1)) {
      case 1: return monaco.MarkerSeverity.Error;
      case 2: return monaco.MarkerSeverity.Warning;
      case 3: return monaco.MarkerSeverity.Info;
      case 4: return monaco.MarkerSeverity.Hint;
      default: return monaco.MarkerSeverity.Error;
    }
  }

  function lspKindToMonaco(kind, fallback) {
    var K = monaco.languages.CompletionItemKind;
    var map = {
      1: K.Text, 2: K.Method, 3: K.Function, 4: K.Constructor, 5: K.Field,
      6: K.Variable, 7: K.Class, 8: K.Interface, 9: K.Module, 10: K.Property,
      11: K.Unit, 12: K.Value, 13: K.Enum, 14: K.Keyword, 15: K.Snippet,
      16: K.Color, 17: K.File, 18: K.Reference, 19: K.Folder, 20: K.EnumMember,
      21: K.Constant, 22: K.Struct, 23: K.Event, 24: K.Operator, 25: K.TypeParameter
    };
    return map[Number(kind)] || fallback || K.Text;
  }

  function symbolKindToMonaco(kind) {
    var S = monaco.languages.SymbolKind;
    var map = {
      1: S.File, 2: S.Module, 3: S.Namespace, 4: S.Package, 5: S.Class,
      6: S.Method, 7: S.Property, 8: S.Field, 9: S.Constructor, 10: S.Enum,
      11: S.Interface, 12: S.Function, 13: S.Variable, 14: S.Constant,
      15: S.String, 16: S.Number, 17: S.Boolean, 18: S.Array, 19: S.Object,
      20: S.Key, 21: S.Null, 22: S.EnumMember, 23: S.Struct, 24: S.Event,
      25: S.Operator, 26: S.TypeParameter
    };
    return map[Number(kind)] || S.Variable;
  }

  function lspRangeToMonaco(range) {
    if (!range) return new monaco.Range(1, 1, 1, 1);
    var s = range.start || {}, e = range.end || s;
    return new monaco.Range(
      Number(s.line || 0) + 1, Number(s.character || 0) + 1,
      Number(e.line !== undefined ? e.line : s.line || 0) + 1,
      Number(e.character !== undefined ? e.character : s.character || 0) + 1
    );
  }

  function monacoRangeToLsp(range) {
    return {
      start: { line: Math.max(0, range.startLineNumber - 1), character: Math.max(0, range.startColumn - 1) },
      end: { line: Math.max(0, range.endLineNumber - 1), character: Math.max(0, range.endColumn - 1) }
    };
  }

  function runtimeEditToMonaco(edit) {
    var r = edit.range || edit;
    var startLine = edit.startLine || edit.start_line || (r.start ? r.start.line + 1 : (r.startLineNumber || 1));
    var startCol = edit.startColumn || edit.start_column || (r.start ? r.start.character + 1 : (r.startColumn || 1));
    var endLine = edit.endLine || edit.end_line || (r.end ? r.end.line + 1 : (r.endLineNumber || startLine));
    var endCol = edit.endColumn || edit.end_column || (r.end ? r.end.character + 1 : (r.endColumn || startCol));
    return { range: new monaco.Range(startLine, startCol, endLine, endCol), text: edit.text != null ? String(edit.text) : "" };
  }

  function setStatus(text) {
    var el = document.getElementById("status");
    if (!el) return;
    el.textContent = text || "";
    el.classList.toggle("visible", !!text);
    if (text) {
      clearTimeout(setStatus._timer);
      setStatus._timer = setTimeout(function () { el.classList.remove("visible"); }, 2400);
    }
  }

  function hideLoading() {
    var el = document.getElementById("loading");
    if (el) el.classList.add("hidden");
    window.kaliEditorReady = true;
  }

  function hexToRgb(hex) {
    var value = String(hex || "").replace("#", "").trim();
    if (value.length === 3) {
      value = value.split("").map(function (part) { return part + part; }).join("");
    }
    if (value.length !== 6) return null;
    return {
      r: parseInt(value.slice(0, 2), 16),
      g: parseInt(value.slice(2, 4), 16),
      b: parseInt(value.slice(4, 6), 16)
    };
  }

  function rgba(hex, alpha) {
    var color = hexToRgb(hex);
    if (!color) return hex;
    return "rgba(" + color.r + "," + color.g + "," + color.b + "," + alpha + ")";
  }

  function isLight(hex) {
    var color = hexToRgb(hex);
    if (!color) return false;
    return (0.2126 * color.r + 0.7152 * color.g + 0.0722 * color.b) > 150;
  }

  function applyCssTokens(t, editorBg, accent, panel, border) {
    var root = document.documentElement;
    if (!root) return;
    var light = isLight(editorBg);
    root.style.colorScheme = light ? "light" : "dark";
    var vars = {
      "--kali-bg": editorBg,
      "--kali-panel": panel,
      "--kali-border": border,
      "--kali-text": t.text || t.editor_fg || "#eaeaea",
      "--kali-muted": t.text_muted || "#989aa3",
      "--kali-faint": t.text_faint || "#82848e",
      "--kali-accent": t.accent_soft || accent,
      "--kali-cursor": accent,
      "--kali-selection": rgba(accent, light ? 0.18 : 0.24),
      "--kali-gutter": t.gutter_fg || t.text_faint || "#5c5e66",
      "--kali-gutter-active": t.gutter_current || t.text_muted || "#c6c8d0",
      "--kali-current-line": t.current_line || editorBg,
      "--kali-scroll-thumb": t.scroll_thumb || border,
      "--kali-shadow": rgba("#000000", light ? 0.12 : 0.32),
      "--kali-error": t.error || "#df556b",
      "--kali-warning": t.warning || "#d8a54a",
      "--kali-success": t.success || "#36a37a"
    };
    Object.keys(vars).forEach(function (name) {
      if (vars[name]) root.style.setProperty(name, vars[name]);
    });
  }

  function defineTheme(tokens) {
    var t = tokens || {};
    var syntax = t.syntax || {};
    var syntaxKeys = {
      text: "Identifier",
      comment: "Comment",
      keyword: "Keyword",
      string: "String",
      number: "Number",
      type: "Keyword.Type",
      class: "Name.Class",
      function: "Name.Function",
      operator: "Operator",
      delimiter: "Punctuation"
    };
    var editorBg = t.editor_bg || t.bg || "#0f1115";
    var accent = t.accent || "#6c94f5";
    var border = t.border || "#24252b";
    var panel = t.surface || t.panel || "#17181c";
    var foreground = t.editor_fg || t.text || "#eaeaea";
    var light = isLight(editorBg);
    function fg(name) {
      var key = syntaxKeys[name] || name;
      return String(syntax[key] || syntax[name] || DEFAULT_SYNTAX[name] || foreground).replace("#", "");
    }
    applyCssTokens(t, editorBg, accent, panel, border);
    monaco.editor.defineTheme("kali-cursor", {
      base: light ? "vs" : "vs-dark",
      inherit: true,
      rules: [
        { token: "", foreground: String(foreground).replace("#", "") },
        { token: "comment", foreground: fg("comment"), fontStyle: "italic" },
        { token: "keyword", foreground: fg("keyword") },
        { token: "string", foreground: fg("string") },
        { token: "number", foreground: fg("number") },
        { token: "type", foreground: fg("type") },
        { token: "class", foreground: fg("class") },
        { token: "function", foreground: fg("function") },
        { token: "operator", foreground: fg("operator") },
        { token: "delimiter", foreground: fg("delimiter") }
      ],
      colors: {
        "editor.background": editorBg,
        "editor.foreground": foreground,
        "editor.lineHighlightBackground": t.current_line || editorBg,
        "editor.lineHighlightBorder": "rgba(0,0,0,0)",
        "editor.selectionBackground": rgba(accent, light ? 0.18 : 0.24),
        "editor.inactiveSelectionBackground": rgba(accent, 0.12),
        "editorCursor.foreground": accent,
        "editorLineNumber.foreground": t.gutter_fg || t.text_faint || "#5c5e66",
        "editorLineNumber.activeForeground": t.gutter_current || t.text_muted || "#c6c8d0",
        "editorGutter.background": t.gutter_bg || editorBg,
        "editorIndentGuide.background1": t.border_subtle || border,
        "editorIndentGuide.activeBackground1": t.border_strong || border,
        "editorBracketMatch.background": rgba(accent, 0.18),
        "editorBracketMatch.border": rgba(accent, 0.55),
        "editorWidget.background": panel,
        "editorWidget.border": border,
        "editorSuggestWidget.background": panel,
        "editorSuggestWidget.border": border,
        "editorHoverWidget.background": panel,
        "editorHoverWidget.border": border,
        "editorGroupHeader.tabsBackground": panel,
        "editor.findMatchBackground": rgba(accent, 0.32),
        "editor.findMatchHighlightBackground": rgba(accent, 0.16),
        "scrollbarSlider.background": rgba(t.scroll_thumb || border, 0.55),
        "scrollbarSlider.hoverBackground": rgba(t.scroll_thumb || border, 0.8),
        "minimap.background": editorBg,
        "focusBorder": rgba(accent, 0.55)
      }
    });
    monaco.editor.setTheme("kali-cursor");
  }

  function lspRequest(method, params) {
    return new Promise(function (resolve) {
      if (!state.bridge) {
        resolve({ ok: false, unsupported: true, error: "Bridge not ready" });
        return;
      }
      var id = String(++state.requestId);
      state.pending.set(id, resolve);
      try {
        state.bridge.lspRequest(id, JSON.stringify({ method: method, path: state.path, params: params || {} }));
      } catch (err) {
        state.pending.delete(id);
        resolve({ ok: false, unsupported: true, error: String(err) });
      }
      setTimeout(function () {
        if (state.pending.has(id)) {
          state.pending.delete(id);
          resolve({ ok: false, unsupported: false, error: "Language server request timed out" });
        }
      }, 12000);
    });
  }

  function handleLspResponse(id, payload) {
    var resolve = state.pending.get(String(id));
    if (!resolve) return;
    state.pending.delete(String(id));
    try {
      resolve(JSON.parse(payload));
    } catch (err) {
      resolve({ ok: false, unsupported: false, error: "Malformed LSP response" });
    }
  }

  function emitFullText() {
    if (!state.model || !state.bridge || state.suppressChange) return;
    var payload = {
      path: state.path,
      text: state.model.getValue(),
      version: state.model.getVersionId(),
      language: state.language
    };
    state.pendingChanges = [];
    state.changeBursts = 0;
    try { state.bridge.textChanged(JSON.stringify(payload)); } catch (err) { /* bridge closed */ }
  }

  function emitTextChanged() {
    if (!state.model || !state.bridge || state.suppressChange) return;
    // Typing sends only the edits that changed; Python applies them to its
    // cache. Every 25 bursts (or after a huge edit) a full snapshot resyncs
    // the document so the two sides can never drift apart.
    if (!state.pendingChanges.length || state.changeBursts >= 25 || state.pendingChanges.length > 400) {
      emitFullText();
      return;
    }
    var payload = {
      path: state.path,
      changes: state.pendingChanges,
      version: state.model.getVersionId(),
      language: state.language
    };
    state.pendingChanges = [];
    state.changeBursts += 1;
    try { state.bridge.textChanged(JSON.stringify(payload)); } catch (err) { /* bridge closed */ }
  }

  function queueChanges(changes) {
    if (state.suppressChange || !Array.isArray(changes)) return;
    for (var i = 0; i < changes.length; i++) {
      var change = changes[i];
      var range = change && change.range;
      if (!range) continue;
      state.pendingChanges.push({
        startLine: range.startLineNumber,
        startColumn: range.startColumn,
        endLine: range.endLineNumber,
        endColumn: range.endColumn,
        text: change.text || ""
      });
    }
    scheduleTextChanged();
  }

  function scheduleTextChanged() {
    if (state.suppressChange) return;
    clearTimeout(state.changeTimer);
    // Keystrokes coalesce into one sync; large buffers wait a little longer.
    var length = state.model ? state.model.getValueLength() : 0;
    var delay = length > 500000 ? 360 : length > 100000 ? 220 : 90;
    state.changeTimer = setTimeout(emitTextChanged, delay);
  }

  function emitCursor() {
    if (!state.editor || !state.bridge) return;
    var pos = state.editor.getPosition() || { lineNumber: 1, column: 1 };
    var sel = state.editor.getSelection() || new monaco.Selection(pos.lineNumber, pos.column, pos.lineNumber, pos.column);
    var selected = state.model && !sel.isEmpty() ? state.model.getValueInRange(sel) : "";
    state.cursor = { line: pos.lineNumber, column: pos.column };
    state.selection = {
      startLine: sel.startLineNumber,
      startColumn: sel.startColumn,
      endLine: sel.endLineNumber,
      endColumn: sel.endColumn,
      text: selected
    };
    try {
      state.bridge.cursorChanged(JSON.stringify({
        path: state.path,
        line: pos.lineNumber,
        column: pos.column,
        selection: state.selection
      }));
    } catch (err) { /* bridge closed */ }
  }

  function scheduleCursor() {
    clearTimeout(state.cursorTimer);
    state.cursorTimer = setTimeout(emitCursor, 30);
  }

  function emitAction(action, extra) {
    if (!state.bridge) return;
    var payload = { action: action, path: state.path, text: state.model ? state.model.getValue() : "" };
    if (extra) {
      Object.keys(extra).forEach(function (k) { payload[k] = extra[k]; });
    }
    try { state.bridge.contentAction(JSON.stringify(payload)); } catch (err) { /* closed */ }
  }

  function applyMarkers(diags) {
    if (!state.model) return;
    var markers = (diags || []).map(function (d, idx) {
      var startLine = Number(d.line || 1);
      var startColumn = Number(d.column || 1);
      var endLine = Number(d.endLine || startLine);
      var endColumn = Number(d.endColumn || (startColumn + 1));
      return {
        startLineNumber: startLine,
        startColumn: startColumn,
        endLineNumber: endLine,
        endColumn: endColumn,
        message: String(d.message || ""),
        severity: lspSeverityToMonaco(d.severity),
        source: String(d.source || "lsp"),
        code: d.code != null ? String(d.code) : undefined
      };
    });
    monaco.editor.setModelMarkers(state.model, "kali-lsp", markers);
  }

  function setDiagnosticsJs(payload) {
    var data = typeof payload === "string" ? JSON.parse(payload) : payload;
    var path = data.path || state.path;
    var diags = data.diagnostics || [];
    state.diagnostics.set(path, diags);
    if (path === state.path) applyMarkers(diags);
  }

  function registerLanguageProviders(langId) {
    if (!monaco.languages.typescript && (langId === "javascript" || langId === "typescript")) {
      // Built-in TypeScript services remain enabled; LSP errors are optional.
    }
    var already = registerLanguageProviders._registered = registerLanguageProviders._registered || new Set();
    if (already.has(langId)) return;
    already.add(langId);

    monaco.languages.registerCompletionItemProvider(langId, {
      triggerCharacters: [".", ":", "(", "\"", "'", "/", " ", "$"],
      provideCompletionItems: function (model, position) {
        return lspRequest("completion", {
          position: { line: position.lineNumber - 1, character: position.column - 1 }
        }).then(function (resp) {
          if (!resp || !resp.ok) return { suggestions: [] };
          var result = resp.result || {};
          var items = Array.isArray(result) ? result : (result.items || []);
          var word = model.getWordUntilPosition(position);
          var range = new monaco.Range(position.lineNumber, word.startColumn, position.lineNumber, word.endColumn);
          var suggestions = items.map(function (item) {
            var label = typeof item.label === "string" ? item.label : (item.label && item.label.label) || String(item.insertText || item.textEdit && item.textEdit.newText || "");
            var insert = item.insertText || (item.textEdit && item.textEdit.newText) || label;
            var documentation = item.documentation;
            if (documentation && typeof documentation === "object") documentation = documentation.value;
            return {
              label: label,
              kind: lspKindToMonaco(item.kind, monaco.languages.CompletionItemKind.Text),
              insertText: insert,
              detail: item.detail || "",
              documentation: documentation || "",
              sortText: item.sortText || "",
              filterText: item.filterText || label,
              preselect: !!item.preselect,
              range: range
            };
          });
          return { suggestions: suggestions, incomplete: !!result.isIncomplete };
        });
      }
    });

    monaco.languages.registerHoverProvider(langId, {
      provideHover: function (model, position) {
        return lspRequest("hover", {
          position: { line: position.lineNumber - 1, character: position.column - 1 }
        }).then(function (resp) {
          if (!resp || !resp.ok || !resp.result) return null;
          var contents = resp.result.contents;
          var values = [];
          if (typeof contents === "string") values = [contents];
          else if (Array.isArray(contents)) values = contents.map(function (c) { return typeof c === "string" ? c : (c.value || ""); });
          else if (contents && typeof contents === "object") {
            var cval = String(contents.value || "");
            values = [contents.language ? "```" + contents.language + "\n" + cval + "\n```" : cval];
          }
          return {
            contents: values.filter(Boolean).map(function (v) { return { value: String(v) }; }),
            range: resp.result.range ? lspRangeToMonaco(resp.result.range) : undefined
          };
        });
      }
    });

    monaco.languages.registerDefinitionProvider(langId, {
      provideDefinition: function (model, position) {
        return lspRequest("definition", {
          position: { line: position.lineNumber - 1, character: position.column - 1 }
        }).then(function (resp) {
          if (!resp || !resp.ok || !resp.result) return null;
          var items = Array.isArray(resp.result) ? resp.result : [resp.result];
          return items.map(function (loc) {
            var uri = loc.targetUri || loc.uri;
            var range = loc.targetSelectionRange || loc.targetRange || loc.range;
            return { uri: monaco.Uri.parse(uri), range: lspRangeToMonaco(range) };
          });
        });
      }
    });

    monaco.languages.registerReferenceProvider(langId, {
      provideReferences: function (model, position) {
        return lspRequest("references", {
          position: { line: position.lineNumber - 1, character: position.column - 1 }
        }).then(function (resp) {
          if (!resp || !resp.ok || !resp.result) return [];
          return (Array.isArray(resp.result) ? resp.result : []).map(function (loc) {
            return { uri: monaco.Uri.parse(loc.uri), range: lspRangeToMonaco(loc.range) };
          });
        });
      }
    });

    monaco.languages.registerRenameProvider(langId, {
      provideRenameEdits: function (model, position, newName) {
        return lspRequest("rename", {
          position: { line: position.lineNumber - 1, character: position.column - 1 },
          newName: newName
        }).then(function (resp) {
          if (!resp || !resp.ok || !resp.result) return null;
          var result = resp.result;
          var changes = result.changes || {};
          var currentUri = model.uri.toString();
          var edits = [];
          Object.keys(changes).forEach(function (uri) {
            var mapped = (changes[uri] || []).map(function (e) {
              return { resource: monaco.Uri.parse(uri), versionId: undefined, textEdit: { range: lspRangeToMonaco(e.range), text: e.newText || "" } };
            });
            if (monaco.Uri.parse(uri).toString() === currentUri) {
              edits = mapped;
            } else if (state.bridge) {
              try {
                state.bridge.applyEditsRequested(JSON.stringify({
                  uri: uri, path: uriToPath(uri),
                  edits: mapped.map(function (e) { return { range: e.textEdit.range, text: e.textEdit.text }; })
                }));
              } catch (err) { /* closed */ }
            }
          });
          return { edits: edits };
        });
      }
    });

    monaco.languages.registerDocumentSymbolProvider(langId, {
      provideDocumentSymbols: function () {
        return lspRequest("documentSymbol", {}).then(function (resp) {
          if (!resp || !resp.ok || !resp.result) return [];
          var items = Array.isArray(resp.result) ? resp.result : [];
          var convert = function (item) {
            var range = item.range ? lspRangeToMonaco(item.range) : lspRangeToMonaco(item.location && item.location.range);
            var selection = item.selectionRange ? lspRangeToMonaco(item.selectionRange) : range;
            return {
              name: String(item.name || ""),
              detail: item.detail || "",
              kind: symbolKindToMonaco(item.kind),
              tags: [],
              range: range,
              selectionRange: selection,
              children: (item.children || []).map(convert)
            };
          };
          return items.map(convert);
        });
      }
    });

    monaco.languages.registerDocumentFormattingEditProvider(langId, {
      provideDocumentFormattingEdits: function (model) {
        return lspRequest("formatting", {
          tabSize: model.getOptions().tabSize || 4,
          insertSpaces: model.getOptions().insertSpaces !== false
        }).then(function (resp) {
          if (!resp || !resp.ok || !resp.result) return [];
          return (Array.isArray(resp.result) ? resp.result : []).map(function (edit) {
            return { range: lspRangeToMonaco(edit.range), text: edit.newText || "" };
          });
        });
      }
    });

    monaco.languages.registerCodeActionProvider(langId, {
      provideCodeActions: function (model, range) {
        var markers = monaco.editor.getModelMarkers({ resource: model.uri });
        var diagnostics = markers.map(function (m) {
          return {
            range: monacoRangeToLsp(m),
            severity: m.severity === monaco.MarkerSeverity.Error ? 1 : m.severity === monaco.MarkerSeverity.Warning ? 2 : 3,
            message: m.message,
            source: m.source
          };
        });
        return lspRequest("codeAction", {
          position: { line: range.startLineNumber - 1, character: range.startColumn - 1 },
          diagnostics: diagnostics
        }).then(function (resp) {
          if (!resp || !resp.ok || !resp.result) return { actions: [], dispose: function () {} };
          var actions = [];
          (Array.isArray(resp.result) ? resp.result : []).forEach(function (item) {
            if (!item.title) return;
            var edit = null;
            if (item.edit && item.edit.changes) {
              var currentUri = model.uri.toString();
              var list = [];
              Object.keys(item.edit.changes).forEach(function (uri) {
                if (monaco.Uri.parse(uri).toString() === currentUri) {
                  list = (item.edit.changes[uri] || []).map(function (e) {
                    return { range: lspRangeToMonaco(e.range), text: e.newText || "" };
                  });
                }
              });
              edit = { edits: list };
            }
            if (!edit) return;
            actions.push({
              title: item.title,
              kind: item.kind || "quickfix",
              edit: edit
            });
          });
          return { actions: actions, dispose: function () {} };
        });
      }
    });
  }

  function createEditor() {
    var host = document.getElementById("editor");
    state.editor = monaco.editor.create(host, {
      value: "",
      language: "plaintext",
      theme: "kali-cursor",
      automaticLayout: true,
      fontFamily: '"JetBrains Mono", "Cascadia Code", Consolas, monospace',
      fontSize: 13,
      lineHeight: 20,
      fontLigatures: false,
      lineNumbers: "on",
      lineNumbersMinChars: 4,
      minimap: { enabled: true, renderCharacters: false, maxColumn: 100, scale: 1 },
      folding: true,
      showFoldingControls: "mouseover",
      matchBrackets: "always",
      bracketPairColorization: { enabled: true, independentColorPoolPerBracketType: true },
      guides: { bracketPairs: true, indentation: true },
      autoIndent: "full",
      formatOnPaste: true,
      formatOnType: true,
      tabSize: 4,
      insertSpaces: true,
      detectIndentation: true,
      trimAutoWhitespace: true,
      wordWrap: "off",
      multiCursorModifier: "ctrlCmd",
      multiCursorPaste: "full",
      selectionHighlight: true,
      occurrencesHighlight: "singleFile",
      renderWhitespace: "selection",
      renderLineHighlight: "all",
      smoothScrolling: true,
      cursorBlinking: "smooth",
      cursorSmoothCaretAnimation: "on",
      scrollBeyondLastLine: false,
      padding: { top: 8, bottom: 12 },
      fixedOverflowWidgets: true,
      quickSuggestions: { other: true, comments: false, strings: false },
      suggestOnTriggerCharacters: true,
      acceptSuggestionOnEnter: "on",
      snippetSuggestions: "inline",
      breadcrumbs: { enabled: true, showFiles: true, showSymbols: true },
      stickyScroll: { enabled: true, maxLineCount: 3 },
      overviewRulerBorder: false,
      scrollbar: { verticalScrollbarSize: 10, horizontalScrollbarSize: 10, useShadows: false },
      contextmenu: true,
      mouseWheelZoom: true,
      links: true,
      colorDecorators: true,
      unicodeHighlight: { ambiguousCharacters: false },
      renderFinalNewline: "on",
      accessibilitySupport: "auto"
    });

    state.model = state.editor.getModel();
    state.editor.onDidChangeModelContent(function (event) { queueChanges(event.changes); });
    state.editor.onDidChangeCursorSelection(function () { scheduleCursor(); });
    state.editor.onDidBlurEditorText(function () { /* keep focus style subtle */ });

    state.editor.addAction({
      id: "kali.save",
      label: "KALI: Save File",
      keybindings: [monaco.KeyMod.CtrlCmd | monaco.KeyCode.KeyS],
      contextMenuGroupId: "navigation",
      run: function () { emitAction("save"); }
    });
    state.editor.addAction({
      id: "kali.saveAs",
      label: "KALI: Save File As…",
      keybindings: [monaco.KeyMod.CtrlCmd | monaco.KeyMod.Shift | monaco.KeyCode.KeyS],
      contextMenuGroupId: "navigation",
      run: function () { emitAction("saveAs"); }
    });
    state.editor.addAction({
      id: "kali.inlineEdit",
      label: "KALI: Edit Selection with AI…",
      keybindings: [monaco.KeyMod.CtrlCmd | monaco.KeyCode.KeyK],
      contextMenuGroupId: "kali",
      run: function () { emitAction("inlineEdit"); }
    });
    state.editor.addAction({
      id: "kali.explain",
      label: "KALI: Explain Selection",
      contextMenuGroupId: "kali",
      run: function () { emitAction("explain"); }
    });
    state.editor.addAction({
      id: "kali.format",
      label: "KALI: Format Document",
      keybindings: [monaco.KeyMod.Shift | monaco.KeyMod.Alt | monaco.KeyCode.KeyF],
      contextMenuGroupId: "kali",
      run: function () {
        var action = state.editor.getAction("editor.action.formatDocument");
        if (action) action.run();
      }
    });
    state.editor.addAction({
      id: "kali.find",
      label: "KALI: Find in File",
      keybindings: [monaco.KeyMod.CtrlCmd | monaco.KeyCode.KeyF],
      run: function () {
        var action = state.editor.getAction("actions.find");
        if (action) action.run();
      }
    });
    state.editor.addAction({
      id: "kali.goToLine",
      label: "KALI: Go to Line…",
      keybindings: [monaco.KeyMod.CtrlCmd | monaco.KeyCode.KeyG],
      run: function () {
        var action = state.editor.getAction("editor.action.gotoLine");
        if (action) action.run();
      }
    });
    state.editor.addAction({
      id: "kali.rename",
      label: "KALI: Rename Symbol",
      keybindings: [monaco.KeyCode.F2],
      run: function () {
        var action = state.editor.getAction("editor.action.rename");
        if (action) action.run();
      }
    });
    state.editor.addAction({
      id: "kali.definition",
      label: "KALI: Go to Definition",
      keybindings: [monaco.KeyCode.F12],
      run: function () {
        var action = state.editor.getAction("editor.action.revealDefinition");
        if (action) action.run();
      }
    });
    state.editor.addAction({
      id: "kali.hover",
      label: "KALI: Show Hover",
      run: function () {
        var action = state.editor.getAction("editor.action.showHover");
        if (action) action.run();
      }
    });
  }

  function loadFile(payload) {
    var data = typeof payload === "string" ? JSON.parse(payload) : (payload || {});
    if (!state.editor) createEditor();
    clearTimeout(state.changeTimer);
    state.pendingChanges = [];
    state.changeBursts = 0;
    state.suppressChange = true;
    try {
      var language = data.language || "plaintext";
      state.path = data.path || "";
      state.language = language;
      var oldModel = state.model;
      if (!oldModel || oldModel.isDisposed()) {
        state.model = monaco.editor.createModel(String(data.text || ""), language, pathToUri(state.path || "untitled"));
      } else {
        if (oldModel.getLanguageId() !== language) monaco.editor.setModelLanguage(oldModel, language);
        oldModel.setValue(String(data.text || ""));
      }
      state.editor.setModel(state.model);
      state.editor.updateOptions({ readOnly: !!data.readOnly });
      registerLanguageProviders(language);
      monaco.editor.setModelMarkers(state.model, "kali-lsp", []);
      applyMarkers(state.diagnostics.get(state.path) || []);
      state.editor.setScrollPosition({ scrollTop: 0, scrollLeft: 0 });
      state.editor.setPosition({ lineNumber: 1, column: 1 });
      state.editor.focus();
    } finally {
      state.suppressChange = false;
    }
    hideLoading();
    setStatus("");
  }

  function getSelectionInfo() {
    if (!state.editor || !state.model) return state.selection;
    var sel = state.editor.getSelection();
    if (!sel) return state.selection;
    return {
      startLine: sel.startLineNumber,
      startColumn: sel.startColumn,
      endLine: sel.endLineNumber,
      endColumn: sel.endColumn,
      text: sel.isEmpty() ? "" : state.model.getValueInRange(sel)
    };
  }

  function applyEdits(payload) {
    var data = typeof payload === "string" ? JSON.parse(payload) : (payload || {});
    if (!state.editor) return 0;
    var edits = (data.edits || []).map(runtimeEditToMonaco);
    if (!edits.length) return 0;
    state.suppressChange = true;
    try {
      state.editor.pushUndoStop();
      state.editor.executeEdits("kali-ai", edits, edits.map(function (e) { return e.range; }));
      state.editor.pushUndoStop();
    } finally {
      state.suppressChange = false;
    }
    emitFullText();
    return edits.length;
  }

  function previewEdits(payload) {
    var data = typeof payload === "string" ? JSON.parse(payload) : (payload || {});
    rejectPreview();
    if (!state.editor) return 0;
    var edits = (data.edits || []).map(runtimeEditToMonaco);
    state.previewEdits = data.edits || [];
    if (!edits.length) return 0;
    var decorations = edits.map(function (edit) {
      return {
        range: edit.range,
        options: {
          className: "kali-preview-range",
          hoverMessage: { value: "Pending KALI AI edit — accept or reject" },
          overviewRuler: {
            color: "#4fd18b",
            position: monaco.editor.OverviewRulerLane.Right
          }
        }
      };
    });
    state.previewDecorations = state.editor.deltaDecorations([], decorations);
    if (edits[0]) {
      state.editor.revealRangeInCenter(edits[0].range);
    }
    return edits.length;
  }

  function rejectPreview() {
    if (state.editor && state.previewDecorations.length) {
      state.editor.deltaDecorations(state.previewDecorations, []);
    }
    state.previewDecorations = [];
    state.previewEdits = [];
  }

  function acceptPreview() {
    var edits = state.previewEdits.slice();
    rejectPreview();
    if (!state.editor || !edits.length) return 0;
    return applyEdits({ edits: edits });
  }

  function setGhostText(payload) {
    clearGhostText();
    if (!state.editor || !state.model) return;
    var data = typeof payload === "string" ? JSON.parse(payload) : payload;
    var text = data && typeof data === "object" ? (data.text || "") : String(data || "");
    if (!text) return;
    state.ghostText = text;
    var pos = state.editor.getPosition() || { lineNumber: 1, column: 1 };
    var range = new monaco.Range(pos.lineNumber, pos.column, pos.lineNumber, pos.column);
    state.ghostDecorations = state.editor.deltaDecorations([], [{
      range: range,
      options: {
        after: { content: text, inlineClassName: "kali-ghost-text" },
        stickiness: monaco.editor.TrackedRangeStickiness.NeverGrowsWhenTypingAtEdges
      }
    }]);
  }

  function clearGhostText() {
    if (state.editor && state.ghostDecorations.length) {
      state.editor.deltaDecorations(state.ghostDecorations, []);
    }
    state.ghostDecorations = [];
    state.ghostText = "";
  }

  function acceptGhostText() {
    var text = state.ghostText;
    clearGhostText();
    if (!text || !state.editor) return "";
    var pos = state.editor.getPosition();
    if (!pos) return "";
    var range = new monaco.Range(pos.lineNumber, pos.column, pos.lineNumber, pos.column);
    applyEdits({ edits: [{ startLine: range.startLineNumber, startColumn: range.startColumn, endLine: range.endLineNumber, endColumn: range.endColumn, text: text }] });
    return text;
  }

  function setDiagnostics(payload) {
    try { setDiagnosticsJs(payload); } catch (err) { /* ignore malformed payload */ }
  }

  function setOptions(opts) {
    if (!state.editor) return;
    var o = typeof opts === "string" ? JSON.parse(opts) : (opts || {});
    var update = {};
    if (o.fontFamily) update.fontFamily = o.fontFamily;
    if (o.fontSize) update.fontSize = Number(o.fontSize) || 13;
    if (o.tabSize) update.tabSize = Number(o.tabSize) || 4;
    if (typeof o.wordWrap === "boolean") update.wordWrap = o.wordWrap ? "on" : "off";
    if (typeof o.minimap === "boolean") update.minimap = { enabled: o.minimap };
    if (Object.keys(update).length) state.editor.updateOptions(update);
  }

  function setTheme(tokens) {
    try { defineTheme(typeof tokens === "string" ? JSON.parse(tokens) : tokens); } catch (err) { /* keep default */ }
  }

  function getSurrounding(payload) {
    var data = typeof payload === "string" ? JSON.parse(payload) : (payload || {});
    if (!state.model) return "";
    var before = Math.max(0, Number(data.before || 10));
    var after = Math.max(0, Number(data.after || 10));
    var line = Number(data.line || state.cursor.line || 1);
    var total = state.model.getLineCount();
    var start = Math.max(1, line - before);
    var end = Math.min(total, line + after);
    var out = [];
    for (var i = start; i <= end; i++) out.push(state.model.getLineContent(i));
    return out.join("\n");
  }

  function gotoLine(payload) {
    var data = typeof payload === "string" ? JSON.parse(payload) : (payload || {});
    if (!state.editor) return;
    var line = Math.max(1, Number(data.line || 1));
    var col = Math.max(1, Number(data.column || 1));
    state.editor.revealLineInCenter(line);
    state.editor.setPosition({ lineNumber: line, column: col });
    state.editor.focus();
  }

  function runAction(payload) {
    var data = typeof payload === "string" ? JSON.parse(payload) : (payload || {});
    if (!state.editor) return;
    var actionId = data.action || "";
    var action = state.editor.getAction(actionId);
    if (action) action.run();
  }

  function focus() {
    if (state.editor) state.editor.focus();
  }

  function resize() {
    if (state.editor) state.editor.layout();
  }

  function dispose() {
    clearGhostText();
    rejectPreview();
    try {
      if (state.editor) state.editor.dispose();
      if (state.model && !state.model.isDisposed()) state.model.dispose();
    } catch (err) { /* already disposed */ }
    state.editor = null;
    state.model = null;
  }

  window.kaliEditor = {
    loadFile: loadFile,
    setValue: function (payload) {
      var data = typeof payload === "string" ? JSON.parse(payload) : payload;
      if (!state.model) return;
      state.suppressChange = true;
      try { state.model.setValue(String((data && data.text) || "")); } finally { state.suppressChange = false; }
      emitFullText();
    },
    getValue: function () { return state.model ? state.model.getValue() : ""; },
    focus: focus,
    resize: resize,
    gotoLine: gotoLine,
    applyEdits: applyEdits,
    previewEdits: previewEdits,
    acceptPreview: acceptPreview,
    rejectPreview: rejectPreview,
    setGhostText: setGhostText,
    clearGhostText: clearGhostText,
    acceptGhostText: acceptGhostText,
    setDiagnostics: setDiagnostics,
    setOptions: setOptions,
    setTheme: setTheme,
    getSelection: getSelectionInfo,
    getSurrounding: getSurrounding,
    runAction: runAction,
    dispose: dispose,
    handleLspResponse: handleLspResponse,
    applyDiagnosticsSignal: setDiagnosticsJs
  };

  function bootstrap() {
    var bridgePromise = new Promise(function (resolve) {
      if (typeof QWebChannel === "undefined" || typeof qt === "undefined" || !qt.webChannelTransport) {
        resolve(null);
        return;
      }
      new QWebChannel(qt.webChannelTransport, function (channel) {
        var bridge = channel.objects.kaliBridge;
        state.bridge = bridge;
        if (bridge) {
          bridge.lspResponse.connect(handleLspResponse);
          bridge.diagnosticsUpdated.connect(function (path, payload) {
            try { setDiagnosticsJs({ path: path, diagnostics: JSON.parse(payload) }); } catch (err) { /* ignore */ }
          });
        }
        resolve(bridge);
      });
    });

    var monacoPromise = new Promise(function (resolve, reject) {
      if (typeof require === "undefined") { reject(new Error("Monaco loader missing")); return; }
      require.config({ paths: { vs: "vs" } });
      require(["vs/editor/editor.main"], function () { resolve(true); }, reject);
    });

    Promise.all([bridgePromise, monacoPromise]).then(function () {
      createEditor();
      hideLoading();
      state.initialized = true;
      if (state.bridge && state.bridge.ready) state.bridge.ready();
    }).catch(function (err) {
      var loading = document.getElementById("loading");
      if (loading) {
        var text = loading.querySelector(".loading-text");
        if (text) text.textContent = "Editor failed to load: " + String(err && err.message || err);
      }
      if (state.bridge && state.bridge.editorFailed) {
        try { state.bridge.editorFailed(JSON.stringify({ message: String(err && err.message || err) })); } catch (e) { /* closed */ }
      }
    });
  }

  window.addEventListener("resize", resize);
  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape") clearGhostText();
    if (
      event.key === "Tab" &&
      state.ghostText &&
      !event.shiftKey && !event.ctrlKey && !event.altKey && !event.metaKey
    ) {
      event.preventDefault();
      event.stopPropagation();
      acceptGhostText();
    }
  }, true);

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bootstrap);
  } else {
    bootstrap();
  }
})();
