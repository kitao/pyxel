import hashlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import zipfile
from importlib.machinery import SourceFileLoader
from pathlib import Path

import pytest

ROOT_DIR = Path(__file__).parents[2]


@pytest.fixture(autouse=True)
def isolated_git(monkeypatch):
    # Inherited variables such as GIT_DIR must not point the fixtures' git elsewhere.
    for name in list(os.environ):
        if name.upper().startswith("GIT_"):
            monkeypatch.delenv(name)


@pytest.fixture
def builder():
    loader = SourceFileLoader("build_site", str(ROOT_DIR / "scripts" / "build_site"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def test_release_uses_tagged_bytes_and_excludes_legacy_pages(builder, tmp_path):
    repository = tmp_path / "repository"
    runtime = repository / "wasm"
    runtime.mkdir(parents=True)
    wheel = "pyxel-2.9.9-cp311-abi3-emscripten_5_0_3_wasm32.whl"
    (runtime / "pyxel.js").write_text(f'const PYXEL_WHEEL_PATH = "{wheel}";\n')
    (runtime / "pyxel.css").write_text("body { color: white; }\n")
    (runtime / "import_hook.py").write_text("# Import hook\n")
    (runtime / "images").mkdir()
    (runtime / "images/logo.png").write_bytes(b"tagged image")
    (runtime / "launcher").mkdir()
    (runtime / "launcher/index.html").write_text("legacy redirect")
    with zipfile.ZipFile(runtime / wheel, "w") as archive:
        archive.writestr(
            "pyxel-2.9.9.dist-info/METADATA", "Name: pyxel\nVersion: 2.9.9\n"
        )
    subprocess.run(["git", "init", "-q", str(repository)], check=True)
    subprocess.run(["git", "-C", str(repository), "add", "wasm"], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(repository),
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "-qm",
            "Release fixture",
        ],
        check=True,
    )
    subprocess.run(["git", "-C", str(repository), "tag", "v2.9.9"], check=True)
    (runtime / "pyxel.js").write_text("unreleased working copy")
    output = tmp_path / "site"
    assert builder.copy_release(repository, "v2.9.9", output) == "2.9.9"
    assert (
        output / "2.9.9/pyxel.js"
    ).read_text() == f'const PYXEL_WHEEL_PATH = "{wheel}";\n'
    assert (output / "2.9.9" / wheel).read_bytes() == (runtime / wheel).read_bytes()
    assert (output / "2.9.9/images/logo.png").read_bytes() == b"tagged image"
    assert not (output / "2.9.9/launcher").exists()


def test_rewrite_separates_live_runtime_from_copyable_versioned_snippets(builder):
    source = (
        '<head><script src="https://cdn.jsdelivr.net/gh/kitao/pyxel/wasm/pyxel.js"></script></head>\n'
        "<body><script>const snippet = '<script src=\"https://cdn.jsdelivr.net/gh/kitao/pyxel@v2.9.9/wasm/pyxel.js\"><\\/script>';</script>\n"
        '<pyxel-run root="../../../../python/pyxel/examples/cube"></pyxel-run>\n'
        '<pyxel-run root="../../../python/pyxel/examples"></pyxel-run>\n'
        '<img src="../../../docs/images/demo.gif"><img src="../../wasm/images/logo.png"></body>'
        '<script>const palette = "../../docs/pyxel.gpl";</script>'
        '<iframe src="pyxel-screen.html"></iframe>'
        '<script>resourceEditor.src = "pyxel-editor.html";</script>'
        "<script>const source = `https://kitao.dev/pyxel/launcher/source/${repo}`;</script>"
        '<a href="https://github.com/kitao/pyxel/blob/main/python/pyxel/examples/01_hello_pyxel.py">Launcher input</a>'
    )
    result = builder.rewrite_urls(source, "2.9.9", html=True, current_version="3.0.0")
    assert '<head><script src="/pyxel/3.0.0/pyxel.js">' in result
    assert 'src="https://kitao.dev/pyxel/2.9.9/pyxel.js"' in result
    assert 'root="/pyxel/assets/examples/cube"' in result
    assert 'root="/pyxel/assets/examples"' in result
    assert 'src="/pyxel/assets/images/demo.gif"' in result
    assert 'src="/pyxel/3.0.0/images/logo.png"' in result
    assert '"/pyxel/assets/pyxel.gpl"' in result
    assert '<iframe src="pyxel-screen">' in result
    assert 'resourceEditor.src = "pyxel-editor"' in result
    assert "`/pyxel/launcher/source/${repo}`" in result
    assert (
        'href="https://github.com/kitao/pyxel/blob/main/python/pyxel/examples/01_hello_pyxel.py"'
        in result
    )


def test_canonical_page_omits_legacy_redirect_and_preserves_other_scripts(
    builder, tmp_path
):
    source = tmp_path / "source.html"
    redirect = '<script data-legacy-redirect>\nconst legacy = "/pyxel/web/";\n</script>'
    content = '<script>const title = "Pyxel";</script><title>Pyxel</title>'
    source.write_text(f"<head>\n{redirect}\n{content}</head>")
    output = tmp_path / "site/pyxel/index.html"
    builder.copy_page(source, output, "3.0.1", "3.0.1")
    assert output.read_text() == f"<head>\n{content}</head>"
    assert redirect in source.read_text()
    builder.verify_links(tmp_path / "site")


def test_link_check_covers_json_rendered_images_and_directory_escapes(
    builder, tmp_path
):
    page = tmp_path / "pyxel/user-guide"
    page.mkdir(parents=True)
    (page / "index.html").write_text(
        '<a href="#section">OK</a><script src="https://example.org/a.js"></script>'
    )
    (page / "user-guide.json").write_text(
        '{"text": "<img src=\\"images/missing.png\\">"}'
    )
    with pytest.raises(ValueError, match="images/missing.png"):
        builder.verify_links(tmp_path)
    (page / "images").mkdir()
    (page / "images/missing.png").write_bytes(b"image")
    builder.verify_links(tmp_path)
    (page / "index.html").write_text('<a href="../../../outside.html">outside</a>')
    with pytest.raises(ValueError, match="outside.html"):
        builder.verify_links(tmp_path)


def test_link_check_resolves_cloudflare_html_paths(builder, tmp_path):
    page = tmp_path / "pyxel/code-maker"
    page.mkdir(parents=True)
    (page / "index.html").write_text('<iframe src="pyxel-screen"></iframe>')
    (page / "pyxel-screen.html").write_text("<!doctype html><title>Runtime</title>")
    builder.verify_links(tmp_path)
    (page / "pyxel-screen.html").unlink()
    with pytest.raises(ValueError, match="pyxel-screen"):
        builder.verify_links(tmp_path)


@pytest.mark.parametrize(
    ("destination", "message"),
    [
        (".", "must not replace the repository"),
        ("..", "must not replace the repository"),
        ("dist", "must be dist/site/"),
        ("web", "must be dist/site/"),
        ("wasm", "must be dist/site/"),
    ],
)
def test_output_cannot_replace_repository_files(
    builder, tmp_path, destination, message
):
    root = tmp_path / "repository"
    root.mkdir()
    with pytest.raises(ValueError, match=message):
        builder.build_site(root / destination, ["not-a-tag"], root=root)


def test_output_guards_match_letter_case_aliases(builder, tmp_path):
    root = tmp_path / "repository"
    root.mkdir()
    alias = tmp_path / "REPOSITORY"
    if not alias.exists():
        pytest.skip("the file system distinguishes letter case")
    with pytest.raises(ValueError, match="must not replace the repository"):
        builder.build_site(alias, ["not-a-tag"], root=root)
    with pytest.raises(ValueError, match="must be dist/site/"):
        builder.build_site(alias / "web", ["not-a-tag"], root=root)


@pytest.mark.parametrize(
    "kept", ["documents", "documents/notes.txt", "documents/pyxel/README.md"]
)
def test_output_must_be_empty_or_a_previous_build(builder, tmp_path, kept):
    # A lone pyxel directory, such as another checkout, is not a previous build.
    (tmp_path / kept).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / kept).write_text("keep")
    with pytest.raises(ValueError, match="previous site build"):
        builder.build_site(tmp_path / "documents", ["not-a-tag"])
    assert (tmp_path / kept).read_text() == "keep"
    assert sorted(path.name for path in tmp_path.iterdir()) == ["documents"]


@pytest.fixture
def repository(tmp_path):
    root = tmp_path / "repository"
    (root / "web").mkdir(parents=True)
    (root / "web/index.html").write_text("home")
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    subprocess.run(["git", "-C", str(root), "add", "web"], check=True)
    return root


def test_public_sources_must_be_tracked(builder, repository):
    (repository / "web/local.js").write_text("untracked")
    assert builder.tracked_files(repository, "web") == [repository / "web/index.html"]
    with pytest.raises(ValueError, match="No public sources"):
        builder.tracked_files(repository, "web/local.js")


def test_public_sources_ignore_an_inherited_git_dir(
    builder, repository, tmp_path, monkeypatch
):
    subprocess.run(["git", "init", "-q", str(tmp_path / "other")], check=True)
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "other" / ".git"))
    assert builder.tracked_files(repository, "web") == [repository / "web/index.html"]


@pytest.mark.skipif(sys.platform == "win32", reason="symlink may require elevation")
def test_public_sources_must_not_be_symlinks(builder, repository, tmp_path):
    (repository / "web").rename(tmp_path / "elsewhere")
    (repository / "web").symlink_to(tmp_path / "elsewhere")
    with pytest.raises(ValueError, match="symlinks"):
        builder.tracked_files(repository, "web")


def test_previous_release_cannot_change_or_disappear(builder, tmp_path):
    old = tmp_path / "old/pyxel/2.9.9"
    new = tmp_path / "new/pyxel/2.9.9"
    old.mkdir(parents=True)
    new.mkdir(parents=True)
    (old / "pyxel.js").write_text("published")
    (new / "pyxel.js").write_text("changed")
    with pytest.raises(ValueError, match="2.9.9"):
        builder.verify_releases(tmp_path / "new", tmp_path / "old")
    (new / "pyxel.js").write_text("published")
    builder.verify_releases(tmp_path / "new", tmp_path / "old")
    (new / "pyxel.js").unlink()
    with pytest.raises(ValueError, match="2.9.9"):
        builder.verify_releases(tmp_path / "new", tmp_path / "old")


PREVIOUS_BUILD = {"_headers": "/pyxel*\n", "pyxel/index.html": "previous site"}


def test_external_site_with_the_same_top_level_names_is_preserved(builder, tmp_path):
    (tmp_path / "pyxel").mkdir()
    (tmp_path / "pyxel/index.html").write_text("personal site")
    (tmp_path / "_headers").write_text("/*\n  Cache-Control: no-cache\n")

    with pytest.raises(ValueError, match="previous site build"):
        builder.build_site(tmp_path, ["not-a-tag"])
    assert (tmp_path / "pyxel/index.html").read_text() == "personal site"


@pytest.mark.parametrize(
    "files",
    [
        pytest.param({}, id="empty"),
        pytest.param(PREVIOUS_BUILD, id="build"),
        pytest.param(PREVIOUS_BUILD | {"_headers": "/pyxel/*\n"}, id="original route"),
        pytest.param(
            PREVIOUS_BUILD | {".DS_Store": "Finder"},
            id="build with every top-level file and .DS_Store",
        ),
    ],
)
def test_failed_build_preserves_a_replaceable_output(builder, tmp_path, files):
    output = tmp_path / "site"
    output.mkdir()
    for name, text in files.items():
        (output / name).parent.mkdir(parents=True, exist_ok=True)
        (output / name).write_text(text)
    # The runtime tag fails after the output check accepts the output.
    with pytest.raises(ValueError, match="release tag"):
        builder.build_site(output, ["not-a-tag"])
    assert {
        path.relative_to(output).as_posix(): path.read_text()
        for path in output.rglob("*")
        if path.is_file()
    } == files
    assert sorted(path.name for path in tmp_path.iterdir()) == ["site"]


def test_finder_files_do_not_change_a_previous_release(builder, tmp_path):
    old = tmp_path / "old/pyxel/2.9.9"
    new = tmp_path / "new/pyxel/2.9.9"
    old.mkdir(parents=True)
    new.mkdir(parents=True)
    (old / "pyxel.js").write_text("published")
    (old / ".DS_Store").write_text("Finder")
    (new / "pyxel.js").write_text("published")
    builder.verify_releases(tmp_path / "new", tmp_path / "old")


def test_provisional_runtime_can_be_replaced_but_not_removed(builder, tmp_path):
    old = tmp_path / "old/pyxel/3.0.0"
    new = tmp_path / "new/pyxel/3.0.0"
    old.mkdir(parents=True)
    new.mkdir(parents=True)
    (old / "pyxel.js").write_text("provisional runtime")
    (tmp_path / "old/_headers").write_text(
        "/pyxel/3.0.0/*\n  Access-Control-Allow-Origin: *\n"
    )
    with pytest.raises(ValueError, match="3.0.0"):
        builder.verify_releases(tmp_path / "new", tmp_path / "old", "3.0.0")

    (new / "pyxel.js").write_text("replacement runtime")
    builder.verify_releases(tmp_path / "new", tmp_path / "old", "3.0.0")

    (tmp_path / "old/_headers").write_text(
        "/pyxel/3.0.0/*\n  Cache-Control: public, max-age=31536000, immutable\n"
        "  Access-Control-Allow-Origin: *\n"
    )
    with pytest.raises(ValueError, match="3.0.0"):
        builder.verify_releases(tmp_path / "new", tmp_path / "old", "3.0.0")

    (new / "pyxel.js").unlink()
    with pytest.raises(ValueError, match="3.0.0"):
        builder.verify_releases(tmp_path / "new", tmp_path / "old", "3.0.0")


@pytest.mark.parametrize("cached", [None, b"corrupt cache", b"runtime"])
def test_pyodide_distribution_checks_cache_before_reusing_it(
    builder, tmp_path, monkeypatch, cached
):
    root = tmp_path / "repository"
    (root / "web").mkdir(parents=True)
    (root / "wasm").mkdir()
    (root / "wasm/pyxel.js").write_text('const PYODIDE_VERSION = "314.0.7";\n')
    (root / "web/pyodide-files.json").write_text(
        json.dumps(
            {
                "314.0.7": {
                    "pyodide.js": {
                        "url": "https://example.invalid/pyodide.js",
                        "sha256": hashlib.sha256(b"runtime").hexdigest(),
                    }
                }
            }
        )
    )
    (root / "web/pyodide-NOTICE.txt").write_text("Upstream licenses and sources")
    cache = root / "dist/pyodide/v314.0.7/pyodide.js"
    if cached is not None:
        cache.parent.mkdir(parents=True)
        cache.write_bytes(cached)
    requests = []

    def download(url, timeout):
        requests.append(url)
        return io.BytesIO(b"runtime")

    monkeypatch.setattr(builder, "urlopen", download)
    site = tmp_path / "site"
    builder.copy_pyodide(root, site)
    assert (site / "pyodide/v314.0.7/pyodide.js").read_bytes() == b"runtime"
    assert (
        site / "pyodide/v314.0.7/NOTICE.txt"
    ).read_text() == "Upstream licenses and sources"
    assert len(requests) == (0 if cached == b"runtime" else 1)

    cache.write_bytes(b"corrupt cache")
    monkeypatch.setattr(
        builder, "urlopen", lambda *args, **kwargs: io.BytesIO(b"wrong download")
    )
    with pytest.raises(ValueError, match="checksum"):
        builder.copy_pyodide(root, site)
    assert (site / "pyodide/v314.0.7/pyodide.js").read_bytes() == b"runtime"

    (root / "wasm/pyxel.js").write_text('const PYODIDE_VERSION = "314.0.8";\n')
    with pytest.raises(ValueError, match="pinned distribution"):
        builder.copy_pyodide(root, site)


def test_previous_pyodide_release_cannot_change_or_disappear(builder, tmp_path):
    old = tmp_path / "old/pyxel/pyodide/v314.0.7"
    new = tmp_path / "new/pyxel/pyodide/v314.0.7"
    old.mkdir(parents=True)
    new.mkdir(parents=True)
    (old / "pyodide.js").write_text("published")
    (new / "pyodide.js").write_text("published")
    builder.verify_releases(tmp_path / "new", tmp_path / "old")
    (new / "pyodide.js").write_text("changed")
    with pytest.raises(ValueError, match="Pyodide release"):
        builder.verify_releases(tmp_path / "new", tmp_path / "old")
    (new / "pyodide.js").unlink()
    with pytest.raises(ValueError, match="Pyodide release"):
        builder.verify_releases(tmp_path / "new", tmp_path / "old")


def test_current_runtime_uses_tagged_bytes_after_release(builder, tmp_path):
    repository = tmp_path / "repository"
    runtime = repository / "wasm"
    runtime.mkdir(parents=True)
    settings = repository / "crates/pyxel-core/src/settings.rs"
    settings.parent.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(repository)], check=True)

    def write_runtime(version, label):
        wheel = f"pyxel-{version}-cp311-abi3-pyemscripten_2026_0_wasm32.whl"
        settings.write_text(f'pub const VERSION: &str = "{version}";\n')
        (runtime / "pyxel.js").write_text(
            f'const PYXEL_WHEEL_PATH = "{wheel}";\n// {label}\n'
        )
        (runtime / "pyxel.css").write_text("body { color: white; }\n")
        (runtime / "import_hook.py").write_text("# Import hook\n")
        with zipfile.ZipFile(runtime / wheel, "w") as archive:
            archive.writestr(
                f"pyxel-{version}.dist-info/METADATA",
                f"Name: pyxel\nVersion: {version}\n",
            )
        subprocess.run(["git", "-C", str(repository), "add", "."], check=True)
        subprocess.run(
            [
                "git",
                "-C",
                str(repository),
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.invalid",
                "commit",
                "-qm",
                label,
            ],
            check=True,
        )

    write_runtime("2.9.9", "previous release")
    subprocess.run(["git", "-C", str(repository), "tag", "v2.9.9"], check=True)
    write_runtime("3.0.0", "release candidate")
    expected = (runtime / "pyxel.js").read_bytes()
    preview = tmp_path / "preview"
    assert builder.copy_runtimes(repository, preview, ["v2.9.9"]) == (
        ["2.9.9"],
        "3.0.0",
    )
    assert (preview / "3.0.0/pyxel.js").read_bytes() == expected

    subprocess.run(["git", "-C", str(repository), "tag", "v3.0.0"], check=True)
    (runtime / "pyxel.js").write_text("later development")
    released = tmp_path / "released"
    assert builder.copy_runtimes(repository, released, ["v2.9.9"]) == (
        ["2.9.9", "3.0.0"],
        "3.0.0",
    )
    assert (released / "3.0.0/pyxel.js").read_bytes() == expected
    assert (released / "2.9.9/pyxel.js").read_bytes() == (
        preview / "2.9.9/pyxel.js"
    ).read_bytes()

    # A fresh output after the version bump must retain already hosted releases.
    write_runtime("3.0.1", "next release candidate")
    next_preview = tmp_path / "next-preview"
    assert builder.copy_runtimes(repository, next_preview) == (
        ["2.9.9", "3.0.0"],
        "3.0.1",
    )
    assert (next_preview / "3.0.0/pyxel.js").read_bytes() == expected
    assert (next_preview / "2.9.9/pyxel.js").read_bytes() == (
        preview / "2.9.9/pyxel.js"
    ).read_bytes()
    assert (next_preview / "3.0.1/pyxel.js").read_bytes() == (
        runtime / "pyxel.js"
    ).read_bytes()

    selected = tmp_path / "selected-releases"
    assert builder.copy_runtimes(repository, selected, ["v2.9.9"]) == (
        ["2.9.9"],
        "3.0.1",
    )
    assert not (selected / "3.0.0").exists()


def test_default_runtime_tags_keep_the_hosted_release_family(builder, tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(tmp_path),
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "--allow-empty",
            "-qm",
            "Tags",
        ],
        check=True,
    )
    for tag in (
        "v2.9.8",
        "v2.9.9rc1",
        "v2.9.9",
        "v2.9.10",
        "v3.0.0a2",
        "v3.0.0a10",
        "v3.0.0b1",
        "v3.0.0rc1",
        "v3.0.0",
        "v3.0.1",
        "v-next",
    ):
        subprocess.run(["git", "-C", str(tmp_path), "tag", tag], check=True)

    assert builder.default_runtime_tags(tmp_path) == [
        "v2.9.9",
        "v2.9.10",
        "v3.0.0a2",
        "v3.0.0a10",
        "v3.0.0b1",
        "v3.0.0rc1",
        "v3.0.0",
        "v3.0.1",
    ]


def test_deployment_requires_the_official_release_tags(builder, tmp_path, monkeypatch):
    official = tmp_path / "official"
    checkout = tmp_path / "checkout"
    subprocess.run(["git", "init", "-q", str(official)], check=True)
    git = ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid"]
    for tag in ("v2.9.9", "v3.0.0", "v3.0.1"):
        subprocess.run(
            [*git, "-C", official, "commit", "--allow-empty", "-qm", tag], check=True
        )
        subprocess.run([*git, "-C", official, "tag", tag], check=True)
    subprocess.run(["git", "clone", "-q", str(official), str(checkout)], check=True)
    monkeypatch.setattr(builder, "REPOSITORY_URL", str(official))
    monkeypatch.setenv("WRANGLER_COMMAND", "deploy")
    assert builder.default_runtime_tags(checkout) == ["v2.9.9", "v3.0.0", "v3.0.1"]

    git = ["git", "-C", checkout]
    subprocess.run([*git, "tag", "v03.0.0", "v3.0.0"], check=True)
    with pytest.raises(ValueError, match="release tags differ"):
        builder.default_runtime_tags(checkout)
    subprocess.run([*git, "tag", "-d", "v03.0.0"], check=True)
    subprocess.run([*git, "tag", "-d", "v3.0.0"], check=True)
    with pytest.raises(ValueError, match="release tags differ"):
        builder.default_runtime_tags(checkout)
    subprocess.run([*git, "tag", "v3.0.0", "HEAD"], check=True)
    with pytest.raises(ValueError, match="release tags differ"):
        builder.default_runtime_tags(checkout)
