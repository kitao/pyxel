const assert = require("node:assert/strict");
const { getEventListeners } = require("node:events");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const { loadArrowFunction, loadNamedFunction } = require("./source-loader");

const pyxelSource = fs.readFileSync(
  path.join(__dirname, "..", "..", "wasm", "pyxel.js"),
  "utf8",
);
const sharedSource = fs.readFileSync(
  path.join(__dirname, "..", "shared.js"),
  "utf8",
);

test("file drops preserve bytes and queue events only for supporting wheels", () => {
  for (const supportsEvents of [false, true]) {
    const files = [];
    const legacy = [];
    const pending = [];
    const context = {
      window: {
        pyxelContext: {
          initialized: false,
          pyodide: {
            FS: { writeFile: (name, data) => files.push([name, [...data]]) },
            runPython(code) {
              if (code.includes("_supports_file_drop_events"))
                return supportsEvents;
              legacy.push(code);
            },
          },
        },
      },
      _pendingDroppedFiles: pending,
    };
    const drop = loadNamedFunction(pyxelSource, "dropFileToPyxel", context);
    const read = loadArrowFunction(pyxelSource, "_readDroppedFile", context);
    const bytes = Uint8Array.from([0, 128, 255]).buffer;
    drop("ignored.txt", bytes);
    assert.deepEqual(files, []);
    assert.equal(read(), undefined);

    context.window.pyxelContext.initialized = true;
    drop("first.txt", bytes);
    drop("quoted'name.txt", bytes);
    assert.deepEqual(files, [
      ["/tmp/first.txt", [0, 128, 255]],
      ["/tmp/quoted_name.txt", [0, 128, 255]],
    ]);
    if (supportsEvents) {
      assert.equal(read(), "/tmp/first.txt");
      assert.equal(read(), "/tmp/quoted_name.txt");
      assert.deepEqual(legacy, []);
    } else {
      assert.equal(legacy.length, 2);
      assert.ok(legacy[1].includes("['/tmp/quoted_name.txt']"));
    }
    assert.equal(read(), undefined);
    assert.deepEqual(pending, []);
  }
});

test("failed file writes do not enqueue drop events", () => {
  const pending = [];
  const context = {
    window: {
      pyxelContext: {
        initialized: true,
        pyodide: {
          FS: {
            writeFile() {
              throw new Error("write failed");
            },
          },
          runPython() {
            assert.fail("failed writes must not notify Python");
          },
        },
      },
    },
    _pendingDroppedFiles: pending,
  };
  const drop = loadNamedFunction(pyxelSource, "dropFileToPyxel", context);
  assert.throws(() => drop("file.txt", new ArrayBuffer(0)), /write failed/);
  assert.deepEqual(pending, []);
});

test("unknown errors retain their summary without duplicating stack headers", () => {
  const format = loadArrowFunction(pyxelSource, "_formatUnknownError", {});
  const summary = "TypeError: invalid value";
  const frames = "    at run (app.js:1:2)";
  for (const stack of ["", frames, `${summary}\n${frames}`, summary]) {
    assert.equal(
      format({ name: "TypeError", message: "invalid value", stack }),
      stack.includes(frames) ? `${summary}\n${frames}` : summary,
    );
  }
  const empty = new TypeError();
  assert.equal(format(empty), empty.stack);
  assert.equal(format({ name: "", message: "failed" }), "failed");
  assert.equal(
    format({ name: "Error", message: "", stack: frames }),
    `Error\n${frames}`,
  );
  const windows = `${summary}\r\n${frames}`;
  assert.equal(
    format({ name: "TypeError", message: "invalid value", stack: windows }),
    windows,
  );
  assert.equal(
    format({ name: "Error", message: "a", stack: "Error: another" }),
    "Error: a\nError: another",
  );
});

test("fatal errors retain their overlay before and after stderr initialization", () => {
  for (const initializeStderr of [false, true]) {
    const tasks = new Set();
    let stderr;
    let overlay;
    const context = {
      window: {
        pyxelContext: { hasFatalError: false, clearPythonError: null },
      },
      setTimeout(callback) {
        tasks.add(callback);
        return callback;
      },
      clearTimeout: (callback) => tasks.delete(callback),
      _displayErrorOverlay: (message) => {
        overlay = message;
      },
    };
    for (const name of ["_formatUnknownError", "_displayFatalErrorOverlay"]) {
      context[name] = loadArrowFunction(pyxelSource, name, context);
    }
    if (initializeStderr) {
      context.window.pyxelContext.clearPythonError = loadArrowFunction(
        pyxelSource,
        "_hookPythonError",
        context,
      )({
        setStderr({ batched }) {
          stderr = batched;
        },
        _module: { _emscripten_cancel_main_loop() {} },
      });
      stderr("Traceback (most recent call last):");
      stderr("ValueError: pending application error");
    }
    context._displayFatalErrorOverlay("fatal runtime error");
    if (initializeStderr) stderr("ValueError: late application error");
    for (const callback of tasks) callback();
    assert.equal(overlay, "fatal runtime error");
    assert.equal(context.window.pyxelContext.hasFatalError, true);
  }
});

test("optional showcase registration failures stay inside its warning handler", async () => {
  const source = fs.readFileSync(
    path.join(__dirname, "..", "..", "scripts", "start_showcase"),
    "utf8",
  );
  const script = source.match(
    /INJECT_SNIPPET = """\s*<script>([\s\S]*?)<\/script>/,
  )[1];
  for (const asynchronous of [false, true]) {
    const failure = new Error("registration denied");
    const warnings = [];
    const context = {
      location: { hostname: "localhost" },
      window: { isSecureContext: true },
      navigator: {
        serviceWorker: {
          register() {
            if (asynchronous) return Promise.reject(failure);
            throw failure;
          },
        },
      },
      console: { warn: (...args) => warnings.push(args) },
    };
    await vm.runInNewContext(script, context);
    assert.deepEqual(warnings, [["SW register failed", failure]]);
  }
});

const loadVirtualGamepad = ({ touchDevice = true, mode = "enabled" } = {}) => {
  const elements = new Map();
  const screen = {
    style: {},
    appendChild(element) {
      elements.set(element.id, element);
    },
  };
  const rects = {
    "pyxel-gamepad-cross": {
      left: 0,
      top: 0,
      right: 100,
      bottom: 100,
      width: 100,
      height: 100,
    },
    "pyxel-gamepad-button": {
      left: 200,
      top: 0,
      right: 300,
      bottom: 100,
      width: 100,
      height: 100,
    },
    "pyxel-gamepad-menu": {
      left: 100,
      top: 74,
      right: 192,
      bottom: 100,
      width: 92,
      height: 26,
    },
  };
  const context = {
    window: Object.assign(new EventTarget(), {
      matchMedia: () => ({ matches: touchDevice }),
      customElements: { define() {} },
    }),
    document: Object.assign(new EventTarget(), {
      head: { appendChild() {} },
      getElementsByTagName: () => [],
      getElementById: (id) => elements.get(id),
      querySelector: (selector) =>
        selector === "canvas#canvas" ? { style: {} } : screen,
      createElement: () => ({
        getBoundingClientRect() {
          return rects[this.id];
        },
      }),
    }),
    navigator: { userAgent: "test" },
    HTMLElement: class {},
  };
  vm.runInNewContext(
    `${pyxelSource}\n;globalThis.__test = {
      add: _addVirtualGamepad,
      read: _readVirtualGamepadBitmask,
    };`,
    context,
  );
  context.__test.add(mode);
  return {
    document: context.document,
    window: context.window,
    read: context.__test.read,
    rects,
    elements,
    resize: loadArrowFunction(pyxelSource, "_updateScreenElementsSize", {
      document: {
        querySelector: () => ({
          getBoundingClientRect: () => ({ width: 600, height: 200 }),
        }),
      },
      _setMinWidthFromRatio() {},
      _addVirtualGamepad: context.__test.add,
    }),
    addAgain() {
      context.__test.add("enabled");
    },
  };
};

const dispatchTouches = (target, type, touches, changedTouches = touches) => {
  const event = new Event(type, { cancelable: true });
  const withIds = (items) =>
    items.map((touch, i) => ({ identifier: i, ...touch }));
  event.touches = withIds(touches);
  event.changedTouches = withIds(changedTouches);
  target.dispatchEvent(event);
  return event;
};

for (const order of [
  "frame-before-decode",
  "decode-before-frame",
  "input-before-poll",
]) {
  test(`MML Studio synchronizes current state with ${order}`, async () => {
    const source = fs.readFileSync(
      path.join(__dirname, "..", "mml-studio", "index.html"),
      "utf8",
    );
    const buttons = ["play", "stop", "loop"].map((action) => ({
      dataset: { action, state: String(action === "loop") },
      disabled: true,
    }));
    const textareas = Array.from({ length: 4 }, (_, i) => ({
      id: `ch${i + 1}`,
      value: "",
      addEventListener() {},
    }));
    const runtimeScreen = Object.assign(new EventTarget(), {
      contentWindow: {},
    });
    const polls = [];
    let initialize;
    let finishDecode;
    const decoded = new Promise((resolve) => {
      finishDecode = resolve;
    });
    const context = {
      URL,
      runtimeScreen,
      window: {
        addEventListener(name, callback) {
          if (name === "DOMContentLoaded") initialize = callback;
        },
      },
      document: {
        location: "https://example.test/?mml=shared",
        getElementById: (id) =>
          textareas.find((textarea) => textarea.id === id),
        querySelectorAll: (selector) => {
          if (selector === "[data-click]") return [];
          if (
            selector === "[data-input]" ||
            selector === "textarea[data-input]"
          ) {
            return textareas;
          }
          assert.ok(selector.startsWith("button[data-action"));
          return buttons;
        },
      },
      decodeMmlFromUrl: () => decoded,
      resolvePyxelInput() {},
      scheduleShareUrlUpdate() {},
      updateShareUrl() {},
      setTimeout: (callback) => polls.push(callback),
    };
    context.handleMmlInput = loadNamedFunction(
      source,
      "handleMmlInput",
      context,
    );
    context.waitForPyxelReady = loadArrowFunction(
      sharedSource,
      "waitForPyxelReady",
      context,
    );
    const start = source.lastIndexOf(
      'window.addEventListener("DOMContentLoaded",',
    );
    assert.notEqual(start, -1);
    vm.runInNewContext(
      source.slice(start, source.indexOf("</script>", start)),
      context,
    );

    const pending = initialize();
    const frameWindow = {
      pyxelContext: { resolveInput() {}, initialized: false },
    };
    if (order === "frame-before-decode") {
      runtimeScreen.contentWindow = frameWindow;
      runtimeScreen.dispatchEvent(new Event("load"));
    }

    finishDecode("t120cdef;;;");
    await pending;

    if (order !== "frame-before-decode") {
      assert.equal(buttons[0].disabled, true);
      textareas[0].value = "t90gab";
      buttons[2].dataset.state = "false";
      runtimeScreen.contentWindow = frameWindow;
      runtimeScreen.dispatchEvent(new Event("load"));
      if (order === "input-before-poll") {
        frameWindow.pyxelContext.resolveInput = null;
        frameWindow.pyxelContext.initialized = true;
      }
      polls.shift()();
    }

    assert.equal(buttons[0].disabled, false);
    assert.equal(frameWindow.js_ch1_mml, textareas[0].value);
    assert.equal(frameWindow.js_loop, buttons[2].dataset.state === "true");
  });
}

for (const state of ["both initialized", "one awaiting input"]) {
  test(`Code Maker enables controls with ${state}`, () => {
    const source = fs.readFileSync(
      path.join(__dirname, "..", "code-maker", "index.html"),
      "utf8",
    );
    const controls = {
      "run-button": { disabled: true },
      "resource-tab-button": { disabled: true, classList: { remove() {} } },
      "splitter-handle": { style: { pointerEvents: "none" } },
    };
    const runtimeScreen = { contentWindow: {} };
    const resourceEditor = { contentWindow: {} };
    const polls = [];
    const context = {
      runtimeScreen,
      resourceEditor,
      document: { getElementById: (id) => controls[id] },
      saveToFile() {},
      setTimeout: (callback) => polls.push(callback),
    };
    context.waitForPyxelReady = loadArrowFunction(
      sharedSource,
      "waitForPyxelReady",
      context,
    );

    loadNamedFunction(source, "onPyxelReady", context)();
    assert.equal(controls["run-button"].disabled, true);

    runtimeScreen.contentWindow.pyxelContext = {
      initialized: true,
      resolveInput: null,
    };
    resourceEditor.contentWindow.pyxelContext =
      state === "one awaiting input"
        ? { initialized: false, resolveInput() {} }
        : { initialized: true, resolveInput: null };
    polls.shift()();
    assert.equal(controls["run-button"].disabled, false);
    assert.equal(controls["resource-tab-button"].disabled, false);
    assert.equal(controls["splitter-handle"].style.pointerEvents, "auto");
    assert.equal(
      typeof resourceEditor.contentWindow._savePyxelFile,
      "function",
    );
  });
}

test("virtual gamepad releases canceled touches", () => {
  const gamepad = loadVirtualGamepad();
  dispatchTouches(gamepad.document, "touchstart", [
    { clientX: 250, clientY: 75 },
  ]);
  assert.equal(gamepad.read(), 1 << 4);

  const event = new Event("touchcancel");
  event.touches = [];
  let preventDefaultCalls = 0;
  event.preventDefault = () => preventDefaultCalls++;
  gamepad.document.dispatchEvent(event);
  assert.equal(gamepad.read(), 0);
  assert.equal(preventDefaultCalls, 0);
});

test("virtual gamepad keeps remaining touches when one touch is canceled", () => {
  const gamepad = loadVirtualGamepad();
  const up = { clientX: 50, clientY: 25 };
  const a = { clientX: 250, clientY: 75 };
  dispatchTouches(gamepad.document, "touchstart", [up, a]);
  assert.equal(gamepad.read(), (1 << 0) | (1 << 4));

  dispatchTouches(gamepad.document, "touchcancel", [up]);
  assert.equal(gamepad.read(), 1 << 0);

  dispatchTouches(gamepad.document, "touchend", []);
  assert.equal(gamepad.read(), 0);
});

test("virtual gamepad creates controls and listeners once before images load", () => {
  const gamepad = loadVirtualGamepad();
  gamepad.addAgain();
  assert.equal(gamepad.elements.size, 3);
  dispatchTouches(gamepad.document, "touchstart", [
    { clientX: 250, clientY: 75 },
  ]);
  assert.equal(gamepad.read(), 1 << 4);
  for (const type of ["touchstart", "touchmove", "touchend", "touchcancel"]) {
    assert.equal(
      getEventListeners(gamepad.document, type).length,
      1,
      `${type} must have one handler`,
    );
  }

  dispatchTouches(gamepad.document, "touchcancel", []);
  assert.equal(gamepad.read(), 0);
});

test("virtual gamepad refreshes touch bounds after screen sizing", () => {
  const gamepad = loadVirtualGamepad();
  dispatchTouches(gamepad.document, "touchstart", [
    { clientX: 50, clientY: 25 },
  ]);
  assert.equal(gamepad.read(), 1 << 0);

  for (const [name, rect] of Object.entries(gamepad.rects)) {
    gamepad.rects[name] = Object.fromEntries(
      Object.entries(rect).map(([key, value]) => [key, value * 2]),
    );
  }
  gamepad.resize();
  dispatchTouches(gamepad.document, "touchmove", [
    { clientX: 100, clientY: 50 },
  ]);
  assert.equal(gamepad.read(), 1 << 0);
});

test("virtual gamepad accepts all eight directions including image corners", () => {
  const gamepad = loadVirtualGamepad();
  for (const [clientX, clientY, bits] of [
    [50, 0, 1],
    [100, 0, 9],
    [100, 50, 8],
    [99, 99, 10],
    [50, 100, 2],
    [0, 100, 6],
    [0, 50, 4],
    [0, 0, 5],
  ]) {
    dispatchTouches(gamepad.document, "touchstart", [{ clientX, clientY }]);
    assert.equal(gamepad.read(), bits, `direction at ${clientX}, ${clientY}`);
    dispatchTouches(gamepad.document, "touchend", []);
  }
});

test("virtual gamepad retains each control when a held finger drifts outside", () => {
  const gamepad = loadVirtualGamepad();
  dispatchTouches(gamepad.document, "touchstart", [
    { identifier: 7, clientX: 90, clientY: 10 },
    { identifier: 9, clientX: 250, clientY: 90 },
  ]);
  assert.equal(gamepad.read(), 9 | (1 << 4));

  dispatchTouches(gamepad.document, "touchmove", [
    { identifier: 9, clientX: 250, clientY: 130 },
    { identifier: 7, clientX: 120, clientY: -20 },
  ]);
  assert.equal(gamepad.read(), 9 | (1 << 4));

  dispatchTouches(gamepad.document, "touchend", [
    { identifier: 7, clientX: 120, clientY: -20 },
  ]);
  assert.equal(gamepad.read(), 9);
  dispatchTouches(gamepad.document, "touchend", []);
  assert.equal(gamepad.read(), 0);
});

test("virtual gamepad leaves the centers neutral and supports sliding directions", () => {
  const gamepad = loadVirtualGamepad();
  for (const clientX of [50, 250]) {
    dispatchTouches(gamepad.document, "touchstart", [{ clientX, clientY: 50 }]);
    assert.equal(gamepad.read(), 0);
    dispatchTouches(gamepad.document, "touchmove", [
      { clientX: clientX + 2, clientY: 49 },
    ]);
    assert.equal(gamepad.read(), 0);
    dispatchTouches(gamepad.document, "touchend", []);
  }

  dispatchTouches(gamepad.document, "touchstart", [
    { clientX: 50, clientY: 10 },
  ]);
  for (const [clientX, clientY, bits] of [
    [90, 10, 9],
    [90, 50, 8],
    [50, 50, 0],
    [10, 90, 6],
  ]) {
    dispatchTouches(gamepad.document, "touchmove", [{ clientX, clientY }]);
    assert.equal(gamepad.read(), bits);
  }
});

test("virtual gamepad uses each control's own displayed rectangle", () => {
  const gamepad = loadVirtualGamepad();
  gamepad.rects["pyxel-gamepad-button"] = {
    left: 200,
    top: 0,
    right: 260,
    bottom: 60,
    width: 60,
    height: 60,
  };
  for (const [clientX, clientY, bits] of [
    [230, 50, 1 << 4],
    [250, 30, 1 << 5],
    [210, 30, 1 << 6],
    [230, 10, 1 << 7],
    [102, 75, 1 << 9],
    [190, 99, 1 << 8],
  ]) {
    dispatchTouches(gamepad.document, "touchstart", [{ clientX, clientY }]);
    assert.equal(gamepad.read(), bits, `button at ${clientX}, ${clientY}`);
    dispatchTouches(gamepad.document, "touchend", []);
  }
});

test("virtual gamepad combines same-button contacts until both are released", () => {
  const gamepad = loadVirtualGamepad();
  const first = { identifier: 7, clientX: 245, clientY: 80 };
  const second = { identifier: 9, clientX: 255, clientY: 80 };
  dispatchTouches(gamepad.document, "touchstart", [first], [first]);
  dispatchTouches(gamepad.document, "touchstart", [first, second], [second]);
  dispatchTouches(gamepad.document, "touchend", [second], [first]);
  assert.equal(gamepad.read(), 1 << 4);
  dispatchTouches(gamepad.document, "touchcancel", [], [second]);
  assert.equal(gamepad.read(), 0);
});

test("virtual gamepad does not capture touches that started outside controls", () => {
  const gamepad = loadVirtualGamepad();
  const start = { clientX: 400, clientY: 400 };
  const event = dispatchTouches(gamepad.document, "touchstart", [start]);
  assert.equal(event.defaultPrevented, false);
  dispatchTouches(gamepad.document, "touchmove", [
    { clientX: 50, clientY: 10 },
  ]);
  assert.equal(gamepad.read(), 0);
});

test("virtual gamepad releases contacts on focus loss or a hidden document", () => {
  const gamepad = loadVirtualGamepad();
  for (const type of ["blur", "pagehide", "visibilitychange"]) {
    dispatchTouches(gamepad.document, "touchstart", [
      { clientX: 50, clientY: 10 },
    ]);
    assert.equal(gamepad.read(), 1);
    gamepad.document.hidden = true;
    (type === "visibilitychange"
      ? gamepad.document
      : gamepad.window
    ).dispatchEvent(new Event(type));
    assert.equal(gamepad.read(), 0);
    dispatchTouches(gamepad.document, "touchmove", [
      { clientX: 50, clientY: 10 },
    ]);
    assert.equal(gamepad.read(), 0);
  }
});

test("virtual gamepad keeps direction sectors symmetric under quarter turns", () => {
  const gamepad = loadVirtualGamepad();
  const rotateDpad = (bits) =>
    (bits & 1 ? 8 : 0) |
    (bits & 8 ? 2 : 0) |
    (bits & 2 ? 4 : 0) |
    (bits & 4 ? 1 : 0);
  const rotateButton = (bits) =>
    (bits & 32 ? 16 : 0) |
    (bits & 16 ? 64 : 0) |
    (bits & 64 ? 128 : 0) |
    (bits & 128 ? 32 : 0);
  for (const [centerX, rotate] of [
    [50, rotateDpad],
    [250, rotateButton],
  ]) {
    for (let degree = 0; degree < 360; degree++) {
      const angle = (degree * Math.PI) / 180;
      let dx = Math.cos(angle) * 40;
      let dy = Math.sin(angle) * 40;
      let expected;
      for (let turn = 0; turn < 4; turn++) {
        dispatchTouches(gamepad.document, "touchstart", [
          { clientX: centerX + dx, clientY: 50 + dy },
        ]);
        const bits = gamepad.read();
        assert.ok(
          (centerX === 50
            ? [1, 2, 4, 8, 5, 6, 9, 10]
            : [16, 32, 64, 128]
          ).includes(bits),
          `valid sector at ${degree}, turn ${turn}`,
        );
        if (turn === 0) expected = bits;
        assert.equal(bits, expected, `${centerX}, ${degree}, turn ${turn}`);
        dispatchTouches(gamepad.document, "touchend", []);
        expected = rotate(expected);
        [dx, dy] = [-dy, dx];
      }
    }
  }
});

test("virtual gamepad keeps a finger assigned to its original control", () => {
  const gamepad = loadVirtualGamepad();
  dispatchTouches(gamepad.document, "touchstart", [
    { clientX: 90, clientY: 50 },
  ]);
  dispatchTouches(gamepad.document, "touchmove", [
    { clientX: 250, clientY: 50 },
  ]);
  assert.equal(gamepad.read(), 8);
  dispatchTouches(gamepad.document, "touchend", []);

  for (const [clientX, bits] of [
    [110, 512],
    [180, 256],
  ]) {
    dispatchTouches(gamepad.document, "touchstart", [{ clientX, clientY: 90 }]);
    dispatchTouches(gamepad.document, "touchmove", [{ clientX, clientY: 130 }]);
    assert.equal(gamepad.read(), bits);
    dispatchTouches(gamepad.document, "touchend", []);
    assert.equal(gamepad.read(), 0);
  }
});

test("virtual gamepad invalidates bounds after scrolling and ignores visible events", () => {
  const gamepad = loadVirtualGamepad();
  dispatchTouches(gamepad.document, "touchstart", [
    { clientX: 50, clientY: 10 },
  ]);
  gamepad.document.hidden = false;
  gamepad.document.dispatchEvent(new Event("visibilitychange"));
  assert.equal(gamepad.read(), 1);
  dispatchTouches(gamepad.document, "touchend", []);

  for (const rect of Object.values(gamepad.rects)) {
    rect.top += 200;
    rect.bottom += 200;
  }
  gamepad.window.dispatchEvent(new Event("scroll"));
  dispatchTouches(gamepad.document, "touchstart", [
    { clientX: 50, clientY: 210 },
  ]);
  assert.equal(gamepad.read(), 1);
});

test("virtual gamepad reports taps shorter than a frame once for every control", () => {
  const gamepad = loadVirtualGamepad();
  for (const [clientX, clientY, bits] of [
    [50, 10, 1],
    [90, 10, 9],
    [90, 50, 8],
    [90, 90, 10],
    [50, 90, 2],
    [10, 90, 6],
    [10, 50, 4],
    [10, 10, 5],
    [250, 90, 16],
    [290, 50, 32],
    [210, 50, 64],
    [250, 10, 128],
    [110, 90, 512],
    [180, 90, 256],
  ]) {
    dispatchTouches(gamepad.document, "touchstart", [{ clientX, clientY }]);
    dispatchTouches(gamepad.document, "touchend", []);
    assert.equal(gamepad.read(), bits);
    assert.equal(gamepad.read(), 0);

    dispatchTouches(gamepad.document, "touchstart", [{ clientX, clientY }]);
    dispatchTouches(gamepad.document, "touchcancel", []);
    assert.equal(gamepad.read(), 0);
  }
});

test("virtual gamepad keeps the menu's central gap neutral", () => {
  const gamepad = loadVirtualGamepad();
  dispatchTouches(gamepad.document, "touchstart", [
    { clientX: 146, clientY: 90 },
  ]);
  assert.equal(gamepad.read(), 0);
  for (const clientX of [140, 152]) {
    dispatchTouches(gamepad.document, "touchmove", [{ clientX, clientY: 90 }]);
    assert.equal(gamepad.read(), 0);
  }
  for (const [clientX, bits] of [
    [110, 512],
    [180, 256],
  ]) {
    dispatchTouches(gamepad.document, "touchmove", [{ clientX, clientY: 90 }]);
    assert.equal(gamepad.read(), bits);
  }
});

test("virtual gamepad reports the latest slide without combining opposite directions", () => {
  const gamepad = loadVirtualGamepad();
  dispatchTouches(gamepad.document, "touchstart", [
    { clientX: 50, clientY: 10 },
  ]);
  dispatchTouches(gamepad.document, "touchmove", [
    { clientX: 50, clientY: 90 },
  ]);
  assert.equal(gamepad.read(), 2);
  dispatchTouches(gamepad.document, "touchend", []);
  assert.equal(gamepad.read(), 0);

  dispatchTouches(gamepad.document, "touchstart", [
    { clientX: 250, clientY: 90 },
  ]);
  assert.equal(gamepad.read(), 16);
  dispatchTouches(gamepad.document, "touchmove", [
    { clientX: 290, clientY: 50 },
  ]);
  dispatchTouches(gamepad.document, "touchend", []);
  assert.equal(gamepad.read(), 32);
  assert.equal(gamepad.read(), 0);
});

test("virtual gamepad prioritizes the visible menu at either pad overlap", () => {
  const gamepad = loadVirtualGamepad();
  gamepad.rects["pyxel-gamepad-menu"] = {
    left: 80,
    top: 80,
    right: 220,
    bottom: 120,
    width: 140,
    height: 40,
  };
  for (const [clientX, bits] of [
    [90, 512],
    [210, 256],
  ]) {
    dispatchTouches(gamepad.document, "touchstart", [{ clientX, clientY: 90 }]);
    assert.equal(gamepad.read(), bits);
    dispatchTouches(gamepad.document, "touchend", []);
  }
});

test("virtual gamepad handles partial image loading and release with empty bounds", () => {
  const gamepad = loadVirtualGamepad();
  gamepad.rects["pyxel-gamepad-cross"].height = 0;
  dispatchTouches(gamepad.document, "touchstart", [
    { clientX: 250, clientY: 90 },
  ]);
  assert.equal(gamepad.read(), 16);

  for (const rect of Object.values(gamepad.rects)) {
    rect.width = 0;
    rect.height = 0;
  }
  gamepad.resize();
  dispatchTouches(gamepad.document, "touchend", []);
  assert.equal(gamepad.read(), 0);
});

test("virtual gamepad leaves disabled and fine-pointer pages untouched", () => {
  for (const options of [{ mode: "disabled" }, { touchDevice: false }]) {
    const gamepad = loadVirtualGamepad(options);
    assert.equal(gamepad.elements.size, 0);
    assert.equal(getEventListeners(gamepad.document, "touchstart").length, 0);
    dispatchTouches(gamepad.document, "touchstart", [
      { clientX: 50, clientY: 10 },
    ]);
    assert.equal(gamepad.read(), 0);
  }
});

test("runtime asset base accepts query and fragment suffixes", () => {
  const source = pyxelSource.match(
    /const _scriptDir = \(\(\) => \{[\s\S]*?\}\)\(\);/,
  )[0];
  for (const suffix of ["", "?v=3", "#runtime"]) {
    const directory = vm.runInNewContext(`${source}\n_scriptDir;`, {
      document: {
        getElementsByTagName: () => [
          { src: `https://example.test/wasm/pyxel.js${suffix}` },
        ],
      },
    });
    assert.equal(directory, "https://example.test/wasm/", suffix);
  }
});

test("early runtime errors are logged without a secondary error", () => {
  const errors = [];
  const displayError = loadArrowFunction(pyxelSource, "_displayErrorOverlay", {
    console: { error: (message) => errors.push(message) },
    document: {
      getElementById: () => null,
      createElement: () => ({ style: {} }),
    },
  });

  assert.doesNotThrow(() => displayError("startup failed"));
  assert.deepEqual(errors, ["startup failed"]);
});

test("launchPyxel preserves initialization failures for external callers", async () => {
  const failure = new Error("wheel fetch failed");
  let reportedError = null;
  const context = {
    PYODIDE_URL: "https://cdn.example.test/pyodide/v1.2.3/full/pyodide.js",
    PYXEL_WHEEL_PATH: "pyxel-3.0.0-cp311-abi3-pyemscripten_2026_0_wasm32.whl",
    console: { log: () => {} },
    _allowGamepadConnection: () => {},
    _createScreenElements: async () => ({}),
    _displayFatalErrorOverlay: (error) => {
      reportedError = error;
    },
    _suppressTouchZoomGestures: () => {},
    _loadPyodideAndPyxel: async () => {
      throw failure;
    },
  };
  const launchPyxel = loadNamedFunction(pyxelSource, "launchPyxel", context);

  await assert.rejects(
    launchPyxel({ command: "run" }),
    (error) => error === failure,
  );
  assert.equal(reportedError, null);
});

test("launchPyxel reports command failures and resolves for external callers", async () => {
  const failure = new Error("command failed");
  const canvas = {};
  const pyodide = {};
  const window = { pyxelContext: {} };
  let reportedError = null;
  const context = {
    PYODIDE_URL: "https://cdn.example.test/pyodide/v1.2.3/full/pyodide.js",
    PYXEL_WHEEL_PATH: "pyxel-3.0.0-cp311-abi3-pyemscripten_2026_0_wasm32.whl",
    console: { log: () => {} },
    window,
    _allowGamepadConnection: () => {},
    _createScreenElements: async () => canvas,
    _displayFatalErrorOverlay: (error) => {
      reportedError = error;
    },
    _suppressTouchZoomGestures: () => {},
    _executePyxelCommand: async () => {
      throw failure;
    },
    _hookFileOperations: () => {},
    _hookPythonError: () => {},
    _loadPyodideAndPyxel: async () => pyodide,
    _waitForInput: async () => {},
  };
  const launchPyxel = loadNamedFunction(pyxelSource, "launchPyxel", context);

  await launchPyxel({ command: "run" });
  assert.equal(window.pyxelContext.initialized, true);
  assert.equal(reportedError, failure);
});

test("bootstrap hosts Pyodide on kitao.dev and keeps package downloads on the CDN", async () => {
  const configSource = pyxelSource.slice(
    0,
    pyxelSource.indexOf("const PYXEL_WHEEL_PATH"),
  );
  const config = vm.runInNewContext(
    `${configSource}\n({ PYODIDE_URL, PYODIDE_PACKAGE_URL });`,
  );
  let scriptUrl;
  let options;
  const pyodide = {
    _api: {},
    canvas: { setCanvas2D() {} },
    loadPackage: async () => {},
    FS: { mkdir() {}, chdir() {} },
    runPython() {},
  };
  const bootstrap = loadArrowFunction(pyxelSource, "_loadPyodideAndPyxel", {
    ...config,
    PYXEL_WHEEL_PATH: "pyxel-test.whl",
    IMPORT_HOOK_PATH: "import_hook.py",
    _scriptDir: "/wasm/",
    _fetchAsset: async () => ({
      arrayBuffer: async () => new ArrayBuffer(0),
      text: async () => "",
    }),
    _loadScript: async (url) => {
      scriptUrl = url;
    },
    loadPyodide: async (value) => {
      options = value;
      return pyodide;
    },
    PYXEL_WORKING_DIRECTORY: "/pyxel_working_directory",
  });
  assert.equal(await bootstrap({}), pyodide);
  const runtime = new URL(scriptUrl);
  const packages = new URL(options.packageBaseUrl);
  assert.equal(runtime.origin, "https://kitao.dev");
  assert.match(runtime.pathname, /^\/pyxel\/pyodide\/v[\d.]+\/pyodide\.js$/);
  assert.equal(packages.origin, "https://cdn.jsdelivr.net");
  assert.equal(
    packages.pathname,
    runtime.pathname.replace("/pyxel/", "/").replace("pyodide.js", "full/"),
  );
  assert.equal(options.indexURL, undefined);
});

test("simultaneous bootstrap failures have one fatal path and no unhandled rejection", async () => {
  const scriptFailure = new Error("script failed");
  const fetchFailures = [
    new Error("wheel failed"),
    new Error("import hook failed"),
  ];
  let fetchIndex = 0;
  const loadPyodideAndPyxel = loadArrowFunction(
    pyxelSource,
    "_loadPyodideAndPyxel",
    {
      IMPORT_HOOK_PATH: "import_hook.py",
      PYODIDE_URL: "https://cdn.example.test/pyodide.js",
      PYXEL_WHEEL_PATH: "pyxel-test.whl",
      _fetchAsset: async () => {
        throw fetchFailures[fetchIndex++];
      },
      _loadScript: async () => {
        throw scriptFailure;
      },
      _scriptDir: "/wasm/",
      loadPyodide: async () => {
        throw new Error("loadPyodide must not run");
      },
    },
  );
  const fatalErrors = [];
  const launchPyxel = loadNamedFunction(pyxelSource, "launchPyxel", {
    PYODIDE_URL: "https://cdn.example.test/pyodide/v1.2.3/full/pyodide.js",
    PYXEL_WHEEL_PATH: "pyxel-3.0.0-cp311-abi3-pyemscripten_2026_0_wasm32.whl",
    console: { log: () => {} },
    _allowGamepadConnection: () => {},
    _createScreenElements: async () => ({}),
    _displayFatalErrorOverlay: (error) => fatalErrors.push(error),
    _suppressTouchZoomGestures: () => {},
    _loadPyodideAndPyxel: loadPyodideAndPyxel,
  });
  const launchFromElement = loadArrowFunction(
    pyxelSource,
    "_launchPyxelFromElement",
    {
      launchPyxel,
      _displayFatalErrorOverlay: (error) => fatalErrors.push(error),
    },
  );

  const unhandled = [];
  const recordUnhandled = (error) => unhandled.push(error);
  process.on("unhandledRejection", recordUnhandled);
  try {
    launchFromElement({ command: "run" });
    await new Promise((resolve) => setTimeout(resolve, 20));
    assert.deepEqual(fatalErrors, [scriptFailure]);
    assert.deepEqual(unhandled, []);
  } finally {
    process.off("unhandledRejection", recordUnhandled);
  }
});

test("_loadImage rejects immediately when an image fails to load", async () => {
  const listeners = new Map();
  const image = {
    addEventListener: (name, listener) => listeners.set(name, listener),
    removeEventListener: (name) => listeners.delete(name),
    src: "",
  };
  const loadImage = loadArrowFunction(pyxelSource, "_loadImage", {});

  const pending = loadImage(image, "missing.png");
  listeners.get("error")();
  await assert.rejects(pending, {
    name: "Error",
    message: "Failed to load image: missing.png",
  });
  assert.equal(image.src, "missing.png");
  assert.equal(listeners.size, 0);
});

test("the startup prompt is keyboard accessible", async () => {
  const makeEventTarget = () => {
    const listeners = new Map();
    return {
      listeners,
      addEventListener(name, listener) {
        listeners.set(name, listener);
      },
      removeEventListener(name, listener) {
        if (listeners.get(name) === listener) listeners.delete(name);
      },
      dispatch(name, event = {}) {
        listeners.get(name)?.(event);
      },
    };
  };
  const body = makeEventTarget();
  const prompt = {
    ...makeEventTarget(),
    remove() {
      this.removed = true;
    },
    setAttribute(name, value) {
      this[name] = value;
    },
  };
  const logo = { remove: () => {} };
  const screen = { appendChild: () => {} };
  const window = { pyxelContext: {} };
  const document = {
    body,
    createElement: () => prompt,
    querySelector: (selector) =>
      selector === "div#pyxel-screen" ? screen : logo,
  };
  const waitForInput = loadArrowFunction(pyxelSource, "_waitForInput", {
    CLICK_TO_START_PATH: "click.png",
    TOUCH_TO_START_PATH: "touch.png",
    document,
    setTimeout,
    window,
    _isTouchDevice: () => false,
    _loadImage: async () => {},
    _scriptDir: "/wasm/",
    _updateScreenElementsSize: () => {},
  });

  const pending = waitForInput();
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(prompt.alt, "Start Pyxel");
  assert.equal(prompt.role, "button");
  assert.equal(prompt.tabIndex, 0);
  assert.ok(prompt.listeners.has("keydown"));

  let resolved = false;
  pending.then(() => {
    resolved = true;
  });
  prompt.dispatch("keydown", { key: "x", preventDefault: () => {} });
  await Promise.resolve();
  assert.equal(resolved, false);

  let defaultPrevented = false;
  prompt.dispatch("keydown", {
    key: " ",
    preventDefault: () => {
      defaultPrevented = true;
    },
  });
  await pending;
  assert.equal(defaultPrevented, true);
  assert.equal(prompt.removed, true);
  assert.equal(window.pyxelContext.resolveInput, null);
  assert.equal(prompt.listeners.size, 0);
  assert.equal(body.listeners.size, 0);
});

test("runtime-generated images have intentional text alternatives", () => {
  assert.match(pyxelSource, /logoImage\.alt = "Pyxel"/);
  assert.match(
    pyxelSource,
    /const createGamepadElement = \(id, path\) => \{[\s\S]*?img\.alt = "";/,
  );
});

test("custom-element launch callbacks consume rejected promises", async () => {
  const failure = new Error("unexpected launch failure");
  let reportedError = null;
  const launchFromElement = loadArrowFunction(
    pyxelSource,
    "_launchPyxelFromElement",
    {
      launchPyxel: async () => {
        throw failure;
      },
      _displayFatalErrorOverlay: (error) => {
        reportedError = error;
      },
    },
  );

  assert.equal(launchFromElement({ command: "run" }), undefined);
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(reportedError, failure);
});

test("Web runtime escapes reserved characters in fetched file paths", () => {
  const encodeUrlPath = loadArrowFunction(pyxelSource, "_encodeUrlPath", {});
  const requests = [];
  const context = {
    Blob,
    document: { body: { appendChild: () => {} }, createElement: () => ({}) },
    console: { log: () => {} },
    PYXEL_WATCH_INFO_FILE: ".pyxel-watch",
    PYXEL_WORKING_DIRECTORY: "/work",
    Uint8Array,
    URL,
    window: {},
    _encodeUrlPath: encodeUrlPath,
    XMLHttpRequest: class {
      status = 404;
      overrideMimeType() {}
      open(_method, url) {
        requests.push(url);
      }
      send() {}
    },
  };
  const fs = {
    analyzePath: () => ({ exists: false }),
    cwd: () => "/work",
    mkdir: () => {},
    open: () => {},
    readFile: () => new Uint8Array(),
    stat: () => {},
    writeFile: () => {},
  };
  const hookFileOperations = loadArrowFunction(
    pyxelSource,
    "_hookFileOperations",
    context,
  );
  hookFileOperations({ FS: fs }, "https://example.test/root");

  fs.open("/work/apps/demo#preview?.py", 557056);
  for (const name of [
    "/work-other/outside.py",
    "/work/../outside.py",
    "../work-other/outside.py",
    "/work",
  ]) {
    fs.open(name, 557056);
    fs.stat(name);
  }
  fs.open("apps/../inside.py", 557056);
  assert.deepEqual(requests, [
    "https://example.test/root/apps/demo%23preview%3F.py",
    "https://example.test/root/inside.py",
  ]);
});

test("lazy Python modules use framed bytes while other assets keep their original source", () => {
  const files = new Map();
  const requests = [];
  const source = Buffer.from("\uFEFF# 日本語\n");
  const image = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x00, 0xff]);
  const root = "https://cdn.jsdelivr.net/gh/owner/repo@ref";
  const moduleRoot = "/pyxel/launcher/source/owner/repo@ref";
  const context = {
    console: { log() {} },
    window: {},
    Uint8Array,
    PYXEL_WORKING_DIRECTORY: "/work",
    PYXEL_WATCH_INFO_FILE: ".pyxel_watch_info",
    XMLHttpRequest: class {
      overrideMimeType() {}
      open(_method, url) {
        this.url = url;
        requests.push(url);
      }
      send() {
        this.status = 200;
        if (this.url === moduleRoot + "/pkg/mod%23.py") {
          this.response = "\0" + source.toString("latin1");
          this.marked = true;
        } else if (this.url === root + "/tile.png") {
          this.response = image.toString("latin1");
        } else {
          this.response = "<html>not a module</html>";
        }
      }
      getResponseHeader(name) {
        return name === "X-Pyxel-Source" && this.marked ? "1" : null;
      }
    },
  };
  context._encodeUrlPath = loadArrowFunction(
    pyxelSource,
    "_encodeUrlPath",
    context,
  );
  const fs = {
    cwd: () => "/work",
    analyzePath: (path) => ({ exists: files.has(path) }),
    mkdir: (path) => files.set(path, null),
    open() {},
    stat() {},
    writeFile: (path, bytes) => files.set(path, Buffer.from(bytes)),
  };
  loadArrowFunction(pyxelSource, "_hookFileOperations", context)(
    { FS: fs },
    root,
    moduleRoot,
  );
  fs.stat("pkg/mod#.py");
  fs.stat("pkg/mod#.py");
  fs.stat("tile.png");
  assert.deepEqual(files.get("/work/pkg/mod#.py"), source);
  assert.deepEqual(files.get("/work/tile.png"), image);
  assert.deepEqual(requests, [
    moduleRoot + "/pkg/mod%23.py",
    root + "/tile.png",
  ]);
  fs.stat("unframed.py");
  assert.equal(files.has("/work/unframed.py"), false);
});

test("a named web run retries a missing script and preserves its source bytes", async () => {
  const source = Buffer.from("\uFEFF# 日本語のコメント\nprint(1)\n");
  const requests = [];
  const seenByPython = [];
  const files = new Map();
  const filename = "/work/src/game.py";
  const pyodide = {
    FS: {
      cwd: () => "/work",
      analyzePath: (path) => ({ exists: files.has(path) }),
      mkdir: (path) => files.set(path, null),
      open() {},
      stat() {},
      writeFile: (path, bytes) => files.set(path, Buffer.from(bytes)),
    },
    runPython() {
      this.FS.stat(filename);
      seenByPython.push(files.get(filename));
    },
  };
  const context = {
    console: { log() {} },
    window: {},
    Uint8Array,
    PYXEL_WORKING_DIRECTORY: "/work",
    PYXEL_WATCH_INFO_FILE: ".pyxel_watch_info",
    _addVirtualGamepad() {},
    _displayFatalErrorOverlay(error) {
      throw error;
    },
    fetch: async (url) => {
      requests.push(url);
      return requests.length === 1
        ? new Response(null, { status: 404 })
        : new Response(source);
    },
  };
  for (const name of [
    "_encodeUrlPath",
    "_hookFileOperations",
    "_installBuiltinPackages",
    "_copyFileFromBase64",
    "_escapePythonString",
    "_executePyxelCommand",
  ]) {
    context[name] = loadArrowFunction(pyxelSource, name, context);
  }
  const root = "https://game.test";
  context._preloadRunScript = context._hookFileOperations(pyodide, root);
  const params = { command: "run", name: "src/game" };
  await context._executePyxelCommand(pyodide, params);
  await context._executePyxelCommand(pyodide, params);
  assert.deepEqual(requests, [`${root}/src/game.py`, `${root}/src/game.py`]);
  assert.deepEqual(seenByPython, [undefined, source]);
});

test("file hooks preserve stat's symlink option and result", () => {
  const result = {};
  const fs = {
    open() {},
    stat(path, dontFollow) {
      assert.equal(path, "/tmp/link");
      assert.equal(dontFollow, true);
      return result;
    },
  };
  const hookFileOperations = loadArrowFunction(
    pyxelSource,
    "_hookFileOperations",
    {
      window: {},
      PYXEL_WATCH_INFO_FILE: ".pyxel-watch",
      PYXEL_WORKING_DIRECTORY: "/work",
    },
  );
  hookFileOperations({ FS: fs }, ".");

  assert.equal(fs.stat("/tmp/link", true), result);
});

test("legacy page redirects preserve encoded queries and fragments", () => {
  for (const route of [
    "api-reference",
    "api-reference/cube",
    "code-maker",
    "editor-manual",
    "launcher",
    "mml-studio",
    "showcase",
    "user-guide",
    "user-guide/cube",
  ]) {
    const source = fs.readFileSync(
      path.join(__dirname, "..", "..", "wasm", route, "index.html"),
      "utf8",
    );
    const destinations = [];
    vm.runInNewContext(source.match(/<script>([\s\S]*?)<\/script>/)[1], {
      location: {
        search: "?lang=ja&ref=a%2Fb",
        hash: "#entry",
        replace: (value) => destinations.push(value),
      },
    });
    assert.deepEqual(
      destinations.map(
        (value) =>
          new URL(value, `https://example.test/pyxel/wasm/${route}/`).href,
      ),
      [`https://example.test/pyxel/web/${route}/?lang=ja&ref=a%2Fb#entry`],
      route,
    );
  }
});

test("MML URL codec roundtrips UTF-8 and dispatches legacy URL forms", async () => {
  const source = fs.readFileSync(
    path.join(__dirname, "..", "mml-studio", "index.html"),
    "utf8",
  );
  const legacyCalls = [];
  const context = {
    atob,
    btoa,
    Blob,
    CompressionStream,
    DecompressionStream,
    Response,
    Uint8Array,
    // lz-string owns decompression; these saved values pin the page's dispatch.
    LZString: {
      decompressFromEncodedURIComponent: (value) => {
        legacyCalls.push(value);
        if (value === "QztEO0U7Rg") return "";
        if (value === "O1QxMjUgVjcgRzQ7Ow") return "·";
        return "legacy MML";
      },
      compressToEncodedURIComponent: (text) => {
        assert.equal(text, "·");
        return "O1A";
      },
    },
  };
  vm.runInNewContext(sharedSource, context);
  for (const name of [
    "b64urlEncode",
    "compressDeflateRaw",
    "decompressDeflateRaw",
    "encodeMmlToUrl",
    "decodeMmlFromUrl",
  ])
    loadNamedFunction(source, name, context);

  const text = ["t120cdef", "", "t90gab\n", "日本語"].join(";");
  const encoded = await context.encodeMmlToUrl(text);
  assert.equal(await context.decodeMmlFromUrl(encoded), text);
  assert.deepEqual(legacyCalls, []);

  const plus =
    "C4RgTADABA9gLFAZgagKaIMYHNkbVgQ2UQBMAjE5XM1E1MrAPgsMeQPsctQG4+g";
  for (const value of [
    plus,
    plus.replaceAll("+", " "),
    "C4RgTADAxgJgpgMwNwqA",
  ]) {
    assert.equal(await context.decodeMmlFromUrl(value), "legacy MML");
    assert.equal(legacyCalls.at(-1), value);
  }
  assert.equal(legacyCalls.length, 3);

  // The original Studio joined four fields and used btoa without compression.
  assert.equal(await context.decodeMmlFromUrl("QztEO0U7Rg"), "C;D;E;F");
  assert.equal(
    await context.decodeMmlFromUrl("O1QxMjUgVjcgRzQ7Ow"),
    ";T125 V7 G4;;",
  );
});

test("MML share updates keep the newest content when compression finishes out of order", async () => {
  const source = fs.readFileSync(
    path.join(__dirname, "..", "mml-studio", "index.html"),
    "utf8",
  );
  const textareas = Array.from({ length: 4 }, () => ({ value: "" }));
  const shareUrl = {};
  const qrCodeImage = {};
  const replacedUrls = [];
  const context = {
    shareUrl,
    qrCodeImage,
    shareUrlGeneration: 0,
    shareUrlUpdateTimer: null,
    generate: (url) => ({ size: 21, toDataURL: () => `qr:${url}` }),
    document: {
      getElementById: (id) => textareas[Number(id.slice(2)) - 1],
    },
    window: {
      addEventListener() {},
      history: {
        replaceState: (_state, _title, url) => replacedUrls.push(url),
      },
    },
    location: { origin: "https://example.test", pathname: "/mml-studio/" },
    clearTimeout() {},
  };
  loadNamedFunction(source, "updateShareUrl", context);
  const pending = [];
  context.encodeMmlToUrl = (text) =>
    new Promise((resolve) => pending.push({ text, resolve }));

  textareas[0].value = "cdef";
  const old = context.updateShareUrl();
  textareas[0].value = "gab";
  const newer = context.updateShareUrl();
  assert.deepEqual(
    pending.map(({ text }) => text),
    ["cdef;;;", "gab;;;"],
  );

  pending[1].resolve("newer");
  await newer;
  const newestUrl = "https://example.test/mml-studio/?mml=newer";
  assert.equal(shareUrl.href, newestUrl);
  const newestQr = qrCodeImage.src;
  assert.equal(newestQr, `qr:${newestUrl}`);

  pending[0].resolve("older");
  await old;
  assert.equal(shareUrl.href, newestUrl);
  assert.equal(shareUrl.textContent, newestUrl);
  assert.equal(qrCodeImage.src, newestQr);
  assert.deepEqual(replacedUrls, [newestUrl]);

  const stale = context.updateShareUrl();
  textareas[0].value = "";
  await context.updateShareUrl();
  const emptyUrl = "https://example.test/mml-studio/";
  assert.equal(shareUrl.href, emptyUrl);
  const emptyQr = qrCodeImage.src;
  assert.equal(emptyQr, `qr:${emptyUrl}`);

  pending[2].resolve("stale");
  await stale;
  assert.equal(shareUrl.href, emptyUrl);
  assert.equal(qrCodeImage.src, emptyQr);
  assert.deepEqual(replacedUrls, [newestUrl, emptyUrl]);
});

test("runtime resets serialize requests and discard previous input and tracebacks", async () => {
  const tasks = [];
  const stderrTasks = new Set();
  let stderr;
  const events = [];
  const errors = [];
  const pending = ["/tmp/previous.txt"];
  let initialized = true;
  let finishSuspend;
  const suspended = new Promise((resolve) => {
    finishSuspend = resolve;
  });
  const audioContext = {
    state: "running",
    async suspend() {
      events.push("suspend");
      await suspended;
      this.state = "suspended";
    },
    resume() {
      this.state = "running";
    },
  };
  const pyodide = {
    setStderr({ batched }) {
      stderr = batched;
    },
    _module: {
      SDL2: { audioContext },
      _emscripten_cancel_main_loop() {},
    },
    runPython(code) {
      if (code.includes("pyxel._reset_statics()")) {
        assert.deepEqual(pending, []);
        initialized = false;
        events.push("reset");
      } else if (code === "start application") {
        // init requires reset_statics between two application launches.
        assert.equal(initialized, false);
        initialized = true;
        events.push("start");
      }
    },
  };
  const context = {
    window: {
      pyxelContext: {
        initialized: true,
        pyodide,
        params: { command: "run", script: "start application" },
        resetPromise: null,
      },
    },
    document: { getElementById: () => null },
    setTimeout(callback, delay) {
      if (delay === 100) {
        stderrTasks.add(callback);
        return callback;
      }
      return tasks.push(callback);
    },
    clearTimeout: (callback) => stderrTasks.delete(callback),
    PYXEL_WORKING_DIRECTORY: "/work",
    _pendingDroppedFiles: pending,
    _displayFatalErrorOverlay: (error) => errors.push(error),
    _displayErrorOverlay: (error) => errors.push(error),
    _addVirtualGamepad() {},
    _preloadRunScript() {},
  };
  for (const name of [
    "_copyFileFromBase64",
    "_installBuiltinPackages",
    "_executePyxelCommand",
    "_resetPyxel",
  ]) {
    context[name] = loadArrowFunction(pyxelSource, name, context);
  }
  context.window.pyxelContext.clearPythonError = loadArrowFunction(
    pyxelSource,
    "_hookPythonError",
    context,
  )(pyodide);
  stderr("Traceback (most recent call last):");
  stderr("ValueError: previous application");
  const reset = loadNamedFunction(pyxelSource, "resetPyxel", context);
  let firstDone = false;
  let secondDone = false;
  const first = reset().then(() => {
    firstDone = true;
  });
  const second = reset().then(() => {
    secondDone = true;
  });
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(
    tasks.length,
    1,
    "the second reset must not enter audio teardown",
  );
  assert.equal(firstDone, false);
  assert.equal(secondDone, false);

  tasks.shift()();
  await new Promise((resolve) => setImmediate(resolve));
  assert.deepEqual(events, ["suspend"]);
  stderr("ValueError: previous application during audio drain");
  finishSuspend();
  await Promise.all([first, second]);
  assert.deepEqual(events, ["suspend", "reset", "start", "reset", "start"]);
  for (const callback of stderrTasks) callback();
  stderrTasks.clear();
  assert.deepEqual(errors, []);
  stderr("Traceback (most recent call last):");
  stderr("ValueError: new application");
  for (const callback of stderrTasks) callback();
  assert.deepEqual(errors, [
    "Traceback (most recent call last):\nValueError: new application\n",
  ]);
  assert.equal(firstDone, true);
  assert.equal(secondDone, true);
  assert.equal(context.window.pyxelContext.resetPromise, null);
});

test("a queued reset preserves fatal reload recovery", async () => {
  for (const failDuringSuspend of [false, true]) {
    const context = {
      window: { pyxelContext: { initialized: true, hasFatalError: false } },
      document: { getElementById: () => null },
      setTimeout: (callback) => callback(),
      PYXEL_WORKING_DIRECTORY: "/work",
      _executePyxelCommand: async () => calls.push("start"),
      location: { reload: () => calls.push("reload") },
      _displayFatalErrorOverlay(error) {
        calls.push(error.message);
        context.window.pyxelContext.hasFatalError = true;
      },
    };
    const calls = [];
    context.window.pyxelContext.clearPythonError = () => {};
    context.window.pyxelContext.pyodide = {
      _module: {
        _emscripten_cancel_main_loop() {},
        SDL2: {
          audioContext: {
            state: "running",
            async suspend() {
              context._displayFatalErrorOverlay(new Error("reset failed"));
            },
          },
        },
      },
      runPython() {
        if (!failDuringSuspend) throw new Error("reset failed");
      },
    };
    context._resetPyxel = loadArrowFunction(
      pyxelSource,
      "_resetPyxel",
      context,
    );
    const reset = loadNamedFunction(pyxelSource, "resetPyxel", context);
    await Promise.all([reset(), reset()]);
    assert.deepEqual(calls, ["reset failed", "reload"]);
    assert.equal(context.window.pyxelContext.resetPromise, null);
  }
});
