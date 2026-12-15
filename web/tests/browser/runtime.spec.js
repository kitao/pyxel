const { execFileSync } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");
const { test, expect } = require("@playwright/test");

const settings = fs.readFileSync(
  path.resolve(__dirname, "../../../crates/pyxel-core/src/settings.rs"),
  "utf8",
);
const version = settings.match(/^pub const VERSION: &str = "([^"]+)";$/m)[1];

test.use({ serviceWorkers: "block" });

test("runtime resets scripts before and after Pyxel initialization", async ({
  page,
  baseURL,
}) => {
  test.setTimeout(60_000);
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
  });

  // Exercise the built runtime with the same verified Pyodide files served locally.
  await page.route("https://kitao.dev/pyxel/pyodide/**", async (route) => {
    const url = new URL(new URL(route.request().url()).pathname, baseURL);
    const response = await route.fetch({ url: url.href });
    await route.fulfill({ response });
  });
  const noInit = "import js\njs.window.runtimeExecutions += 1";
  await page.route("**/pyxel/runtime-reset-test.html", (route) =>
    route.fulfill({
      contentType: "text/html",
      body: `<!doctype html>
<html lang="en"><head><title>Runtime reset test</title>
<script src="/pyxel/${version}/pyxel.js"></script>
<script>window.runtimeExecutions = 0;</script>
</head>

<body><pyxel-run script="${noInit}"></pyxel-run></body></html>`,
    }),
  );
  await page.goto("/pyxel/runtime-reset-test.html");
  await expect(page.locator("#pyxel-prompt")).toBeVisible();
  await page.locator("#canvas").click();
  await expect
    .poll(() => page.evaluate(() => window.runtimeExecutions))
    .toBe(1);

  const reset = async (script) => {
    await page.evaluate(async (source) => {
      window.pyxelContext.params.script = source;
      await resetPyxel();
    }, script);
    expect(await page.evaluate(() => window.pyxelContext.hasFatalError)).toBe(
      false,
    );
    await expect(page.locator("#pyxel-error-overlay")).toHaveCount(0);
  };
  await reset(noInit);
  await expect
    .poll(() => page.evaluate(() => window.runtimeExecutions))
    .toBe(2);
  await reset("");

  const game = `import pyxel
pyxel.init(32, 32)
pyxel.run(lambda: None, lambda: pyxel.cls(3))`;
  const expectFrames = async () => {
    await expect
      .poll(() =>
        page.evaluate(() =>
          window.pyxelContext.pyodide.runPython("pyxel.frame_count"),
        ),
      )
      .toBeGreaterThan(1);
    expect(
      await page.evaluate(() =>
        window.pyxelContext.pyodide.runPython("pyxel.pget(0, 0)"),
      ),
    ).toBe(3);
  };
  await reset(game);
  await expectFrames();
  expect(
    await page.evaluate(() =>
      window.pyxelContext.pyodide.runPython("pyxel.VERSION"),
    ),
  ).toBe(version);

  await reset(noInit);
  await expect
    .poll(() => page.evaluate(() => window.runtimeExecutions))
    .toBe(3);
  await reset(game);
  await expectFrames();
  expect(errors).toEqual([]);
});

// The Showcase exercises source changes without replacing a released wheel.
for (const caught of [false, true]) {
  test(`Web flip ${caught ? "can be caught without changing state" : "reports its unsupported operation"}`, async ({
    page,
    baseURL,
  }) => {
    const script = caught
      ? `import pyxel

def reject_flip():
    try:
        pyxel.flip()
    except RuntimeError as exc:
        assert type(exc) is RuntimeError
        assert str(exc) == "pyxel.flip is not supported on Pyxel Web"
    else:
        raise AssertionError("flip returned")

reject_flip()
pyxel.init(32, 32)
pyxel.cls(1)
reject_flip()
assert pyxel.frame_count == 0
assert pyxel.pget(0, 0) == 1
pyxel.run(lambda: None, lambda: pyxel.cls(3))`
      : `import pyxel
pyxel.init(32, 32)
pyxel.cls(1)
pyxel.flip()`;
    const errors = await startDevelopmentRuntime(page, baseURL, script);

    if (caught) {
      await expect
        .poll(() =>
          page.evaluate(() =>
            window.pyxelContext.pyodide?.runPython("pyxel.frame_count"),
          ),
        )
        .toBeGreaterThan(1);
      expect(
        await page.evaluate(() =>
          window.pyxelContext.pyodide.runPython("pyxel.pget(0, 0)"),
        ),
      ).toBe(3);
      await expect(page.locator("#pyxel-error-overlay")).toHaveCount(0);
      expect(errors).toEqual([]);
    } else {
      const diagnostic =
        "RuntimeError: pyxel.flip is not supported on Pyxel Web";
      await expect(page.locator("#pyxel-error-overlay")).toContainText(
        diagnostic,
      );
      expect(errors).toHaveLength(1);
      expect(errors[0]).toContain(diagnostic);
      expect(errors[0]).toContain("Traceback (most recent call last):");
      expect(errors[0]).not.toContain("unreachable");
      expect(
        await page.evaluate(() =>
          window.pyxelContext.pyodide.runPython("pyxel.frame_count"),
        ),
      ).toBe(0);
      expect(
        await page.evaluate(() =>
          window.pyxelContext.pyodide.runPython("6 * 7"),
        ),
      ).toBe(42);
    }
    expect(await page.evaluate(() => window.pyxelContext.hasFatalError)).toBe(
      false,
    );
  });
}

test("a stationary mouse tracks the resized screen", async ({
  page,
  baseURL,
}) => {
  await page.setViewportSize({ width: 640, height: 480 });
  const errors = await startDevelopmentRuntime(
    page,
    baseURL,
    `import pyxel
pyxel.init(64, 48)
pyxel.run(lambda: None, lambda: pyxel.cls(0))`,
  );
  const mousePosition = () =>
    page.evaluate(() =>
      window.pyxelContext.pyodide.runPython(
        "str((pyxel.mouse_x, pyxel.mouse_y))",
      ),
    );

  await page.mouse.move(475, 315);
  await expect.poll(mousePosition).toBe("(47, 31)");
  await page.evaluate(() =>
    window.pyxelContext.pyodide.runPython("pyxel.resize(32, 24)"),
  );
  await expect.poll(mousePosition).toBe("(23, 15)");
  expect(errors).toEqual([]);
});

test("Web file drops reach one input frame and are cleared by reset", async ({
  page,
  baseURL,
}) => {
  const errors = await startDevelopmentRuntime(page, baseURL, "import pyxel");
  const script = `import json
from pathlib import Path

import pyxel

drop_frames = []
received = []

def update():
    files = pyxel.dropped_files
    drop_frames.append(files)
    if files:
        received.append([files, [list(Path(p).read_bytes()) for p in files]])

pyxel.init(32, 32)
pyxel.run(update, lambda: pyxel.cls(3))`;
  await page.evaluate((source) => {
    dropFileToPyxel("first.txt", Uint8Array.from([0, 128, 255]).buffer);
    dropFileToPyxel("quoted'name.txt", Uint8Array.from([1, 2]).buffer);
    window.pyxelContext.pyodide.runPython(source);
  }, script);
  await expect
    .poll(() =>
      page.evaluate(() =>
        window.pyxelContext.pyodide.runPython("len(drop_frames)"),
      ),
    )
    .toBeGreaterThan(1);
  expect(
    await page.evaluate(() =>
      JSON.parse(
        window.pyxelContext.pyodide.runPython("json.dumps(drop_frames[:2])"),
      ),
    ),
  ).toEqual([["/tmp/first.txt", "/tmp/quoted_name.txt"], []]);
  expect(
    await page.evaluate(() =>
      JSON.parse(window.pyxelContext.pyodide.runPython("json.dumps(received)")),
    ),
  ).toEqual([
    [
      ["/tmp/first.txt", "/tmp/quoted_name.txt"],
      [
        [0, 128, 255],
        [1, 2],
      ],
    ],
  ]);
  expect(
    await page.evaluate(() =>
      window.pyxelContext.pyodide.runPython(
        "not getattr(pyxel, '_dropped_files', [])",
      ),
    ),
  ).toBe(true);

  await page.evaluate(() => {
    const transfer = new DataTransfer();
    transfer.items.add(new File([Uint8Array.from([3, 4])], "native-drop.txt"));
    document.getElementById("pyxel-screen").dispatchEvent(
      new DragEvent("drop", {
        bubbles: true,
        cancelable: true,
        dataTransfer: transfer,
      }),
    );
  });
  await expect
    .poll(() =>
      page.evaluate(() =>
        window.pyxelContext.pyodide.runPython("len(received)"),
      ),
    )
    .toBe(2);
  expect(
    await page.evaluate(() =>
      JSON.parse(
        window.pyxelContext.pyodide.runPython("json.dumps(received[-1])"),
      ),
    ),
  ).toEqual([["/tmp/native-drop.txt"], [[3, 4]]]);

  await page.evaluate(async (source) => {
    window.pyxelContext.pyodide._module._emscripten_cancel_main_loop();
    dropFileToPyxel("stale.txt", new ArrayBuffer(0));
    // Finish a second file read only after the new script has started.
    let finishRead;
    const file = {
      name: "late.txt",
      arrayBuffer: () => new Promise((resolve) => (finishRead = resolve)),
    };
    const drop = Object.assign(new Event("drop", { cancelable: true }), {
      dataTransfer: { files: [file] },
    });
    document.getElementById("pyxel-screen").dispatchEvent(drop);
    window.pyxelContext.params.script = source;
    await resetPyxel();
    finishRead(new ArrayBuffer(1));
  }, script);
  await expect
    .poll(() =>
      page.evaluate(() =>
        window.pyxelContext.pyodide.runPython("len(drop_frames)"),
      ),
    )
    .toBeGreaterThan(1);
  expect(
    await page.evaluate(() =>
      JSON.parse(window.pyxelContext.pyodide.runPython("json.dumps(received)")),
    ),
  ).toEqual([]);
  expect(
    await page.evaluate(() =>
      window.pyxelContext.pyodide.runPython(
        "any(Path('/tmp', name).exists() for name in ('stale.txt', 'late.txt'))",
      ),
    ),
  ).toBe(false);
  expect(await page.evaluate(() => window.pyxelContext.hasFatalError)).toBe(
    false,
  );
  await expect(page.locator("#pyxel-error-overlay")).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("Code Maker imports dropped resources through the public input path", async ({
  page,
  baseURL,
}) => {
  const showcaseURL = process.env.PYXEL_TEST_SHOWCASE_URL;
  test.skip(!showcaseURL, "Requires the development wheel from make run-wasm.");
  test.setTimeout(60_000);
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
  });
  await useLocalPyodide(page, baseURL);
  // Include the optional palette in the project so synchronous file reads stay local.
  const project = execFileSync(
    process.env.PYTHON ?? "python",
    [
      "-c",
      `import io
import sys
import zipfile

project = io.BytesIO(sys.stdin.buffer.read())
with zipfile.ZipFile(project, "a") as archive:
    resource = next(n for n in archive.namelist() if n.endswith("my_resource.pyxres"))
    palette = resource.removesuffix(".pyxres") + ".pyxpal"
    archive.writestr(palette, "\\n".join(f"{i * 0x111111:06x}" for i in range(16)))
sys.stdout.buffer.write(project.getvalue())
`,
    ],
    {
      input: fs.readFileSync(
        path.resolve(__dirname, "../../code-maker/pyxel-project.zip"),
      ),
    },
  );
  await page.route(
    new URL("/web/code-maker/pyxel-project.zip", showcaseURL).href,
    (route) => route.fulfill({ contentType: "application/zip", body: project }),
  );

  await page.goto(new URL("/web/code-maker/", showcaseURL).href);
  await expect(page.locator("#resource-editor")).toHaveAttribute(
    "src",
    "pyxel-editor.html",
  );
  await page.locator("#resource-tab-button").click();
  const editor = page.frame({ url: /\/web\/code-maker\/pyxel-editor\.html$/ });
  await expect
    .poll(() =>
      editor.evaluate(() => window.pyxelContext?.initialized ?? false),
    )
    .toBe(true);
  await expect
    .poll(() =>
      editor.evaluate(() =>
        window.pyxelContext.pyodide.runPython("pyxel.frame_count"),
      ),
    )
    .toBeGreaterThan(1);

  const bytes = await editor.evaluate(() => {
    const pyodide = window.pyxelContext.pyodide;
    pyodide.runPython(`
import pyxel
pyxel.images[0].pset(0, 0, 11)
pyxel.save('/tmp/import.pyxres')
pyxel.images[0].pset(0, 0, 0)
`);
    return Array.from(pyodide.FS.readFile("/tmp/import.pyxres"));
  });

  await page.evaluate((data) => {
    const transfer = new DataTransfer();
    transfer.items.add(new File([Uint8Array.from(data)], "import.pyxres"));
    document.dispatchEvent(
      new DragEvent("drop", {
        bubbles: true,
        cancelable: true,
        dataTransfer: transfer,
      }),
    );
  }, bytes);
  await expect
    .poll(() =>
      editor.evaluate(() =>
        window.pyxelContext.pyodide.runPython("pyxel.images[0].pget(0, 0)"),
      ),
    )
    .toBe(11);
  expect(await editor.evaluate(() => window.pyxelContext.hasFatalError)).toBe(
    false,
  );
  await expect(
    page.frameLocator("#resource-editor").locator("#pyxel-error-overlay"),
  ).toHaveCount(0);
  expect(errors).toEqual([]);
});

async function startDevelopmentRuntime(page, baseURL, script) {
  const showcaseURL = process.env.PYXEL_TEST_SHOWCASE_URL;
  test.skip(!showcaseURL, "Requires the development wheel from make run-wasm.");
  test.setTimeout(60_000);
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
  });

  await useLocalPyodide(page, baseURL);
  const testURL = new URL("/runtime-test.html", showcaseURL).href;
  const runtimeURL = new URL("/wasm/pyxel.js", showcaseURL).href;
  await page.route(testURL, (route) =>
    route.fulfill({
      contentType: "text/html",
      body: `<!doctype html>
<html lang="en"><head><title>Runtime test</title>
<script src="${runtimeURL}"></script>
</head>

<body><pyxel-run script="${script.replaceAll('"', "&quot;")}"></pyxel-run></body></html>`,
    }),
  );
  await page.goto(testURL);
  await expect(page.locator("#pyxel-prompt")).toBeVisible();
  await page.locator("#canvas").click();
  await expect
    .poll(() => page.evaluate(() => window.pyxelContext.initialized))
    .toBe(true);
  return errors;
}

async function useLocalPyodide(page, baseURL) {
  await page.route(
    /^https:\/\/(?:kitao\.dev\/pyxel\/pyodide|cdn\.jsdelivr\.net\/pyodide)\/v[^/]+\/(?:full\/)?[^?]+$/,
    async (route) => {
      const pathname = new URL(route.request().url()).pathname.replace(
        /^\/pyodide\/(v[^/]+)\/full\//,
        "/pyxel/pyodide/$1/",
      );
      const response = await route.fetch({
        url: new URL(pathname, baseURL).href,
      });
      await route.fulfill({ response });
    },
  );
}
