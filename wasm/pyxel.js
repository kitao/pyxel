const PYODIDE_VERSION = "314.0.8";
const PYODIDE_URL = `https://kitao.dev/pyxel/pyodide/v${PYODIDE_VERSION}/pyodide.js`;
const PYODIDE_PACKAGE_URL = `https://cdn.jsdelivr.net/pyodide/v${PYODIDE_VERSION}/full/`;
const PYXEL_WHEEL_PATH =
  "pyxel-3.0.8-cp311-abi3-pyemscripten_2026_0_wasm32.whl";
const PYXEL_LOGO_PATH = "images/pyxel_logo_76x32.png";
const TOUCH_TO_START_PATH = "images/touch_to_start_114x14.png";
const CLICK_TO_START_PATH = "images/click_to_start_114x14.png";
const GAMEPAD_CROSS_PATH = "images/gamepad_cross_98x98.png";
const GAMEPAD_BUTTON_PATH = "images/gamepad_button_98x98.png";
const GAMEPAD_MENU_PATH = "images/gamepad_menu_92x26.png";
const PYXEL_WORKING_DIRECTORY = "/pyxel_working_directory";
const PYXEL_WATCH_INFO_FILE = ".pyxel_watch_info";
const IMPORT_HOOK_PATH = "import_hook.py";

const VIRTUAL_GAMEPAD_UP = 0;
const VIRTUAL_GAMEPAD_DOWN = 1;
const VIRTUAL_GAMEPAD_LEFT = 2;
const VIRTUAL_GAMEPAD_RIGHT = 3;
const VIRTUAL_GAMEPAD_A = 4;
const VIRTUAL_GAMEPAD_B = 5;
const VIRTUAL_GAMEPAD_X = 6;
const VIRTUAL_GAMEPAD_Y = 7;
const VIRTUAL_GAMEPAD_START = 8;
const VIRTUAL_GAMEPAD_BACK = 9;

// Custom elements

class PyxelBaseElement extends HTMLElement {
  attributeChangedCallback(name, _oldValue, newValue) {
    this[name] = newValue;
  }
}

class PyxelRunElement extends PyxelBaseElement {
  static get observedAttributes() {
    return ["root", "name", "script", "packages", "gamepad"];
  }

  connectedCallback() {
    _launchPyxelFromElement({
      command: "run",
      root: this.root,
      name: this.name,
      script: this.script,
      packages: this.packages,
      gamepad: this.gamepad,
    });
  }
}

class PyxelPlayElement extends PyxelBaseElement {
  static get observedAttributes() {
    return ["root", "name", "packages", "gamepad"];
  }

  connectedCallback() {
    _launchPyxelFromElement({
      command: "play",
      root: this.root,
      name: this.name,
      packages: this.packages,
      gamepad: this.gamepad,
    });
  }
}

class PyxelEditElement extends PyxelBaseElement {
  static get observedAttributes() {
    return ["root", "name", "editor"];
  }

  connectedCallback() {
    _launchPyxelFromElement({
      command: "edit",
      root: this.root,
      name: this.name,
      editor: this.editor,
    });
  }
}

const _launchPyxelFromElement = (params) => {
  launchPyxel(params).catch(_displayFatalErrorOverlay);
};

const _registerCustomElements = () => {
  window.customElements.define("pyxel-run", PyxelRunElement);
  window.customElements.define("pyxel-play", PyxelPlayElement);
  window.customElements.define("pyxel-edit", PyxelEditElement);
};

// Public API

async function launchPyxel(params) {
  const pyxelVersion = PYXEL_WHEEL_PATH.split("-")[1];
  const pyodideVersion = PYODIDE_URL.match(/v([\d.]+)\//)[1];
  console.log(`Launch Pyxel ${pyxelVersion} with Pyodide ${pyodideVersion}`);
  console.log(params);

  _suppressTouchZoomGestures();
  _allowGamepadConnection();

  const canvas = await _createScreenElements();
  const pyodide = await _loadPyodideAndPyxel(canvas);

  window.pyxelContext.clearPythonError = _hookPythonError(pyodide);
  _preloadRunScript = _hookFileOperations(
    pyodide,
    params.root || ".",
    params._moduleRoot,
  );
  await _waitForInput();

  window.pyxelContext.initialized = true;
  window.pyxelContext.canvas = canvas;
  window.pyxelContext.pyodide = pyodide;
  window.pyxelContext.params = params;
  window.pyxelContext.hasFatalError = false;

  try {
    await _executePyxelCommand(pyodide, params);
  } catch (error) {
    _displayFatalErrorOverlay(error);
  }
}

async function resetPyxel() {
  const context = window.pyxelContext;
  context.dropGeneration++;
  const previous = context.resetPromise ?? Promise.resolve();
  const pending = previous.then(_resetPyxel);
  context.resetPromise = pending;
  try {
    await pending;
  } finally {
    if (context.resetPromise === pending) {
      context.resetPromise = null;
    }
  }
}

function dropFileToPyxel(name, data) {
  if (!window.pyxelContext.initialized) {
    return;
  }
  const path = `/tmp/${name.replace(/[^a-zA-Z0-9._-]/g, "_")}`;
  const pyodide = window.pyxelContext.pyodide;
  pyodide.FS.writeFile(path, new Uint8Array(data));
  // Older wheels still use the editor's legacy Python input path.
  if (
    pyodide.runPython(
      "import pyxel; getattr(pyxel, '_supports_file_drop_events', False)",
    )
  ) {
    _pendingDroppedFiles.push(path);
  } else {
    pyodide.runPython(
      `import pyxel; pyxel._dropped_files = getattr(pyxel, '_dropped_files', []) + ['${path}']`,
    );
  }
}

// Shared runtime state and input workarounds

window.pyxelContext = {
  resolveInput: null,
  initialized: false,
  canvas: null,
  pyodide: null,
  params: null,
  hasFatalError: false,
  clearPythonError: null,
  resetPromise: null,
  dropGeneration: 0,
};

const _pendingDroppedFiles = [];

// Rust drains file drops after clearing the previous frame's input.
const _readDroppedFile = () => _pendingDroppedFiles.shift();

let _virtualGamepadHeldButtons = 0;
let _virtualGamepadPendingButtons = 0;
const _virtualGamepadContacts = new Map();

// Rust reads once per frame; retain short presses until that frame observes them.
const _readVirtualGamepadBitmask = () => {
  const bits = _virtualGamepadHeldButtons | _virtualGamepadPendingButtons;
  _virtualGamepadPendingButtons = 0;
  for (const contact of _virtualGamepadContacts.values()) {
    contact.observedButtons = contact.buttons;
  }
  return bits;
};

// Safari emits Arrow key events with location=3 (numpad), which Emscripten
// does not recognize. Re-dispatch them with location=0 (standard).
if (
  /safari/i.test(navigator.userAgent) &&
  !/chrome/i.test(navigator.userAgent)
) {
  const fixArrowEvent = (e) => {
    if (e.isTrusted && e.location === 3 && e.key.startsWith("Arrow")) {
      e.stopImmediatePropagation();
      e.preventDefault();
      document.dispatchEvent(
        new KeyboardEvent(e.type, {
          key: e.key,
          code: e.code,
          location: 0,
          keyCode: e.keyCode,
          repeat: e.repeat,
          ctrlKey: e.ctrlKey,
          shiftKey: e.shiftKey,
          altKey: e.altKey,
          metaKey: e.metaKey,
          bubbles: true,
          cancelable: true,
        }),
      );
    }
  };
  document.addEventListener("keydown", fixArrowEvent, true);
  document.addEventListener("keyup", fixArrowEvent, true);
}

// Preserve browser-reported characters by scancode because Emscripten SDL2
// otherwise maps non-US layouts through a US-layout table.
const _scanCorrection = {};

// SDL scancodes for printable ASCII keys (USB HID usage codes)
const _CODE_TO_SCANCODE = {
  KeyA: 4,
  KeyB: 5,
  KeyC: 6,
  KeyD: 7,
  KeyE: 8,
  KeyF: 9,
  KeyG: 10,
  KeyH: 11,
  KeyI: 12,
  KeyJ: 13,
  KeyK: 14,
  KeyL: 15,
  KeyM: 16,
  KeyN: 17,
  KeyO: 18,
  KeyP: 19,
  KeyQ: 20,
  KeyR: 21,
  KeyS: 22,
  KeyT: 23,
  KeyU: 24,
  KeyV: 25,
  KeyW: 26,
  KeyX: 27,
  KeyY: 28,
  KeyZ: 29,
  Digit1: 30,
  Digit2: 31,
  Digit3: 32,
  Digit4: 33,
  Digit5: 34,
  Digit6: 35,
  Digit7: 36,
  Digit8: 37,
  Digit9: 38,
  Digit0: 39,
  Space: 44,
  Minus: 45,
  Equal: 46,
  BracketLeft: 47,
  BracketRight: 48,
  Backslash: 49,
  Semicolon: 51,
  Quote: 52,
  Backquote: 53,
  Comma: 54,
  Period: 55,
  Slash: 56,
};

document.addEventListener(
  "keydown",
  (e) => {
    if (
      e.key.length === 1 &&
      !e.shiftKey &&
      !e.ctrlKey &&
      !e.altKey &&
      !e.metaKey
    ) {
      const scancode = _CODE_TO_SCANCODE[e.code];
      if (scancode !== undefined) {
        _scanCorrection[scancode] = e.key.charCodeAt(0);
      }
    }
  },
  true,
);

// Initialization

const _initialize = () => {
  _setIcon();
  _setStyleSheet();
  _registerCustomElements();
  _hookGlobalErrors();
};

const _scriptDir = (() => {
  for (const script of document.getElementsByTagName("script")) {
    const match = script.src.match(/(^|.*\/)pyxel\.js(?:[?#].*)?$/);
    if (match) return match[1];
  }
  return "";
})();

const _setIcon = () => {
  const iconLink = document.createElement("link");
  iconLink.rel = "icon";
  iconLink.href = `${_scriptDir}images/pyxel_icon_64x64.ico`;
  document.head.appendChild(iconLink);
};

const _setStyleSheet = () => {
  const styleSheetLink = document.createElement("link");
  styleSheetLink.rel = "stylesheet";
  styleSheetLink.href = `${_scriptDir}pyxel.css`;
  document.head.appendChild(styleSheetLink);
};

const _hookGlobalErrors = () => {
  window.addEventListener("error", (e) => {
    _displayFatalErrorOverlay(e.error || e.message || e);
  });
  window.addEventListener("unhandledrejection", (e) => {
    _displayFatalErrorOverlay(e.reason || e);
  });
};

const _allowGamepadConnection = () => {
  window.addEventListener("gamepadconnected", (e) => {
    console.log(`Connected '${e.gamepad.id}'`);
  });
};

const _suppressTouchZoomGestures = () => {
  let meta = document.querySelector('meta[name="viewport"]');
  if (!meta) {
    meta = document.createElement("meta");
    meta.name = "viewport";
    document.head.appendChild(meta);
  }
  meta.content =
    "width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no";

  const pinchHandler = (e) => {
    if (e.touches && e.touches.length > 1) {
      e.preventDefault();
    }
  };
  document.addEventListener("touchstart", pinchHandler, { passive: false });
  document.addEventListener("touchmove", pinchHandler, { passive: false });
};

// Screen elements

const _setMinWidthFromRatio = (selector, screenSize) => {
  const elem = document.querySelector(selector);
  if (!elem) {
    return;
  }
  const minWidthRatio = parseFloat(
    getComputedStyle(elem).getPropertyValue("--min-width-ratio"),
  );
  elem.style.minWidth = `${screenSize * minWidthRatio}px`;
};

const _updateScreenElementsSize = () => {
  const pyxelScreen = document.querySelector("div#pyxel-screen");
  const { width, height } = pyxelScreen.getBoundingClientRect();
  const screenSize = Math.max(width, height);

  _setMinWidthFromRatio("img#pyxel-logo", screenSize);
  _setMinWidthFromRatio("img#pyxel-prompt", screenSize);
  _setMinWidthFromRatio("img#pyxel-gamepad-cross", screenSize);
  _setMinWidthFromRatio("img#pyxel-gamepad-button", screenSize);
  _setMinWidthFromRatio("img#pyxel-gamepad-menu", screenSize);
  _addVirtualGamepad._invalidateRects?.();
};

const _loadImage = (image, src) => {
  return new Promise((resolve, reject) => {
    const cleanup = () => {
      image.removeEventListener("load", onLoad);
      image.removeEventListener("error", onError);
    };
    const onLoad = () => {
      cleanup();
      resolve();
    };
    const onError = () => {
      cleanup();
      reject(new Error(`Failed to load image: ${src}`));
    };

    image.addEventListener("load", onLoad, { once: true });
    image.addEventListener("error", onError, { once: true });
    image.src = src;
  });
};

const _createScreenElements = async () => {
  let pyxelScreen = document.querySelector("div#pyxel-screen");
  if (!pyxelScreen) {
    pyxelScreen = document.createElement("div");
    pyxelScreen.id = "pyxel-screen";
    if (!document.body) {
      document.body = document.createElement("body");
    }
    document.body.appendChild(pyxelScreen);
  }

  pyxelScreen.oncontextmenu = (e) => e.preventDefault();
  if (!window._pyxelResizeListenerAttached) {
    let resizeTimer;
    window.addEventListener("resize", () => {
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(_updateScreenElementsSize, 100);
    });
    window._pyxelResizeListenerAttached = true;
  }

  pyxelScreen.addEventListener("dragover", (e) => {
    e.preventDefault();
    e.dataTransfer.dropEffect = "copy";
  });
  pyxelScreen.addEventListener("drop", async (e) => {
    e.preventDefault();
    const file = e.dataTransfer.files?.[0];
    const context = window.pyxelContext;
    if (!file || context.resetPromise) return;
    const generation = context.dropGeneration;
    const buffer = await file.arrayBuffer();
    if (generation === context.dropGeneration) {
      dropFileToPyxel(file.name, buffer);
    }
  });

  const sdl2Canvas = document.createElement("canvas");
  sdl2Canvas.id = "canvas";
  sdl2Canvas.tabIndex = -1;
  pyxelScreen.appendChild(sdl2Canvas);

  const logoImage = document.createElement("img");
  logoImage.id = "pyxel-logo";
  logoImage.alt = "Pyxel";
  logoImage.tabIndex = -1;
  await _loadImage(logoImage, `${_scriptDir}${PYXEL_LOGO_PATH}`);
  // Let the browser finish processing the image load before sizing.
  await new Promise((resolve) => setTimeout(resolve, 50));
  pyxelScreen.appendChild(logoImage);
  _updateScreenElementsSize();
  return sdl2Canvas;
};

// Pyodide loading

const _loadScript = async (scriptSrc) => {
  const script = document.createElement("script");
  script.src = scriptSrc;
  const firstScript = document.getElementsByTagName("script")[0];
  await new Promise((resolve, reject) => {
    script.addEventListener("load", resolve, { once: true });
    script.addEventListener(
      "error",
      () => reject(new Error(`Failed to load ${scriptSrc}`)),
      { once: true },
    );
    firstScript.parentNode.insertBefore(script, firstScript);
  });
};

const _fetchAsset = async (url, name) => {
  const response = await fetch(url);
  if (!response.ok) {
    throw new Error(`Failed to fetch ${name}: ${response.status}`);
  }
  return response;
};

const _loadPyodideAndPyxel = async (canvas) => {
  // Prefetch the wheel and import hook during runtime initialization so
  // pyodide.loadPackage can reuse the wheel response from the HTTP cache.
  const wheelUrl = `${_scriptDir}${PYXEL_WHEEL_PATH}`;
  const wheelPrefetch = _fetchAsset(wheelUrl, PYXEL_WHEEL_PATH).then(
    (response) => response.arrayBuffer(),
  );
  const importHookFetch = _fetchAsset(
    `${_scriptDir}${IMPORT_HOOK_PATH}`,
    IMPORT_HOOK_PATH,
  );
  // Attach handlers before bootstrap can fail; the original promises retain
  // their rejection state for the normal await points below.
  void wheelPrefetch.catch(() => {});
  void importHookFetch.catch(() => {});

  await _loadScript(PYODIDE_URL);
  const pyodide = await loadPyodide({ packageBaseUrl: PYODIDE_PACKAGE_URL });
  // Keep Pyodide from treating Emscripten's main-loop unwind as a fatal error.
  pyodide._api._skip_unwind_fatal_error = true;
  pyodide.canvas.setCanvas2D(canvas);

  await wheelPrefetch;
  await pyodide.loadPackage(wheelUrl);

  const fs = pyodide.FS;
  fs.mkdir(PYXEL_WORKING_DIRECTORY);
  fs.chdir(PYXEL_WORKING_DIRECTORY);

  const response = await importHookFetch;
  const code = await response.text();
  pyodide.runPython(code);
  return pyodide;
};

// Error handling

const _hookPythonError = (pyodide) => {
  let errorText = "";
  let flushTimer = null;

  pyodide.setStderr({
    batched: (msg) => {
      if (window.pyxelContext.hasFatalError) return;
      if (!flushTimer && !msg.startsWith("Traceback")) return;
      pyodide._module._emscripten_cancel_main_loop();
      errorText += `${msg}\n`;

      if (!flushTimer) {
        // Batch stderr lines for 100 ms so a multi-line traceback shows as one overlay.
        flushTimer = setTimeout(() => {
          _displayErrorOverlay(errorText);
          errorText = "";
          flushTimer = null;
        }, 100);
      }
    },
  });

  return () => {
    clearTimeout(flushTimer);
    errorText = "";
    flushTimer = null;
  };
};

const _displayErrorOverlay = (message) => {
  console.error(message);
  const pyxelScreen = document.getElementById("pyxel-screen");
  if (!pyxelScreen) return;
  let overlay = document.getElementById("pyxel-error-overlay");
  if (!overlay) {
    overlay = document.createElement("pre");
    overlay.id = "pyxel-error-overlay";
    Object.assign(overlay.style, {
      position: "absolute",
      top: "10px",
      left: "12px",
      right: "12px",
      bottom: "10px",
      zIndex: 1000,
      margin: "0",
      padding: "8px",
      boxSizing: "border-box",
      overflow: "auto",
      background: "rgba(0,0,0,0.7)",
      color: "#fff",
      fontSize: "12px",
    });
    pyxelScreen.appendChild(overlay);
  }

  overlay.textContent = message;
  overlay.scrollTop = overlay.scrollHeight;
};

const _formatUnknownError = (error) => {
  if (!error) {
    return "Unknown error";
  }
  if (typeof error === "string") {
    return error;
  }
  const summary =
    error.name == null && error.message == null
      ? `Error: ${String(error)}`
      : Error.prototype.toString.call(error);
  const stack = String(error.stack || "");
  if (!summary) return stack || "Unknown error";
  if (
    stack === summary ||
    stack.startsWith(`${summary}\n`) ||
    stack.startsWith(`${summary}\r\n`)
  ) {
    return stack;
  }
  return stack ? `${summary}\n${stack}` : summary;
};

const _displayFatalErrorOverlay = (error) => {
  window.pyxelContext.hasFatalError = true;
  window.pyxelContext.clearPythonError?.();
  _displayErrorOverlay(_formatUnknownError(error));
};

// File operations

let _preloadRunScript;

const _encodeUrlPath = (path) =>
  path.split("/").map(encodeURIComponent).join("/");

// Mirror requested files from the hosting page into Pyodide's filesystem.
const _hookFileOperations = (pyodide, root, moduleRoot) => {
  const fs = pyodide.FS;

  const createDirs = (absPath, isFile) => {
    const dirs = absPath.split("/");
    dirs.shift();
    if (isFile) {
      dirs.pop();
    }

    let path = "";
    for (const dir of dirs) {
      path += `/${dir}`;
      if (!fs.analyzePath(path).exists) {
        fs.mkdir(path, 0o777);
      }
    }
  };

  let missingStartupFile;
  const resolveFile = (path) => {
    if (path.startsWith("<") || path.endsWith(PYXEL_WATCH_INFO_FILE)) {
      return;
    }
    if (!path.startsWith("/")) {
      path = `${fs.cwd()}/${path}`;
    }

    const parts = [];
    for (const part of path.split("/")) {
      if (part === "..") {
        parts.pop();
      } else if (part && part !== ".") {
        parts.push(part);
      }
    }
    path = `/${parts.join("/")}`;
    if (!path.startsWith(`${PYXEL_WORKING_DIRECTORY}/`)) {
      return;
    }

    path = path.slice(PYXEL_WORKING_DIRECTORY.length + 1);
    const srcPath = `${root}/${_encodeUrlPath(path)}`;
    const dstPath = `${PYXEL_WORKING_DIRECTORY}/${path}`;
    if (dstPath === missingStartupFile || fs.analyzePath(dstPath).exists) {
      return;
    }

    console.log(`Attempting to fetch '${path}'`);
    return { path, srcPath, dstPath };
  };

  const writeFile = ({ srcPath, dstPath }, bytes) => {
    createDirs(dstPath, true);
    fs.writeFile(dstPath, bytes, { encoding: "binary" });
    console.log(`Copied '${srcPath}' to '${dstPath}'`);
  };

  const copyPath = (path) => {
    const file = resolveFile(path);
    if (!file) return;

    // Python file operations need the bytes before the synchronous call returns.
    const framed = moduleRoot && /\.py$/i.test(file.path);
    const request = new XMLHttpRequest();
    request.overrideMimeType("text/plain; charset=x-user-defined");
    request.open(
      "GET",
      framed ? `${moduleRoot}/${_encodeUrlPath(file.path)}` : file.srcPath,
      false,
    );
    try {
      request.send();
    } catch {
      return;
    }
    if (request.status !== 200) {
      return;
    }
    let data = request.response;
    if (framed) {
      // The Launcher's source endpoint prefixes a NUL so the browser's BOM
      // decoder never sees the first bytes of the Python file.
      if (
        request.getResponseHeader("X-Pyxel-Source") !== "1" ||
        data.charCodeAt(0) !== 0
      ) {
        return;
      }
      data = data.slice(1);
    }
    const fileBinary = Uint8Array.from(data, (c) => c.charCodeAt(0));

    const contentType = request.getResponseHeader("Content-Type") || "";
    if (contentType.includes("text/html") && !file.path.includes(".")) {
      console.log(`Created directory '${file.dstPath}'`);
      createDirs(file.dstPath, false);
    } else {
      writeFile(file, fileBinary);
    }
  };

  // 557056 = O_RDONLY | O_LARGEFILE | O_CLOEXEC, the flag word Emscripten's
  // SDL2 passes for read-only opens.
  const O_RDONLY_STAT = 557056;
  const open = fs.open.bind(fs);
  fs.open = (path, flags, mode) => {
    if (flags === O_RDONLY_STAT) {
      copyPath(path);
    }
    return open(path, flags, mode);
  };
  const stat = fs.stat.bind(fs);
  fs.stat = (path, dontFollow) => {
    copyPath(path);
    return stat(path, dontFollow);
  };

  // Called by the Python save path to start a browser download.
  window._savePyxelFile = (filename) => {
    const a = document.createElement("a");
    a.download = filename.split(/[\\/]/).pop();
    a.href = URL.createObjectURL(
      new Blob([fs.readFile(filename)], {
        type: "application/octet-stream",
      }),
    );
    a.style.display = "none";
    document.body.appendChild(a);
    a.click();
    // Delay revocation until the click-initiated download starts.
    setTimeout(() => {
      document.body.removeChild(a);
      URL.revokeObjectURL(a.href);
    }, 2000);
  };

  // Fetch the startup script as bytes. Text XHR decodes a BOM before
  // Python can interpret the source encoding.
  return async ({ command, name }) => {
    missingStartupFile = null;
    if (command !== "run" || !name) return;
    const basename = name.split("/").pop().replace(/^\.+/, "");
    if (!basename.includes(".")) name += ".py";
    else if (!basename.toLowerCase().endsWith(".py")) return;
    const file = resolveFile(name);
    if (!file) return;
    let buffer;
    try {
      const response = await fetch(file.srcPath);
      if (response.status === 200) buffer = await response.arrayBuffer();
    } catch {}
    if (buffer) {
      writeFile(file, new Uint8Array(buffer));
    } else {
      // Let the CLI report the missing script without retrying it as text.
      missingStartupFile = file.dstPath;
    }
  };
};

// Input and startup

const _isTouchDevice = () => window.matchMedia("(pointer: coarse)").matches;

// Gate startup until the browser receives the user gesture required for audio.
const _waitForInput = async () => {
  const pyxelScreen = document.querySelector("div#pyxel-screen");
  const logoImage = document.querySelector("img#pyxel-logo");
  logoImage.remove();

  const promptImage = document.createElement("img");
  promptImage.id = "pyxel-prompt";
  promptImage.alt = "Start Pyxel";
  promptImage.role = "button";
  promptImage.tabIndex = 0;
  const promptPath = _isTouchDevice()
    ? TOUCH_TO_START_PATH
    : CLICK_TO_START_PATH;
  await _loadImage(promptImage, `${_scriptDir}${promptPath}`);
  pyxelScreen.appendChild(promptImage);
  _updateScreenElementsSize();

  await new Promise((resolve) => {
    const finish = () => {
      document.body.removeEventListener("click", finish);
      document.body.removeEventListener("touchstart", finish);
      promptImage.removeEventListener("keydown", handleKeydown);
      window.pyxelContext.resolveInput = null;
      resolve();
    };
    const handleKeydown = (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        finish();
      }
    };

    window.pyxelContext.resolveInput = finish;
    document.body.addEventListener("click", finish);
    document.body.addEventListener("touchstart", finish);
    promptImage.addEventListener("keydown", handleKeydown);
  });

  promptImage.remove();
  // Yield one task so the prompt removal renders before execution resumes.
  await new Promise((resolve) => setTimeout(resolve, 1));
};

// Virtual gamepad

const _virtualDpadButtons = [
  [VIRTUAL_GAMEPAD_RIGHT],
  [VIRTUAL_GAMEPAD_RIGHT, VIRTUAL_GAMEPAD_DOWN],
  [VIRTUAL_GAMEPAD_DOWN],
  [VIRTUAL_GAMEPAD_DOWN, VIRTUAL_GAMEPAD_LEFT],
  [VIRTUAL_GAMEPAD_LEFT],
  [VIRTUAL_GAMEPAD_LEFT, VIRTUAL_GAMEPAD_UP],
  [VIRTUAL_GAMEPAD_UP],
  [VIRTUAL_GAMEPAD_UP, VIRTUAL_GAMEPAD_RIGHT],
];
const _virtualActionButtons = [
  [VIRTUAL_GAMEPAD_B],
  [VIRTUAL_GAMEPAD_A],
  [VIRTUAL_GAMEPAD_X],
  [VIRTUAL_GAMEPAD_Y],
];

const _getVirtualGamepadButtons = (clientX, clientY, rect, control) => {
  if (rect.width <= 0 || rect.height <= 0) return 0;
  const x = (clientX - rect.left) / rect.width - 0.5;
  const y = (clientY - rect.top) / rect.height - 0.5;
  if (control === "menu") {
    // The 92-pixel menu image has a 14-pixel gap between its two buttons.
    if (Math.abs(x) > 7 / 92) {
      return 1 << (x >= 0 ? VIRTUAL_GAMEPAD_START : VIRTUAL_GAMEPAD_BACK);
    }
    return 0;
  }

  // The central quarter matches the cross center and the gap between buttons.
  if (x ** 2 + y ** 2 <= 0.125 ** 2) {
    return 0;
  }
  const buttons =
    control === "cross" ? _virtualDpadButtons : _virtualActionButtons;
  const angle = Math.atan2(y, x);
  const sector =
    Math.floor(
      (angle * buttons.length) / (2 * Math.PI) + buttons.length + 0.5,
    ) % buttons.length;
  let bits = 0;
  for (const button of buttons[sector]) bits |= 1 << button;
  return bits;
};

// Add touch controls and keep their hit areas stable across resets.
const _addVirtualGamepad = (mode) => {
  if (mode !== "enabled" || !_isTouchDevice()) {
    return;
  }
  if (
    document.getElementById("pyxel-gamepad-cross") ||
    document.getElementById("pyxel-gamepad-button") ||
    document.getElementById("pyxel-gamepad-menu")
  ) {
    return;
  }

  // Reserve vertical space for the touch controls.
  document.querySelector("canvas#canvas").style.height = "80%";
  const pyxelScreen = document.querySelector("div#pyxel-screen");

  const createGamepadElement = (id, path) => {
    const img = document.createElement("img");
    img.id = id;
    img.alt = "";
    img.src = `${_scriptDir}${path}`;
    img.tabIndex = -1;
    img.draggable = false;
    img.onload = _updateScreenElementsSize;
    pyxelScreen.appendChild(img);
    return img;
  };

  const gamepadCrossImage = createGamepadElement(
    "pyxel-gamepad-cross",
    GAMEPAD_CROSS_PATH,
  );
  const gamepadButtonImage = createGamepadElement(
    "pyxel-gamepad-button",
    GAMEPAD_BUTTON_PATH,
  );
  const gamepadMenuImage = createGamepadElement(
    "pyxel-gamepad-menu",
    GAMEPAD_MENU_PATH,
  );

  const contacts = _virtualGamepadContacts;
  let cachedRects = null;
  const invalidateRects = () => {
    cachedRects = null;
  };
  _addVirtualGamepad._invalidateRects = invalidateRects;
  window.addEventListener("resize", invalidateRects);
  window.addEventListener("scroll", invalidateRects, true);

  const releaseContacts = () => {
    contacts.clear();
    _virtualGamepadHeldButtons = 0;
    _virtualGamepadPendingButtons = 0;
  };
  window.addEventListener("blur", releaseContacts);
  window.addEventListener("pagehide", releaseContacts);
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) releaseContacts();
  });

  const touchHandler = (e) => {
    const rects = cachedRects ?? {
      cross: gamepadCrossImage.getBoundingClientRect(),
      button: gamepadButtonImage.getBoundingClientRect(),
      menu: gamepadMenuImage.getBoundingClientRect(),
    };
    // Retry incomplete bounds as the images load; each loaded control still works.
    if (
      !cachedRects &&
      Object.values(rects).every((rect) => rect.width > 0 && rect.height > 0)
    ) {
      cachedRects = rects;
    }

    let handled = false;
    if (e.type === "touchstart") {
      for (const touch of e.changedTouches) {
        // Match the image stacking order when the menu overlaps a pad corner.
        for (const [control, rect] of Object.entries(rects).reverse()) {
          if (
            rect.width > 0 &&
            rect.height > 0 &&
            touch.clientX >= rect.left &&
            touch.clientX <= rect.right &&
            touch.clientY >= rect.top &&
            touch.clientY <= rect.bottom
          ) {
            // Keep the control assigned until this particular finger is lifted.
            contacts.set(touch.identifier, {
              control,
              buttons: 0,
              observedButtons: 0,
            });
            break;
          }
        }
      }
    }

    const activeIds = new Set(
      Array.from(e.touches, (touch) => touch.identifier),
    );
    for (const [id, contact] of contacts) {
      handled = true;
      if (!activeIds.has(id)) {
        if (e.type === "touchend") {
          _virtualGamepadPendingButtons |=
            contact.buttons & ~contact.observedButtons;
        }
        contacts.delete(id);
      }
    }

    _virtualGamepadHeldButtons = 0;
    for (const touch of e.touches) {
      const contact = contacts.get(touch.identifier);
      if (contact) {
        contact.buttons = _getVirtualGamepadButtons(
          touch.clientX,
          touch.clientY,
          rects[contact.control],
          contact.control,
        );
        _virtualGamepadHeldButtons |= contact.buttons;
      }
    }
    if (handled && e.cancelable) e.preventDefault();
  };

  document.addEventListener("touchstart", touchHandler, { passive: false });
  document.addEventListener("touchmove", touchHandler, { passive: false });
  document.addEventListener("touchend", touchHandler, { passive: false });
  document.addEventListener("touchcancel", touchHandler, { passive: false });
};

// Command execution

const _resetPyxel = async () => {
  if (!window.pyxelContext.initialized) {
    return;
  }
  if (window.pyxelContext.hasFatalError) {
    location.reload();
    return;
  }

  try {
    window.pyxelContext.pyodide.runPython(`
      import pyxel
      pyxel.quit()
    `);

    const audioContext =
      window.pyxelContext.pyodide?._module?.SDL2?.audioContext;
    if (audioContext && audioContext.state === "running") {
      // Drain pending audio callbacks before suspending the context.
      await new Promise((resolve) => setTimeout(resolve, 50));
      await audioContext.suspend();
    }

    if (window.pyxelContext.hasFatalError) return;

    const pyodide = window.pyxelContext.pyodide;
    pyodide._module._emscripten_cancel_main_loop();
    window.pyxelContext.clearPythonError();
    document.getElementById("pyxel-error-overlay")?.remove();
    _pendingDroppedFiles.length = 0;

    pyodide.runPython(`
      import importlib
      import os
      import shutil
      import sys
      import tempfile
      from types import ModuleType

      import pyxel

      pyxel._dropped_files = []
      pyxel._reset_statics()

      work_dir = "${PYXEL_WORKING_DIRECTORY}"
      temp_dir = tempfile.gettempdir()
      mods = [
          n
          for n, m in list(sys.modules.items())
          if getattr(m, "__file__", "")
          and os.path.abspath(m.__file__).startswith((work_dir + "/", temp_dir + "/"))
      ] + ["__main__"]

      for n in mods:
          try:
              del sys.modules[n]
          except BaseException:
              pass
      importlib.invalidate_caches()
      sys.modules["__main__"] = ModuleType("__main__")

      os.chdir("/")
      if os.path.exists(temp_dir):
          shutil.rmtree(temp_dir)
      os.makedirs(temp_dir, exist_ok=True)

      if os.path.exists(work_dir):
          shutil.rmtree(work_dir)
      os.makedirs(work_dir, exist_ok=True)
      os.chdir(work_dir)
    `);

    await _executePyxelCommand(pyodide, window.pyxelContext.params);

    setTimeout(() => {
      if (audioContext && audioContext.state === "suspended") {
        audioContext.resume();
      }
    }, 0);
  } catch (error) {
    _displayFatalErrorOverlay(error);
  }
};

const _escapePythonString = (s) => JSON.stringify(s).slice(1, -1);

const _installBuiltinPackages = async (pyodide, packages) => {
  if (!packages) {
    return;
  }
  await pyodide.loadPackage(packages.split(","));
};

const _copyFileFromBase64 = (pyodide, name, base64) => {
  if (!name || !base64) {
    return;
  }
  const filename = `${PYXEL_WORKING_DIRECTORY}/${name}`;
  const binary = Uint8Array.from(atob(base64), (c) => c.charCodeAt(0));
  pyodide.FS.writeFile(filename, binary, { encoding: "binary" });
};

const _executePyxelCommand = async (pyodide, params) => {
  if (params.command === "run" || params.command === "play") {
    await _installBuiltinPackages(pyodide, params.packages);
    _addVirtualGamepad(params.gamepad);
  }

  _copyFileFromBase64(pyodide, params.name, params.base64);
  await _preloadRunScript(params);

  let pythonCode = "";
  switch (params.command) {
    case "run":
      if (params.name) {
        pythonCode = `
          import pyxel.cli
          pyxel.cli.run_python_script("${_escapePythonString(params.name)}")
        `;
      } else if (params.script) {
        pythonCode = params.script;
      }
      break;

    case "play":
      pythonCode = `
        import pyxel.cli
        pyxel.cli.play_pyxel_app("${_escapePythonString(params.name)}")
      `;
      break;

    case "edit":
      if (!window._pyxelEditKeyHandler) {
        window._pyxelEditKeyHandler = (e) => {
          if ((e.ctrlKey || e.metaKey) && e.key === "s") {
            e.preventDefault();
          }
        };
        document.addEventListener("keydown", window._pyxelEditKeyHandler);
      }
      params.name ||= "";
      params.editor ||= "";
      pythonCode = `
        import pyxel.cli
        pyxel.cli.edit_pyxel_resource("${_escapePythonString(params.name)}", "${_escapePythonString(params.editor)}")
      `;
      break;
  }

  try {
    pyodide.runPython(pythonCode);
  } catch (error) {
    if (error?.name === "PythonError") {
      _displayErrorOverlay(error.message);
    } else {
      _displayFatalErrorOverlay(error);
    }
  }
};

_initialize();
