const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const apiReferenceSource = fs.readFileSync(
  path.join(__dirname, "..", "api-reference", "api-reference.js"),
  "utf8",
);

test("API descriptions render documentation links while escaping literal text", () => {
  const context = vm.createContext({
    localStorage: { getItem: () => null },
  });
  vm.runInContext(
    fs.readFileSync(path.join(__dirname, "..", "shared.js"), "utf8"),
    context,
  );
  vm.runInContext(apiReferenceSource, context);
  const render = vm.runInContext("descriptionHtml", context);
  const result = render(
    "Read [A & B](https://example.com/a?x=1&y=2), then [C](https://example.com/c). <script>ignored</script>",
  );
  assert.match(result, /href="https:\/\/example.com\/a\?x=1&amp;y=2"/);
  assert.match(result, />A &amp; B<\/a>, then <a /);
  assert.ok(result.endsWith(". &lt;script&gt;ignored&lt;/script&gt;"));
  assert.equal(
    render("[unsafe](javascript:alert)"),
    "[unsafe](javascript:alert)",
  );
});

test("API search recognizes the names used in Python programs", () => {
  const context = vm.createContext({ t: (text) => text.en });
  vm.runInContext(apiReferenceSource, context);
  for (const [file, cases] of [
    [
      "api-reference.json",
      [
        ["pyxel.init", "system", "init", true],
        ["pyxel.load", "image", "Image.load", false],
        ["pyxel.Image.load", "image", "Image.load", true],
        ["pyxel.Image.rect", "image", "Image Drawing", true],
        ["Tilemap.rect", "tilemap", "Tilemap Drawing", true],
        ["Tilemap.text", "tilemap", "Tilemap Drawing", false],
      ],
    ],
    [
      "cube/api-reference.json",
      [
        ["Node.add_child", "node", "add_child", true],
        ["pyxel.cube.Node.add_child", "node", "add_child", true],
        ["pyxel.Node.add_child", "node", "add_child", false],
        ["Camera.transform", "node", "transform", false],
        ["pyxel.cube.Mat4.compose", "mat4", "Mat4.compose", true],
      ],
    ],
  ]) {
    context.reference = JSON.parse(
      fs.readFileSync(
        path.join(__dirname, "..", "api-reference", file),
        "utf8",
      ),
    );
    vm.runInContext("data = reference", context);
    const match = vm.runInContext("matchesSearch", context);
    for (const [query, id, name, expected] of cases) {
      const category = context.reference.categories.find(
        (entry) => entry.id === id,
      );
      const item = category.items.find((entry) => entry.name === name);
      assert.equal(match(category, item, query.toLowerCase()), expected, query);
    }
  }
});

test("API search keeps constants, descriptions and groups together", () => {
  const refs = {};
  const element = (attr, key) => {
    refs[attr] ??= new Map();
    const node = {
      style: { display: "" },
      tagName: ["cat-id", "cg-id"].includes(attr) ? "DETAILS" : "DIV",
      open: false,
    };
    refs[attr].set(key, node);
    return node;
  };
  const category = element("cat-id", "input");
  const groups = [];
  const chips = [];
  const descriptions = [];
  for (let i = 0; i < 2; i++) {
    const gid = `input-cg-${i}`;
    groups.push([
      element("cg-id", gid),
      element("const-grid", gid),
      element("const-section", `${gid}-s-0`),
    ]);
    chips.push(element("const-key", `${gid}-s-0-0`));
    descriptions.push({ style: { display: "" } });
    element("sec-details", `${gid}-s-0`).children = [descriptions[i]];
  }
  const noResults = new Set();
  const context = vm.createContext({
    refs,
    fixture: {
      module: "pyxel",
      categories: [
        {
          id: "input",
          collapsed: true,
          constant_groups: [
            { collapsed: true, sections: [{ constants: ["KEY_A"] }] },
            { collapsed: true, sections: [{ constants: ["MOUSE_LEFT"] }] },
          ],
        },
      ],
    },
    localStorage: { getItem: () => null },
    document: {
      getElementById: () => ({
        classList: {
          toggle: (name, enabled) =>
            enabled ? noResults.add(name) : noResults.delete(name),
        },
      }),
    },
  });
  vm.runInContext(apiReferenceSource, context);

  vm.runInContext(
    "data = fixture; Object.assign(domCache, refs); searchQuery = 'pyxel.KEY_A'; updateVisibility();",
    context,
  );
  assert.equal(chips[0].style.display, "");
  assert.equal(descriptions[0].style.display, "");
  assert.equal(chips[1].style.display, "none");
  assert.equal(descriptions[1].style.display, "none");
  assert.ok(groups[0].every((node) => node.style.display === ""));
  assert.ok(groups[1].every((node) => node.style.display === "none"));
  assert.equal(groups[0][0].open, true);
  assert.equal(category.open, true);
  assert.equal(category.style.display, "");
  assert.ok(noResults.has("hidden"));

  vm.runInContext("searchQuery = 'missing'; updateVisibility();", context);
  assert.equal(category.style.display, "none");
  assert.ok(!noResults.has("hidden"));

  vm.runInContext("searchQuery = ''; updateVisibility();", context);
  assert.ok(
    [...chips, ...descriptions, ...groups.flat(), category].every(
      (node) => node.style.display === "",
    ),
  );
  assert.ok(noResults.has("hidden"));
});

test("API reference restores the Advanced preference after reload", () => {
  const storage = new Map();
  const loadToolbar = () => {
    const elements = [];
    const context = vm.createContext({
      document: {
        getElementById: () => ({ appendChild() {} }),
        createElement: (tagName) => {
          const node = {
            tagName,
            dataset: {},
            appendChild() {},
            setAttribute() {},
            addEventListener(event, handler) {
              this[event] = handler;
            },
          };
          elements.push(node);
          return node;
        },
      },
      localStorage: {
        getItem: (key) => storage.get(key) ?? null,
        setItem: (key, value) => storage.set(key, value),
      },
      window: { addEventListener() {} },
      buildPageHeader() {},
      buildVariantSwitch() {},
    });
    vm.runInContext(apiReferenceSource, context);
    vm.runInContext(
      `
      data = { categories: [{ id: "test", items: [{ advanced: true }] }] };
      cacheDomRefs = () => {};
      updateTexts = () => {};
      updateVisibility = () => {};
      buildPage();
    `,
      context,
    );
    return elements.find((node) => node.type === "checkbox");
  };

  const first = loadToolbar();
  assert.equal(first.checked, false);

  first.checked = true;
  first.change();
  const second = loadToolbar();
  assert.equal(second.checked, true);

  second.checked = false;
  second.change();
  assert.equal(loadToolbar().checked, false);
});

test("API reference keeps working when browser storage is blocked", () => {
  const blocked = () => {
    throw new Error("Storage blocked");
  };
  const elements = [];
  const context = vm.createContext({
    document: {
      getElementById: () => ({ appendChild() {} }),
      createElement: (tagName) => {
        const node = {
          tagName,
          dataset: {},
          appendChild() {},
          setAttribute() {},
          addEventListener(event, handler) {
            this[event] = handler;
          },
        };
        elements.push(node);
        return node;
      },
    },
    localStorage: { getItem: blocked, setItem: blocked },
    window: { addEventListener() {} },
    buildPageHeader() {},
    buildVariantSwitch() {},
  });
  vm.runInContext(apiReferenceSource, context);

  vm.runInContext(
    `
    data = { categories: [{ id: "test", items: [{ advanced: true }] }] };
    cacheDomRefs = () => {};
    updateTexts = () => {};
    updateVisibility = () => {};
    buildPage();
  `,
    context,
  );
  const toggle = elements.find((node) => node.type === "checkbox");
  assert.equal(toggle.checked, false);
  toggle.checked = true;
  toggle.change();
  assert.equal(vm.runInContext("showAdvanced", context), true);
});

test("API categories expose stable targets for class links", () => {
  const elements = new Map();
  const app = { appendChild() {} };
  const context = vm.createContext({
    document: {
      getElementById: (id) => (id === "app" ? app : elements.get(id)),
      createElement: (tagName) => ({
        tagName: tagName.toUpperCase(),
        dataset: {},
        set id(value) {
          elements.set(value, this);
        },
        appendChild() {},
        setAttribute() {},
        addEventListener() {},
      }),
    },
    localStorage: { getItem: () => null },
    window: { addEventListener() {} },
    buildPageHeader() {},
    buildVariantSwitch() {},
  });
  vm.runInContext(apiReferenceSource, context);

  vm.runInContext(
    `
    data = { categories: [
      { id: "vec3", items: [] },
      { id: "camera", collapsed: true, items: [] },
    ] };
    cacheDomRefs = () => {};
    updateTexts = () => {};
    updateVisibility = () => {};
    buildPage();
  `,
    context,
  );
  assert.ok(elements.has("vec3"));
  assert.ok(elements.has("camera"));
  assert.equal(elements.get("camera").open, false);
});
