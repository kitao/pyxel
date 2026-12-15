const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");

const { loadArrowFunction, loadNamedFunction } = require("./source-loader");

const source = fs.readFileSync(
  path.join(__dirname, "..", "code-maker", "index.html"),
  "utf8",
);
const sharedSource = fs.readFileSync(
  path.join(__dirname, "..", "shared.js"),
  "utf8",
);
const findProjectFolder = loadNamedFunction(source, "findProjectFolder", {});

test("Gist loading selects a unique project by its archive contents", async () => {
  const game = {
    filename: "my-game.txt",
    content: "UE",
    truncated: true,
    raw_url: "raw",
  };
  const notes = { filename: "README.md", content: "# Notes", truncated: true };
  const other = { filename: "other.zip", content: "UEsDb3RoZXI=" };
  let files = [notes, other, game];
  const loaded = [];
  const context = {
    findProjectFolder,
    window: {},
    fetch: async (url) => {
      if (url === "raw") return { ok: true, text: async () => "UEsDZ2FtZQ==" };
      assert.match(url, /^https:\/\/api\.github\.com\/gists\//);
      return { ok: true, json: async () => ({ files }) };
    },
    base64ToUint8: (text) => Buffer.from(text, "base64"),
    JSZip: {
      loadAsync: async (bytes) => ({
        files: bytes.toString().endsWith("game")
          ? { "folder/main.py": {}, "folder/my_resource.pyxres": {} }
          : { "folder/main.py": {} },
      }),
    },
    loadProjectArchive: (_zip, name) => loaded.push(name),
    updateShareUrl() {},
  };
  const load = loadNamedFunction(source, "loadFromGist", context);
  const id = "0123456789abcdef0123";

  await load(id);
  assert.deepEqual(loaded, ["my-game"]);
  files = [other, notes];
  await assert.rejects(load(id), /No Code Maker project/);
  files = [game, { ...game, filename: "second.txt" }];
  await assert.rejects(load(id), /Multiple Code Maker projects/);
  assert.deepEqual(loaded, ["my-game"]);
});

test("Code Maker exports each edited file once and keeps nested files", async () => {
  const archive = new Map();
  const build = loadNamedFunction(source, "buildArchiveBlob", {
    JSZip: class {
      file(path, value) {
        assert.ok(!archive.has(path), path);
        archive.set(path, value);
      }
      generateAsync() {
        return archive;
      }
    },
    window: {
      _project: {
        name: "game",
        code: "print(1)",
        resource: "AQI=",
        files: {
          "main.py": "old",
          "my_resource.pyxres": "old",
          ".pyxapp_startup_script": "old",
          "lib/main.py": "Aw==",
        },
      },
    },
    sanitizeProjectName: (name) => name,
    base64ToUint8: (value) => Buffer.from(value, "base64"),
  });

  const files = await build();
  assert.equal(files.get("game/main.py"), "print(1)");
  assert.equal(files.get("game/.pyxapp_startup_script"), "main.py");
  assert.deepEqual(files.get("game/my_resource.pyxres"), Buffer.from([1, 2]));
  assert.deepEqual(files.get("game/lib/main.py"), Buffer.from([3]));
});

test("Code Maker imports only the folder containing both project files", async () => {
  const files = {
    "project/main.py": { async: async () => new Uint8Array() },
    "project/my_resource.pyxres": {
      async: async () => new Uint8Array([1, 2, 3]),
    },
    "project/assets/map.dat": { async: async () => new Uint8Array([4]) },
    "examples/main.py": { async: () => assert.fail("unrelated file read") },
  };
  const displayed = [];
  const window = {
    _projectLoad: 1,
    _project: {},
    _codeEditor: { setValue: (code) => displayed.push(code) },
  };
  const loadProject = loadNamedFunction(source, "loadProjectArchive", {
    findProjectFolder,
    TextDecoder,
    decodePythonSource: loadNamedFunction(source, "decodePythonSource", {
      TextDecoder,
      window,
    }),
    window,
    uint8ToBase64: (bytes) => Buffer.from(bytes).toString("base64"),
    base64ToUint8: (value) => Buffer.from(value, "base64"),
    sanitizeProjectName: (name) => name,
    resetRuntimeScreen() {},
    resetResourceEditor() {},
  });

  await loadProject({ files }, "project", window._projectLoad);
  assert.equal(window._project.code, "");
  assert.deepEqual(displayed, [""]);
  assert.deepEqual(Object.keys(window._project.files).sort(), [
    "assets/map.dat",
    "main.py",
    "my_resource.pyxres",
  ]);

  files["examples/my_resource.pyxres"] = files["project/my_resource.pyxres"];
  await assert.rejects(
    loadProject({ files }, "project", window._projectLoad),
    /Multiple Code Maker projects/,
  );
  delete files["examples/my_resource.pyxres"];

  delete files["project/main.py"];
  await assert.rejects(loadProject({ files }, "project", window._projectLoad), {
    message: "Missing main.py or my_resource.pyxres in the same project folder",
  });
});

test("UTF-8 source loads without starting a Python runtime", async () => {
  const decode = loadNamedFunction(source, "decodePythonSource", {
    TextDecoder,
  });
  for (const code of [
    "",
    "# 日本語\nvalue = '日本語'\n",
    "\n\n# coding: cp932\n",
  ]) {
    assert.equal(await decode(new TextEncoder().encode(code), 1), code);
    assert.equal(
      await decode(new TextEncoder().encode(`\ufeff${code}`), 1),
      code,
    );
  }
});

test("source decoding waits for editor reset and releases Python globals", async () => {
  let finishReset;
  let unlocked = 0;
  let destroyed = 0;
  let fail = false;
  const bytes = new Uint8Array([0xe9]);
  const globals = { destroy: () => destroyed++ };
  const window = { _projectLoad: 1 };
  const context = {
    initialized: false,
    resetPromise: new Promise((resolve) => (finishReset = resolve)),
    resolveInput() {
      unlocked++;
      this.initialized = true;
    },
    pyodide: {
      toPy(value) {
        assert.equal(value.source, bytes);
        return globals;
      },
      runPython(_code, options) {
        assert.equal(options.globals, globals);
        if (fail) throw new Error("bad encoding");
        return "decoded";
      },
    },
  };
  const decode = loadNamedFunction(source, "decodePythonSource", {
    TextDecoder,
    window,
    resourceEditor: { contentWindow: { pyxelContext: context } },
  });

  const pending = decode(bytes, 1);
  assert.equal(unlocked, 0);
  context.resetPromise = null;
  finishReset();
  assert.equal(await pending, "decoded");
  assert.equal(unlocked, 1);
  assert.equal(destroyed, 1);

  fail = true;
  await assert.rejects(decode(bytes, 1), /bad encoding/);
  assert.equal(destroyed, 2);
  context.hasFatalError = true;
  await assert.rejects(decode(bytes, 1), /The Python runtime is unavailable/);
});

test("source decoding stops waiting when a newer project replaces it", async () => {
  let finishReset;
  const window = { _projectLoad: 1 };
  const context = {
    resetPromise: new Promise((resolve) => (finishReset = resolve)),
    resolveInput: () =>
      assert.fail("a superseded load must not start the editor"),
  };
  const decode = loadNamedFunction(source, "decodePythonSource", {
    TextDecoder,
    window,
    resourceEditor: { contentWindow: { pyxelContext: context } },
  });
  const pending = decode(new Uint8Array([0xff]), 1);
  window._projectLoad = 2;
  context.resetPromise = null;
  finishReset();
  assert.equal(await pending, null);
});

test("a failed main.py decode leaves the previous project and editor intact", async () => {
  const previous = { name: "old", code: "old", files: {}, resource: "old" };
  const window = {
    _projectLoad: 1,
    _project: previous,
    _codeEditor: { setValue: () => assert.fail("editor must remain intact") },
  };
  const entry = { async: async () => new Uint8Array([0xff]) };
  const files = { "app/main.py": entry, "app/my_resource.pyxres": entry };
  const load = loadNamedFunction(source, "loadProjectArchive", {
    findProjectFolder,
    window,
    uint8ToBase64: (bytes) => Buffer.from(bytes).toString("base64"),
    base64ToUint8: (value) => Buffer.from(value, "base64"),
    decodePythonSource: async () => {
      throw new Error("bad encoding");
    },
    resetRuntimeScreen: () => assert.fail("runtime must remain intact"),
    resetResourceEditor: () =>
      assert.fail("resource editor must remain intact"),
  });

  await assert.rejects(
    load({ files }, "new", window._projectLoad),
    /bad encoding/,
  );
  assert.equal(window._project, previous);
  assert.equal(previous.name, "old");
  assert.equal(previous.code, "old");
});

test("Code Maker share URLs replace existing queries and fragments", () => {
  for (const suffix of ["#editor", "?gist=old#editor"]) {
    const urls = [];
    const updateShareUrl = loadNamedFunction(source, "updateShareUrl", {
      URL,
      location: { href: `https://example.test/code-maker/${suffix}` },
      history: {
        replaceState: (_state, _title, url) => urls.push(String(url)),
      },
    });
    updateShareUrl("github", "kitao/pyxel", "feature/demo");
    updateShareUrl();
    assert.deepEqual(urls, [
      "https://example.test/code-maker/?github=kitao/pyxel&ref=feature%2Fdemo",
      "https://example.test/code-maker/",
    ]);
  }
});

function createDropTarget() {
  const listeners = [];
  return {
    addEventListener(type, handler, options) {
      listeners.push({ type, handler, capture: options?.capture });
    },
    load() {
      for (const listener of listeners.filter((item) => item.type === "load")) {
        listener.handler();
      }
    },
    async drop(file) {
      const event = {
        dataTransfer: { files: [file] },
        prevented: false,
        stopped: false,
        preventDefault() {
          this.prevented = true;
        },
        stopPropagation() {
          this.stopped = true;
        },
      };
      for (const listener of listeners.filter((item) => item.type === "drop")) {
        await listener.handler(event);
        if (event.stopped) {
          assert.equal(listener.capture, true);
        }
      }
      return event;
    },
  };
}

for (const [surface, codeExtension, resourceExtension] of [
  ["page", "py", "pyxres"],
  ["runtime", "py", "pyxres"],
  ["resource", "py", "pyxres"],
  ["page", "PY", "PYXRES"],
  ["runtime", "PY", "PYXRES"],
  ["resource", "PY", "PYXRES"],
  ["page", "Py", "PyXrEs"],
  ["runtime", "Py", "PyXrEs"],
  ["resource", "Py", "PyXrEs"],
]) {
  test(`Code Maker routes .${codeExtension}/.${resourceExtension} files in the ${surface}`, async () => {
    const targets = Object.fromEntries(
      ["page", "runtime", "resource", "code"].map((name) => [
        name,
        createDropTarget(),
      ]),
    );
    const selectedTabs = [];
    targets.page.getElementById = (id) => ({
      click: () => selectedTabs.push(id),
    });
    const displayed = [];
    const resources = [];
    const timers = [];
    let unlocked = false;
    const runtimeScreen = {
      ...createDropTarget(),
      contentWindow: { document: targets.runtime },
    };
    const resourceEditor = {
      ...createDropTarget(),
      contentWindow: {
        document: targets.resource,
        pyxelContext: {
          initialized: false,
          resolveInput() {
            unlocked = true;
          },
        },
        dropFileToPyxel: (name, data) => resources.push({ name, data }),
      },
    };
    const window = {
      _project: { code: "old", resource: "old resource", files: {} },
      _codeEditor: { setValue: (code) => displayed.push(code) },
    };
    const tokenizer = {
      getLineTokens(line) {
        const tokens = [];
        for (const [value] of line.matchAll(
          /#[^\n]*|[ru]?(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')|\w+|\s+|./gi,
        )) {
          let type = "text";
          if (value === "(") type = "paren.lparen";
          else if (value === ")") type = "paren.rparen";
          else if (value === "load")
            type = line.startsWith("def ")
              ? "entity.name.function"
              : "identifier";
          else if (value.startsWith("#")) type = "comment";
          else if (/^[ru]?["']/i.test(value)) type = "string";
          tokens.push({ type, value });
        }
        return { tokens, state: "start" };
      },
    };
    window._codeEditor.session = {
      getMode: () => ({ getTokenizer: () => tokenizer }),
    };
    const setupFileDrop = loadNamedFunction(source, "setupFileDrop", {
      adaptDroppedResources: loadNamedFunction(
        source,
        "adaptDroppedResources",
        {
          pythonModeReady: Promise.resolve(),
          window,
        },
      ),
      document: targets.page,
      runtimeScreen,
      resourceEditor,
      waitForPyxelReady: loadArrowFunction(sharedSource, "waitForPyxelReady", {
        setTimeout: (callback) => timers.push(callback),
      }),
      window,
      TextEncoder,
      decodePythonSource: loadNamedFunction(source, "decodePythonSource", {
        TextDecoder,
        window,
        resourceEditor,
      }),
      uint8ToBase64: (bytes) => Buffer.from(bytes).toString("base64"),
    });
    setupFileDrop();

    const code = [
      '# pyxel.load("guide.pyxres")',
      "help_text = 'Use load(\"map.pyxres\") here'",
      `pyxel.load("assets/test.${resourceExtension}")`,
      `pyxel.load("assets/pilot's map.pyxres")`,
      String.raw`pyxel.load('assets/pilot\'s map.pyxres')`,
      String.raw`pyxel.load("assets/a\"b.pyxres")`,
      `pyxel.load('assets/a"b.pyxres')`,
      `pyxel.load("note" + "other.pyxres")`,
      "pyxel.load( 'assets/other.pyxres', exclude_images=True)",
      'pyxel.load (\n    "assets/third.pyxres",\n    exclude_sounds=True,\n)',
      'pyxel.load(\n    # game data\n    filename=r"assets/level.pyxres")',
      'pyxel.load(exclude_images=True, filename="assets/level.pyxres")',
      'pyxel.load("prefix.pyxres" + suffix)',
      'def load(filename="guide.pyxres"): pass',
      'reader = pyxel.load\n("example.pyxres", "notes.txt")',
      'print("hello")',
      "pyxel.load(resource_path)",
      'pyxel.unload("assets/test.pyxres")',
      'pyxel.LOAD("assets/test.PYXRES")',
      'pyxel.load("assets/image.PNG")',
    ].join("\n");
    const expected = [
      '# pyxel.load("guide.pyxres")',
      "help_text = 'Use load(\"map.pyxres\") here'",
      'pyxel.load("my_resource.pyxres")',
      'pyxel.load("my_resource.pyxres")',
      "pyxel.load('my_resource.pyxres')",
      'pyxel.load("my_resource.pyxres")',
      "pyxel.load('my_resource.pyxres')",
      `pyxel.load("note" + "other.pyxres")`,
      "pyxel.load( 'my_resource.pyxres', exclude_images=True)",
      'pyxel.load (\n    "my_resource.pyxres",\n    exclude_sounds=True,\n)',
      'pyxel.load(\n    # game data\n    filename=r"my_resource.pyxres")',
      'pyxel.load(exclude_images=True, filename="my_resource.pyxres")',
      'pyxel.load("prefix.pyxres" + suffix)',
      'def load(filename="guide.pyxres"): pass',
      'reader = pyxel.load\n("example.pyxres", "notes.txt")',
      'print("hello")',
      "pyxel.load(resource_path)",
      'pyxel.unload("assets/test.pyxres")',
      'pyxel.LOAD("assets/test.PYXRES")',
      'pyxel.load("assets/image.PNG")',
    ].join("\n");

    const codeEvent = await targets[surface].drop({
      name: `example.${codeExtension}`,
      arrayBuffer: async () => new TextEncoder().encode(code).buffer,
    });
    assert.deepEqual(displayed, [expected]);
    assert.equal(window._project.code, expected);
    assert.equal(
      Buffer.from(window._project.files["main.py"], "base64").toString(),
      expected,
    );
    assert.equal(codeEvent.prevented && codeEvent.stopped, true);
    assert.deepEqual(selectedTabs, ["code-tab-button"]);

    const data = new Uint8Array([1, 2, 3]).buffer;
    const resourceEvent = await targets[surface].drop({
      name: `assets.${resourceExtension}`,
      arrayBuffer: async () => data,
    });
    assert.equal(unlocked, true);
    assert.deepEqual(resources, []);

    resourceEditor.contentWindow.pyxelContext.initialized = true;
    timers.shift()();
    assert.deepEqual(resources, [
      { name: `assets.${resourceExtension}`, data },
    ]);
    assert.deepEqual(selectedTabs, ["code-tab-button", "resource-tab-button"]);
    assert.equal(window._project.resource, "old resource");
    assert.equal(resourceEvent.prevented && resourceEvent.stopped, true);

    // Other file types still reach the embedded application's own drop handler.
    const otherEvent = await targets[surface].drop({ name: "image.png" });
    assert.equal(otherEvent.stopped, false);
    assert.equal(resources.length, 1);
    assert.deepEqual(displayed, [expected]);

    if (surface !== "page") {
      const frame = surface === "runtime" ? runtimeScreen : resourceEditor;
      frame.contentWindow.document = createDropTarget();
      frame.load();
      await frame.contentWindow.document.drop({
        name: "replacement.py",
        arrayBuffer: async () =>
          new TextEncoder().encode("print('after reset')").buffer,
      });
      assert.equal(window._project.code, "print('after reset')");
    }
  });
}

for (const phase of ["file read", "runtime startup"]) {
  test(`Code Maker discards a resource drop superseded during ${phase}`, async () => {
    const page = createDropTarget();
    const effects = [];
    const timers = [];
    page.getElementById = (id) => ({ click: () => effects.push(id) });
    const runtimeScreen = {
      ...createDropTarget(),
      contentWindow: { document: createDropTarget() },
    };
    const resourceEditor = {
      ...createDropTarget(),
      contentWindow: {
        document: createDropTarget(),
        pyxelContext: { initialized: false, resolveInput() {} },
      },
    };
    const window = { _projectLoad: Symbol() };
    loadNamedFunction(source, "setupFileDrop", {
      document: page,
      runtimeScreen,
      resourceEditor,
      window,
      waitForPyxelReady: loadArrowFunction(sharedSource, "waitForPyxelReady", {
        setTimeout: (callback) => timers.push(callback),
      }),
    })();

    let finishRead;
    const data = new Uint8Array([1, 2, 3]).buffer;
    const pending = page.drop({
      name: "old.pyxres",
      arrayBuffer: () => new Promise((resolve) => (finishRead = resolve)),
    });
    if (phase === "runtime startup") {
      finishRead(data);
      await pending;
      assert.equal(timers.length, 1);
    }

    window._projectLoad = Symbol();
    resourceEditor.contentWindow = {
      document: createDropTarget(),
      pyxelContext: {
        initialized: false,
        resolveInput: () => effects.push("unlock"),
      },
      dropFileToPyxel: () => effects.push("drop"),
    };
    if (phase === "file read") {
      finishRead(data);
      await pending;
    } else {
      timers.shift()();
    }
    assert.deepEqual(effects, []);
    assert.equal(timers.length, 0);
  });
}

test("Code Maker reads resources only after Python saving completes", async () => {
  const calls = [];
  const window = { _project: { resource: "old" }, _isCopyingResource: false };
  let fail = false;
  const pyodide = {
    runPython() {
      assert.equal(window._isCopyingResource, true);
      calls.push("save");
      if (fail) throw new Error("disk full");
    },
    FS: {
      readFile(filename) {
        assert.equal(filename, "/work/my_resource.pyxres");
        calls.push("read");
        return new Uint8Array([1, 2, 3]);
      },
    },
  };
  const copy = loadNamedFunction(source, "copyResourceToProject", {
    window,
    resourceEditor: {
      contentWindow: {
        pyxelContext: { pyodide },
        document: { dispatchEvent: (event) => calls.push(event.type) },
      },
    },
    KeyboardEvent: class {
      constructor(type) {
        this.type = type;
      }
    },
    setTimeout: (fn) => fn(),
    PYXEL_WORKING_DIRECTORY: "/work",
    uint8ToBase64: (bytes) => Buffer.from(bytes).toString("base64"),
  });

  const pending = copy();
  assert.deepEqual(calls, [], "unwind an existing Python save callback first");
  await pending;
  assert.deepEqual(calls, ["save", "read"]);
  assert.equal(window._project.resource, "AQID");
  assert.equal(window._isCopyingResource, false);

  calls.length = 0;
  await Promise.all([copy(), copy()]);
  assert.deepEqual(calls, ["save", "read", "save", "read"]);
  assert.equal(window._isCopyingResource, false);

  calls.length = 0;
  fail = true;
  await assert.rejects(copy(), { message: "disk full" });
  assert.deepEqual(calls, ["save"]);
  assert.equal(window._project.resource, "AQID");
  assert.equal(window._isCopyingResource, false);
});

test("Code Maker stops Run, File and Gist when resource saving fails", async () => {
  for (const action of ["Run", "Save", "Copy"]) {
    const calls = [];
    const controls = new Map();
    const document = {
      getElementById(id) {
        if (!controls.has(id)) {
          controls.set(id, {
            addEventListener: (event, fn) => controls.set(`${id}:${event}`, fn),
          });
        }
        return controls.get(id);
      },
      addEventListener() {},
      querySelectorAll: () => [],
    };
    const context = {
      window: {
        _isCopyingResource: false,
        addEventListener() {},
        showSaveFilePicker: () => calls.push("picker"),
      },
      document,
      copyCodeToProject() {},
      copyResourceToProject: async () => {
        throw new Error("disk full");
      },
      buildArchiveBlob: () => calls.push("archive"),
      resetRuntimeScreen: () => calls.push("run"),
      showModal: () => calls.push("modal"),
      navigator: { clipboard: { writeText: () => calls.push("clipboard") } },
      alert: (message) => calls.push(message),
      animateButton() {},
      loadFromGist() {},
      loadFromGitHub() {},
      loadFromUrl() {},
    };
    let operation;
    if (action === "Run") {
      loadNamedFunction(source, "setupButtonHandlers", context)();
      operation = controls.get("run-button:click");
    } else {
      operation = loadNamedFunction(
        source,
        action === "Save" ? "saveToFile" : "saveToGist",
        context,
      );
    }

    await operation();
    assert.deepEqual(calls, [`${action} failed: disk full`]);
  }
});

for (const [stage, errorName] of [
  ["resource save", "AbortError"],
  ["file picker", "AbortError"],
  ["file picker", "NotAllowedError"],
  ["archive", "AbortError"],
  ["createWritable", "AbortError"],
  ["write", "AbortError"],
  ["write", "Error"],
  ["close", "AbortError"],
]) {
  test(`Code Maker handles ${errorName} during ${stage} without a fallback download`, async () => {
    const calls = [];
    const step = async (name, result) => {
      calls.push(name);
      if (name === stage) {
        throw new DOMException("save interrupted", errorName);
      }
      return result;
    };
    const save = loadNamedFunction(source, "saveToFile", {
      window: {
        _project: { name: "project" },
        showSaveFilePicker: () =>
          step("file picker", {
            name: "project.zip",
            createWritable: () =>
              step("createWritable", {
                write: () => step("write"),
                close: () => step("close"),
              }),
          }),
      },
      copyCodeToProject() {},
      copyResourceToProject: () => step("resource save"),
      sanitizeProjectName: (name) => name,
      buildArchiveBlob: () => step("archive", new Uint8Array()),
      alert: (message) => calls.push(message),
      document: {
        createElement: () => {
          calls.push("download");
          return { click() {} };
        },
        body: { appendChild() {}, removeChild() {} },
      },
      URL: { createObjectURL: () => "blob:test", revokeObjectURL() {} },
      setTimeout: (fn) => fn(),
    });

    await save();
    const canceled = stage === "file picker" && errorName === "AbortError";
    const steps = [
      "resource save",
      "file picker",
      "archive",
      "createWritable",
      "write",
      "close",
    ];
    const expected = steps.slice(0, steps.indexOf(stage) + 1);
    if (!canceled) expected.push("Save failed: save interrupted");
    assert.deepEqual(calls, expected);
  });
}

test("Code Maker waits for every pending editor reset before saving resources", async () => {
  const calls = [];
  let finishFirst;
  let finishLast;
  const first = new Promise((resolve) => {
    finishFirst = resolve;
  });
  const last = new Promise((resolve) => {
    finishLast = resolve;
  });
  let currentBytes = new Uint8Array([1]);
  const runtimeContext = {
    resetPromise: first,
    pyodide: {
      runPython() {
        calls.push("save");
      },
      FS: {
        readFile() {
          return currentBytes;
        },
      },
    },
  };
  const window = { _project: { resource: "Ag==" } };
  const copy = loadNamedFunction(source, "copyResourceToProject", {
    window,
    resourceEditor: { contentWindow: { pyxelContext: runtimeContext } },
    PYXEL_WORKING_DIRECTORY: "/work",
    uint8ToBase64: (bytes) => Buffer.from(bytes).toString("base64"),
  });

  const pending = copy();
  await new Promise((resolve) => setImmediate(resolve));
  assert.deepEqual(calls, []);
  assert.equal(window._project.resource, "Ag==");

  runtimeContext.resetPromise = last;
  finishFirst();
  await new Promise((resolve) => setImmediate(resolve));
  assert.deepEqual(calls, [], "a later project reset must also complete");
  currentBytes = new Uint8Array([2]);
  runtimeContext.resetPromise = null;
  finishLast();
  await pending;
  assert.deepEqual(calls, ["save"]);
  assert.equal(window._project.resource, "Ag==");
  assert.equal(window._isCopyingResource, false);
});
