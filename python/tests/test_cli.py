import base64
import multiprocessing
import os
import py_compile
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
import pyxel
import pyxel.cli
from _assertions import raises_exact  # type: ignore[reportMissingImports]

# Public CLI command tests


class TestCliDispatcher:
    def test_no_args_prints_version_and_usage(self, capsys, monkeypatch):
        monkeypatch.setattr(sys, "argv", ["pyxel"])
        pyxel.cli.cli()
        out = capsys.readouterr().out
        assert f"Pyxel {pyxel.VERSION}" in out
        assert "usage:" in out
        assert "pyxel run" in out
        assert "pyxel package" in out

    def test_unknown_command_exits_with_error(self, capsys, monkeypatch):
        monkeypatch.setattr(sys, "argv", ["pyxel", "nonexistent"])
        with pytest.raises(SystemExit) as exc_info:
            pyxel.cli.cli()
        assert exc_info.value.code == 1
        out = capsys.readouterr().out
        assert "invalid command: 'nonexistent'" in out
        assert "usage:" in out

    def test_too_few_arguments_exits_with_error(self, capsys, monkeypatch):
        monkeypatch.setattr(sys, "argv", ["pyxel", "run"])
        with pytest.raises(SystemExit) as exc_info:
            pyxel.cli.cli()
        assert exc_info.value.code == 1
        out = capsys.readouterr().out
        assert "invalid number of parameters" in out
        assert "pyxel run" in out

    def test_too_many_arguments_exits_with_error(self, capsys, monkeypatch):
        monkeypatch.setattr(sys, "argv", ["pyxel", "run", "a.py", "b.py"])
        with pytest.raises(SystemExit) as exc_info:
            pyxel.cli.cli()
        assert exc_info.value.code == 1
        out = capsys.readouterr().out
        assert "invalid number of parameters" in out


class TestRunCommand:
    def test_missing_file_exits_with_error(self, capsys, tmp_path):
        missing = tmp_path / "nope.py"
        with pytest.raises(SystemExit) as exc_info:
            pyxel.cli.run_python_script(str(missing))
        assert exc_info.value.code == 1
        assert capsys.readouterr().out == f"no such file: '{missing}'\n"

    def test_non_py_file_rejected(self, capsys):
        with pytest.raises(SystemExit) as exc_info:
            pyxel.cli.run_python_script("foo.txt")
        assert exc_info.value.code == 1
        assert capsys.readouterr().out == "'run' command only accepts .py files\n"


class TestWatchCommand:
    def test_file_changes_restart_after_a_syntax_error(
        self, tmp_path, monkeypatch, capfd
    ):
        app_dir = tmp_path / "app"
        app_dir.mkdir()
        script = app_dir / "main.py"
        result_file = tmp_path / "result.txt"
        source = (
            "from pathlib import Path\n"
            f"Path({str(result_file)!r}).write_text('started')\n"
        )
        script.write_text(source + "import time\ntime.sleep(30)\n", encoding="utf-8")

        monkeypatch.setenv(pyxel.WATCH_STATE_FILE_ENV, "")
        monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
        children_before = set(multiprocessing.active_children())
        deadline = time.monotonic() + 10
        stage = 0
        errors = ""

        def advance(_interval):
            nonlocal stage, errors
            time.sleep(0.05)
            errors += capfd.readouterr().err
            assert time.monotonic() < deadline, (stage, errors)
            value = result_file.read_text() if result_file.exists() else ""

            if stage == 0 and value == "started":
                script.write_text("syntax error!!!\n", encoding="utf-8")
                os.utime(script, (1_000_000_000, 1_000_000_000))
                stage = 1
            elif stage == 1 and "SyntaxError" in errors:
                script.write_text(
                    source.replace("'started'", "'recovered'"), encoding="utf-8"
                )
                os.utime(script, (1_000_000_002, 1_000_000_002))
                stage = 2
            elif stage == 2 and value == "recovered":
                raise KeyboardInterrupt

        # Keep real file watching and child processes; shorten only the polling wait.
        monkeypatch.setattr(
            pyxel.cli, "time", SimpleNamespace(time=time.time, sleep=advance)
        )

        try:
            pyxel.cli.watch_and_run_python_script(str(app_dir), str(script))
        finally:
            for child in set(multiprocessing.active_children()) - children_before:
                child.terminate()
                child.join(timeout=5)

        assert stage == 2
        assert result_file.read_text() == "recovered"
        assert "stopped watching" in capfd.readouterr().out

    def test_missing_dir_exits_with_error(self, capsys, tmp_path):
        missing_dir = tmp_path / "nodir"
        script = tmp_path / "script.py"
        script.write_text("", encoding="utf-8")
        with pytest.raises(SystemExit) as exc_info:
            pyxel.cli.watch_and_run_python_script(str(missing_dir), str(script))
        assert exc_info.value.code == 1
        assert capsys.readouterr().out == f"no such directory: '{missing_dir}'\n"

    def test_missing_script_exits_with_error(self, capsys, tmp_path):
        watch_dir = tmp_path / "dir"
        watch_dir.mkdir()
        missing = tmp_path / "nope.py"
        with pytest.raises(SystemExit) as exc_info:
            pyxel.cli.watch_and_run_python_script(str(watch_dir), str(missing))
        assert exc_info.value.code == 1
        assert capsys.readouterr().out == f"no such file: '{missing}'\n"

    def test_script_outside_dir_rejected(self, capsys, tmp_path):
        watch_dir = tmp_path / "dir"
        watch_dir.mkdir()
        outside = tmp_path / "outside.py"
        outside.write_text("", encoding="utf-8")
        with pytest.raises(SystemExit) as exc_info:
            pyxel.cli.watch_and_run_python_script(str(watch_dir), str(outside))
        assert exc_info.value.code == 1
        assert capsys.readouterr().out == "specified file is not under the directory\n"

    def test_non_py_script_rejected(self, capsys, tmp_path):
        watch_dir = tmp_path / "dir"
        watch_dir.mkdir()
        with pytest.raises(SystemExit) as exc_info:
            pyxel.cli.watch_and_run_python_script(str(watch_dir), "foo.txt")
        assert exc_info.value.code == 1
        assert capsys.readouterr().out == "'watch' command only accepts .py files\n"


class TestPyxelAppMetadata:
    @pytest.mark.parametrize(
        "read", [pyxel.cli.get_pyxel_app_metadata, pyxel.cli.play_pyxel_app]
    )
    def test_invalid_comment(self, read, tmp_path, capsys):
        app_file = tmp_path / "broken.pyxapp"
        with zipfile.ZipFile(app_file, "w") as archive:
            archive.comment = b"\xff"

        with pytest.raises(SystemExit) as exc:
            read(str(app_file))
        assert exc.value.code == 1
        assert capsys.readouterr().out == "invalid Pyxel app metadata\n"

    @pytest.mark.parametrize("newline", ["\n", "\r\n", "\r"])
    def test_nonascii_comment_before_cookie_and_c1_metadata(self, tmp_path, newline):
        source = (
            "# Café\n# coding: latin-1\n# title: Café\x85value\n# author: Me\n"
        ).replace("\n", newline)
        script = tmp_path / "main.py"
        script.write_bytes(source.encode("latin-1"))
        metadata = pyxel.cli._make_metadata_comment(script)
        assert "Café\x85value" in metadata
        assert "Me" in metadata

        app_file = tmp_path / "metadata.pyxapp"
        with zipfile.ZipFile(app_file, "w") as app:
            app.comment = metadata.encode("utf-8")
        assert pyxel.cli.get_pyxel_app_metadata(str(app_file)) == {
            "title": "Café\x85value",
            "author": "Me",
        }

    @pytest.mark.parametrize(
        ("encoding", "header", "title"),
        [
            ("utf-8", "", "日本語"),
            ("utf-8-sig", "", "日本語"),
            ("latin-1", "# coding: latin-1\n", "Café"),
            ("shift_jis", "# coding: shift_jis\n", "日本語"),
        ],
    )
    def test_encoded_startup_preserves_metadata_source_and_execution(
        self, tmp_path, monkeypatch, capsys, encoding, header, title
    ):
        app_dir = _make_app(tmp_path)
        source = (
            header + f"# title: {title}\n# author: Me\n" + f"print({title!r})\n"
        ).encode(encoding)
        (app_dir / "main.py").write_bytes(source)
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
        monkeypatch.setattr(sys, "path", sys.path.copy())

        pyxel.cli.package_pyxel_app("my_app", "my_app/main.py")
        app_file = str(tmp_path / "my_app.pyxapp")
        assert pyxel.cli.get_pyxel_app_metadata(app_file) == {
            "title": title,
            "author": "Me",
        }
        with zipfile.ZipFile(app_file) as archive:
            assert archive.read("my_app/main.py") == source
        capsys.readouterr()

        pyxel.cli.play_pyxel_app(app_file)
        assert capsys.readouterr().out.splitlines()[-1] == title

    @pytest.mark.parametrize(
        "metadata",
        [{}, {"title": "My App"}, {"author": "Me"}, {"desc": "Example"}],
    )
    def test_missing_metadata_does_not_block_packaging_or_playback(
        self, tmp_path, monkeypatch, capsys, metadata
    ):
        app_dir = _make_app(tmp_path)
        headers = "".join(f"# {key}: {value}\n" for key, value in metadata.items())
        (app_dir / "main.py").write_text(
            headers + 'print("app ran")\n', encoding="utf-8"
        )
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
        monkeypatch.setattr(sys, "path", sys.path.copy())

        pyxel.cli.package_pyxel_app("my_app", "my_app/main.py")
        app_file = str(tmp_path / "my_app.pyxapp")
        assert pyxel.cli.get_pyxel_app_metadata(app_file) == metadata
        capsys.readouterr()

        pyxel.cli.play_pyxel_app(app_file)
        assert "app ran" in capsys.readouterr().out.splitlines()

    def test_get_metadata_returns_expected_fields(self, tmp_path, monkeypatch):
        _make_app(tmp_path)
        monkeypatch.chdir(tmp_path)
        pyxel.cli.package_pyxel_app("my_app", "my_app/main.py")
        metadata = pyxel.cli.get_pyxel_app_metadata(str(tmp_path / "my_app.pyxapp"))
        assert metadata == {"title": "My App", "author": "Me"}

    def test_print_metadata_outputs_zip_comment(self, capsys, tmp_path, monkeypatch):
        _make_app(tmp_path)
        monkeypatch.chdir(tmp_path)
        pyxel.cli.package_pyxel_app("my_app", "my_app/main.py")
        capsys.readouterr()  # discard package output

        pyxel.cli.print_pyxel_app_metadata(str(tmp_path / "my_app.pyxapp"))
        out = capsys.readouterr().out
        assert "My App" in out
        assert "Me" in out


class TestEditCommand:
    @pytest.mark.parametrize(
        ("args", "expected"),
        [
            ((), ("my_resource.pyxres", "image")),
            (("custom.pyxres",), ("custom.pyxres", "image")),
            (("custom.pyxres", "music"), ("custom.pyxres", "music")),
        ],
    )
    def test_invokes_editor_app(self, monkeypatch, args, expected):
        invocations = []

        class FakeApp:
            def __init__(self, resource_file, starting_editor):
                invocations.append((resource_file, starting_editor))

        monkeypatch.setattr("pyxel.editor.App", FakeApp)
        pyxel.cli.edit_pyxel_resource(*args)
        assert invocations == [expected]


class TestBuilderCommand:
    @pytest.mark.parametrize("filename", [None, "絵", "art.PYXRES"])
    def test_builder_uses_the_launch_directory(self, filename, monkeypatch, tmp_path):
        paths = []

        class FakeApp:
            def __init__(self, path):
                self.path = path

            def run(self):
                paths.append(self.path)

        monkeypatch.setattr("pyxel.builder.app.App", FakeApp)
        monkeypatch.chdir(tmp_path)
        argv = ["pyxel", "builder"]
        if filename:
            argv.append(filename)
        monkeypatch.setattr(sys, "argv", argv)
        pyxel.cli.cli()
        expected = "絵.pyxres" if filename == "絵" else filename
        assert paths == [tmp_path / expected if expected else None]

    @pytest.mark.parametrize("filename", ["game.png", "missing/file", "folder.pyxres"])
    def test_invalid_destination_is_rejected_before_launch(
        self, filename, tmp_path, monkeypatch
    ):
        monkeypatch.chdir(tmp_path)
        (tmp_path / "folder.pyxres").mkdir()
        monkeypatch.setattr("pyxel.builder.app.App", lambda *_: pytest.fail("launched"))
        with pytest.raises(SystemExit) as exc:
            pyxel.cli.run_builder(filename)
        assert exc.value.code == 1


class TestPlayCommand:
    def test_missing_file_exits_with_error(self, capsys, tmp_path):
        missing = tmp_path / "nope.pyxapp"
        with pytest.raises(SystemExit) as exc_info:
            pyxel.cli.play_pyxel_app(str(missing))
        assert exc_info.value.code == 1
        assert capsys.readouterr().out == f"no such file: '{missing}'\n"

    def test_non_pyxapp_extension_rejected(self, capsys):
        with pytest.raises(SystemExit) as exc_info:
            pyxel.cli.play_pyxel_app("foo.txt")
        assert exc_info.value.code == 1
        assert capsys.readouterr().out == (
            f"'play' command only accepts {pyxel.APP_FILE_EXTENSION} files\n"
        )

    def test_bad_archive_is_diagnosed_before_app_execution(
        self, capsys, tmp_path, monkeypatch
    ):
        monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
        monkeypatch.setattr(sys, "path", sys.path.copy())
        app_file = tmp_path / "game.pyxapp"
        app_file.write_bytes(b"PK")
        with pytest.raises(SystemExit) as exc:
            pyxel.cli.play_pyxel_app(str(app_file))
        assert exc.value.code == 1
        assert capsys.readouterr().out == f"invalid Pyxel app archive: '{app_file}'\n"

        with zipfile.ZipFile(app_file, "w") as archive:
            archive.writestr(f"game/{pyxel.APP_STARTUP_SCRIPT_FILE}", "main.py")
            archive.writestr(
                "game/main.py", "import zipfile\nraise zipfile.BadZipFile('from game')"
            )
        with pytest.raises(zipfile.BadZipFile, match="from game"):
            pyxel.cli.play_pyxel_app(str(app_file))

    def test_missing_startup_marker_exits_with_exact_error(
        self, capsys, tmp_path, monkeypatch
    ):
        app_file = tmp_path / "empty.pyxapp"
        with zipfile.ZipFile(app_file, "w") as zf:
            zf.writestr("data.txt", "data")
        monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))

        with pytest.raises(SystemExit) as exc:
            pyxel.cli.play_pyxel_app(str(app_file))
        assert exc.value.code == 1
        assert (
            capsys.readouterr().out
            == f"no such file: '{pyxel.APP_STARTUP_SCRIPT_FILE}'\n"
        )


class TestPackage:
    def test_with_relative_paths_from_parent(self, tmp_path, monkeypatch):
        _make_app(tmp_path)
        monkeypatch.chdir(tmp_path)
        pyxel.cli.package_pyxel_app("my_app", "my_app/main.py")
        assert (tmp_path / "my_app.pyxapp").is_file()

    def test_with_relative_paths_from_app_dir(self, tmp_path, monkeypatch):
        app_dir = _make_app(tmp_path)
        monkeypatch.chdir(app_dir)
        pyxel.cli.package_pyxel_app(".", "main.py")
        assert (app_dir / "my_app.pyxapp").is_file()

    def test_with_absolute_paths(self, tmp_path, monkeypatch):
        app_dir = _make_app(tmp_path)
        monkeypatch.chdir(tmp_path)
        pyxel.cli.package_pyxel_app(str(app_dir), str(app_dir / "main.py"))
        assert (tmp_path / "my_app.pyxapp").is_file()

    def test_pyxapp_contents(self, tmp_path, monkeypatch):
        _make_app(tmp_path)
        monkeypatch.chdir(tmp_path)
        pyxel.cli.package_pyxel_app("my_app", "my_app/main.py")
        with zipfile.ZipFile(tmp_path / "my_app.pyxapp") as zf:
            names = set(zf.namelist())
        assert f"my_app/{pyxel.APP_STARTUP_SCRIPT_FILE}" in names
        assert "my_app/main.py" in names
        assert "my_app/assets/data.txt" in names

    @pytest.mark.parametrize("inside_app", [False, True])
    def test_pyxapp_keeps_nested_app_with_output_basename(
        self, inside_app, tmp_path, monkeypatch
    ):
        app_dir = _make_app(tmp_path)
        (app_dir / "assets/my_app.pyxapp").write_bytes(b"nested app")
        output_dir = app_dir if inside_app else tmp_path
        (output_dir / "my_app.pyxapp").write_bytes(b"old output")
        monkeypatch.chdir(output_dir)

        pyxel.cli.package_pyxel_app(str(app_dir), str(app_dir / "main.py"))

        with zipfile.ZipFile(output_dir / "my_app.pyxapp") as zf:
            assert zf.read("my_app/assets/my_app.pyxapp") == b"nested app"
            assert "my_app/my_app.pyxapp" not in zf.namelist()

    def test_pyxapp_excludes_output_with_different_case(self, tmp_path, monkeypatch):
        app_dir = _make_app(tmp_path)
        monkeypatch.chdir(app_dir)
        Path("MY_APP.pyxapp").write_bytes(b"previous")
        output = Path("my_app.pyxapp")
        same_output = output.is_file()
        if not same_output:
            output.hardlink_to("MY_APP.pyxapp")

        pyxel.cli.package_pyxel_app(".", "main.py")
        with zipfile.ZipFile(output) as zf:
            if same_output:
                assert "my_app/MY_APP.pyxapp" not in zf.namelist()
            else:
                assert zf.read("my_app/MY_APP.pyxapp") == b"previous"

    @pytest.mark.skipif(sys.platform == "win32", reason="symlink may require elevation")
    def test_pyxapp_keeps_input_target_of_existing_output_symlink(
        self, tmp_path, monkeypatch
    ):
        app_dir = _make_app(tmp_path)
        resource = app_dir / "assets/resource.pyxapp"
        resource.write_bytes(b"existing input")
        output = tmp_path / "my_app.pyxapp"
        output.symlink_to(resource)
        monkeypatch.chdir(tmp_path)

        pyxel.cli.package_pyxel_app(str(app_dir), str(app_dir / "main.py"))

        assert not output.is_symlink()
        assert resource.read_bytes() == b"existing input"
        with zipfile.ZipFile(output) as zf:
            assert zf.read("my_app/assets/resource.pyxapp") == b"existing input"

    @pytest.mark.skipif(sys.platform == "win32", reason="symlink may require elevation")
    def test_pyxapp_excludes_output_reached_through_directory_alias(
        self, tmp_path, monkeypatch
    ):
        app_dir = _make_app(tmp_path)
        output_dir = tmp_path / "output"
        output_dir.mkdir()
        (output_dir / "my_app.pyxapp").write_bytes(b"old output")
        (output_dir / "data.txt").write_bytes(b"linked input")
        (app_dir / "linked").symlink_to(output_dir, target_is_directory=True)
        monkeypatch.chdir(output_dir)

        pyxel.cli.package_pyxel_app(str(app_dir), str(app_dir / "main.py"))

        with zipfile.ZipFile(output_dir / "my_app.pyxapp") as zf:
            assert "my_app/linked/my_app.pyxapp" not in zf.namelist()
            assert zf.read("my_app/linked/data.txt") == b"linked input"

    @pytest.mark.skipif(sys.platform == "win32", reason="symlink may require elevation")
    def test_pyxapp_includes_linked_directory_contents(self, tmp_path, monkeypatch):
        app_dir = _make_app(tmp_path)
        shared = tmp_path / "shared"
        shared.mkdir()
        (shared / "data.txt").write_bytes(b"shared asset")
        (app_dir / "linked").symlink_to(shared, target_is_directory=True)
        monkeypatch.chdir(tmp_path)

        pyxel.cli.package_pyxel_app("my_app", "my_app/main.py")
        with zipfile.ZipFile(tmp_path / "my_app.pyxapp") as zf:
            assert zf.read("my_app/linked/data.txt") == b"shared asset"

    def test_pyxapp_excludes_dotfiles_and_hidden_assets(self, tmp_path, monkeypatch):
        app_dir = _make_app(tmp_path)
        (app_dir / ".env").write_text("TOKEN=value\n", encoding="utf-8")
        hidden_dir = app_dir / ".assets"
        hidden_dir.mkdir()
        (hidden_dir / "data.txt").write_text("hidden asset\n", encoding="utf-8")
        monkeypatch.chdir(tmp_path)

        pyxel.cli.package_pyxel_app("my_app", "my_app/main.py")

        with zipfile.ZipFile(tmp_path / "my_app.pyxapp") as zf:
            names = set(zf.namelist())
        assert f"my_app/{pyxel.APP_STARTUP_SCRIPT_FILE}" in names
        assert "my_app/.env" not in names
        assert "my_app/.assets/data.txt" not in names

    def test_pyxapp_excludes_gif_and_zip_files(self, tmp_path, monkeypatch):
        app_dir = _make_app(tmp_path)
        (app_dir / "preview.GIF").write_bytes(b"gif")
        (app_dir / "source.ZIP").write_bytes(b"zip")
        monkeypatch.chdir(tmp_path)

        pyxel.cli.package_pyxel_app("my_app", "my_app/main.py")
        with zipfile.ZipFile(tmp_path / "my_app.pyxapp") as zf:
            names = set(zf.namelist())
        assert "my_app/preview.GIF" not in names
        assert "my_app/source.ZIP" not in names

    @pytest.mark.parametrize("parent_name", ["__pycache__", "build__pycache__data"])
    def test_pyxapp_cache_filter_ignores_ancestor_names(
        self, parent_name, tmp_path, monkeypatch
    ):
        work_dir = tmp_path / parent_name
        work_dir.mkdir()
        _make_app(work_dir)
        monkeypatch.chdir(work_dir)

        pyxel.cli.package_pyxel_app("my_app", "my_app/main.py")
        with zipfile.ZipFile(work_dir / "my_app.pyxapp") as zf:
            names = set(zf.namelist())
        assert "my_app/main.py" in names
        assert "my_app/assets/data.txt" in names

    def test_pyxapp_cache_filter_matches_complete_relative_component(
        self, tmp_path, monkeypatch
    ):
        app_dir = _make_app(tmp_path)
        cache_dir = app_dir / "__pycache__"
        cache_dir.mkdir()
        (cache_dir / "ignored.pyc").write_bytes(b"cache")
        named_dir = app_dir / "build__pycache__data"
        named_dir.mkdir()
        (named_dir / "included.txt").write_text("data", encoding="utf-8")
        monkeypatch.chdir(tmp_path)

        pyxel.cli.package_pyxel_app("my_app", "my_app/main.py")
        with zipfile.ZipFile(tmp_path / "my_app.pyxapp") as zf:
            names = set(zf.namelist())
        assert "my_app/__pycache__/ignored.pyc" not in names
        assert "my_app/build__pycache__data/included.txt" in names

    def test_pyxapp_has_no_duplicate_entries(self, tmp_path, monkeypatch):
        _make_app(tmp_path)
        monkeypatch.chdir(tmp_path)
        pyxel.cli.package_pyxel_app("my_app", "my_app/main.py")
        with zipfile.ZipFile(tmp_path / "my_app.pyxapp") as zf:
            names = zf.namelist()
        assert len(names) == len(set(names)), f"duplicate entries in pyxapp: {names}"

    def test_startup_script_pointer_uses_archive_separator(self, tmp_path, monkeypatch):
        app_dir = _make_app(tmp_path)
        startup_file = app_dir / "src" / "main.py"
        startup_file.parent.mkdir()
        startup_file.write_text("", encoding="utf-8")
        monkeypatch.chdir(tmp_path)

        pyxel.cli.package_pyxel_app("my_app", "my_app/src/main.py")
        with zipfile.ZipFile(tmp_path / "my_app.pyxapp") as zf:
            pointer = zf.read(f"my_app/{pyxel.APP_STARTUP_SCRIPT_FILE}").decode("utf-8")
        assert pointer == "src/main.py"

    @pytest.mark.parametrize(
        ("directory", "script"),
        [
            ("my_app", "my_app/CAFÉ.py"),
            ("my_app", "my_app/cafe\u0301.py"),
            ("my_app", "MY_APP/café.py"),
            ("MY_APP", "my_app/café.py"),
        ],
    )
    def test_startup_marker_matches_archived_name(
        self, directory, script, tmp_path, monkeypatch
    ):
        app_dir = tmp_path / "my_app"
        app_dir.mkdir()
        (app_dir / "café.py").write_bytes(b"pass\n")
        monkeypatch.chdir(tmp_path)
        if not Path(directory).is_dir() or not Path(script).is_file():
            pytest.skip("filesystem distinguishes these spellings")

        pyxel.cli.package_pyxel_app(directory, script)
        with zipfile.ZipFile("my_app.pyxapp") as zf:
            root = Path(directory).resolve().name
            marker = zf.read(f"{root}/{pyxel.APP_STARTUP_SCRIPT_FILE}").decode()
            assert zf.read(f"{root}/{marker}") == b"pass\n"

    @pytest.mark.parametrize(
        "link",
        [
            "hard",
            pytest.param(
                "symlink",
                marks=pytest.mark.skipif(
                    sys.platform == "win32", reason="symlink may require elevation"
                ),
            ),
        ],
    )
    def test_startup_marker_keeps_the_selected_path(self, tmp_path, monkeypatch, link):
        app_dir = tmp_path / "my_app"
        (app_dir / "A").mkdir(parents=True)
        if (app_dir / "a").exists():
            pytest.skip("requires case-sensitive directory names")
        script = app_dir / "A/main.py"
        script.write_text("pass\n", encoding="utf-8")
        if link == "hard":
            (app_dir / "a").mkdir()
            (app_dir / "a/main.py").hardlink_to(script)
        else:
            (app_dir / "a").symlink_to(app_dir / "A", target_is_directory=True)
        monkeypatch.chdir(tmp_path)

        pyxel.cli.package_pyxel_app("my_app", str(script))

        with zipfile.ZipFile("my_app.pyxapp") as zf:
            marker = zf.read(f"my_app/{pyxel.APP_STARTUP_SCRIPT_FILE}").decode("utf-8")
            assert marker == "A/main.py"
            assert zf.read("my_app/a/main.py") == script.read_bytes()

    def test_preserves_existing_startup_marker(self, tmp_path, monkeypatch):
        app_dir = _make_app(tmp_path)
        setting_file = app_dir / pyxel.APP_STARTUP_SCRIPT_FILE
        setting_file.write_text("preserve-me", encoding="utf-8")
        monkeypatch.chdir(tmp_path)

        pyxel.cli.package_pyxel_app("my_app", "my_app/main.py")
        assert setting_file.read_text(encoding="utf-8") == "preserve-me"
        with zipfile.ZipFile(tmp_path / "my_app.pyxapp") as zf:
            pointer = zf.read(f"my_app/{pyxel.APP_STARTUP_SCRIPT_FILE}").decode("utf-8")
        assert pointer == "main.py"

    def test_rejects_non_py_startup_script(self, capsys, tmp_path, monkeypatch):
        app_dir = _make_app(tmp_path)
        (app_dir / "main.txt").write_text("", encoding="utf-8")
        monkeypatch.chdir(tmp_path)
        with pytest.raises(SystemExit) as exc_info:
            pyxel.cli.package_pyxel_app("my_app", "my_app/main.txt")
        assert exc_info.value.code == 1
        assert capsys.readouterr().out == "'package' command only accepts .py files\n"

    def test_rejects_startup_script_outside_app_dir(
        self, capsys, tmp_path, monkeypatch
    ):
        _make_app(tmp_path)
        outside = tmp_path / "outside.py"
        outside.write_text("", encoding="utf-8")
        monkeypatch.chdir(tmp_path)

        with pytest.raises(SystemExit) as exc_info:
            pyxel.cli.package_pyxel_app("my_app", str(outside))
        assert exc_info.value.code == 1
        assert capsys.readouterr().out == "specified file is not under the directory\n"

    @pytest.mark.parametrize(
        "startup", [".main.py", ".src/main.py", "__pycache__/main.py"]
    )
    def test_rejects_excluded_startup_script(
        self, startup, capsys, tmp_path, monkeypatch
    ):
        app_dir = tmp_path / "my_app"
        startup_file = app_dir / startup
        startup_file.parent.mkdir(parents=True)
        startup_file.write_text("", encoding="utf-8")
        monkeypatch.chdir(tmp_path)

        with pytest.raises(SystemExit) as exc_info:
            pyxel.cli.package_pyxel_app("my_app", str(Path("my_app") / startup))
        assert exc_info.value.code == 1
        assert (
            capsys.readouterr().out == "startup script is excluded from the Pyxel app\n"
        )
        assert not (tmp_path / "my_app.pyxapp").exists()

    @pytest.mark.skipif(sys.platform == "win32", reason="symlink may require elevation")
    @pytest.mark.parametrize("target", ["program.GIF", "program.zip", "my_app.pyxapp"])
    def test_rejects_excluded_startup_target(
        self, target, capsys, tmp_path, monkeypatch
    ):
        app_dir = tmp_path / "my_app"
        app_dir.mkdir()
        monkeypatch.chdir(app_dir)
        output = Path("my_app.pyxapp")
        output.write_bytes(b"previous")
        Path("main.py").symlink_to(target)
        if target != output.name:
            Path(target).write_text("pass\n", encoding="utf-8")

        with pytest.raises(SystemExit) as exc_info:
            pyxel.cli.package_pyxel_app(".", "main.py")
        assert exc_info.value.code == 1
        assert (
            capsys.readouterr().out == "startup script is excluded from the Pyxel app\n"
        )
        assert output.read_bytes() == b"previous"

    @pytest.mark.skipif(os.name == "nt", reason="paths are not valid on Windows")
    @pytest.mark.parametrize(
        "startup",
        [
            "C:/main.py",
            "src\\main.py",
            "C:main.py",
            "main\tname.py",
            "main\nname.py",
            "main\rname.py",
        ],
    )
    def test_preserves_posix_startup_path(self, startup, capsys, tmp_path, monkeypatch):
        app_dir = tmp_path / "my_app"
        startup_file = app_dir / startup
        startup_file.parent.mkdir(parents=True)
        startup_file.write_text("print('startup ran')\n", encoding="utf-8")
        monkeypatch.chdir(tmp_path)
        monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
        monkeypatch.setattr(sys, "path", sys.path[:])

        pyxel.cli.package_pyxel_app("my_app", str(Path("my_app") / startup))
        capsys.readouterr()
        pyxel.cli.play_pyxel_app("my_app.pyxapp")
        assert capsys.readouterr().out == "startup ran\n"

    def test_stdout_shows_added_files(self, capsys, tmp_path, monkeypatch):
        _make_app(tmp_path)
        monkeypatch.chdir(tmp_path)
        pyxel.cli.package_pyxel_app("my_app", "my_app/main.py")
        out = capsys.readouterr().out
        assert "added 'my_app/main.py'" in out
        assert "added 'my_app/assets/data.txt'" in out
        assert f"added 'my_app/{pyxel.APP_STARTUP_SCRIPT_FILE}'" in out

    def test_metadata_limit_counts_utf8_bytes(self, tmp_path, monkeypatch, capsys):
        monkeypatch.chdir(tmp_path)
        script = _make_app(tmp_path) / "main.py"
        prefix = "# author: Me\n# title: "
        header = prefix + "あ" * 21000
        script.write_text(header, encoding="utf-8")
        comment = pyxel.cli._make_metadata_comment(script)
        header += "x" * (zipfile.ZIP_MAX_COMMENT - len(comment.encode("utf-8")))
        script.write_text(header, encoding="utf-8")

        pyxel.cli.package_pyxel_app("my_app", str(script))
        app = Path("my_app.pyxapp")
        original = app.read_bytes()
        assert pyxel.cli.get_pyxel_app_metadata(str(app)) == {
            "author": "Me",
            "title": header.removeprefix(prefix),
        }
        capsys.readouterr()

        script.write_text(header + "x", encoding="utf-8")
        with pytest.raises(SystemExit) as exc:
            pyxel.cli.package_pyxel_app("my_app", str(script))
        assert exc.value.code == 1
        assert capsys.readouterr().out == "Pyxel app metadata is too long\n"
        assert app.read_bytes() == original

    def test_packaging_failure_preserves_existing_app(self, tmp_path, monkeypatch):
        app_dir = _make_app(tmp_path)
        monkeypatch.chdir(tmp_path)
        app_file = tmp_path / "my_app.pyxapp"
        app_file.write_bytes(b"existing app")

        def raise_on_write(*_args, **_kwargs):
            raise RuntimeError("zip write failed")

        monkeypatch.setattr(zipfile.ZipFile, "write", raise_on_write)
        with raises_exact(RuntimeError, "zip write failed"):
            pyxel.cli.package_pyxel_app("my_app", "my_app/main.py")
        assert app_file.read_bytes() == b"existing app"
        assert list(tmp_path.glob(".my_app.pyxapp.*.tmp")) == []
        assert not (app_dir / pyxel.APP_STARTUP_SCRIPT_FILE).exists()


class TestApp2exe:
    def test_missing_pyinstaller_names_the_supported_install_extra(
        self, capsys, tmp_path, monkeypatch
    ):
        app_file = tmp_path / "my_app.pyxapp"
        app_file.write_bytes(b"not used")
        monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
        monkeypatch.setattr(pyxel.cli.importlib.util, "find_spec", lambda _name: None)

        with pytest.raises(SystemExit) as exc:
            pyxel.cli.create_executable_from_pyxel_app(str(app_file))
        assert exc.value.code == 1
        assert capsys.readouterr().out == (
            "PyInstaller is not installed. Install app2exe support with: "
            'pip install "pyxel[app2exe]"\n'
        )
        assert list((tmp_path / pyxel.BASE_DIR).glob("app2exe-*")) == []

    @staticmethod
    def _write_app(app_file):
        with zipfile.ZipFile(app_file, "w") as archive:
            archive.writestr(f"app/{pyxel.APP_STARTUP_SCRIPT_FILE}", "main.py")
            archive.writestr("app/main.py", "pass")

    def test_build_artifacts_are_isolated_from_user_files(self, tmp_path, monkeypatch):
        app_file = tmp_path / "my_app.pyxapp"
        self._write_app(app_file)

        cwd = tmp_path / "work"
        cwd.mkdir()
        build_sentinel = cwd / "build" / "keep.txt"
        build_sentinel.parent.mkdir()
        build_sentinel.write_text("keep", encoding="utf-8")
        spec_sentinel = app_file.with_suffix(".spec")
        spec_sentinel.write_text("keep", encoding="utf-8")

        temp_dir = tmp_path / "temp"
        commands = []

        def run_pyinstaller(args, *, check):
            commands.append(args)
            return subprocess.CompletedProcess(args, 0)

        monkeypatch.chdir(cwd)
        monkeypatch.setattr(tempfile, "gettempdir", lambda: str(temp_dir))
        monkeypatch.setattr(
            pyxel.cli.importlib.util, "find_spec", lambda _name: object()
        )
        monkeypatch.setattr(pyxel.cli.subprocess, "run", run_pyinstaller)

        pyxel.cli.create_executable_from_pyxel_app(os.path.relpath(app_file, cwd))
        pyxel.cli.create_executable_from_pyxel_app(os.path.relpath(app_file, cwd))

        assert len(commands) == 2
        assert list((temp_dir / pyxel.BASE_DIR).iterdir()) == []
        work_dirs = []
        for command in commands:
            app2exe_dir = Path(command[command.index("--specpath") + 1])
            work_dirs.append(app2exe_dir)
            assert app2exe_dir.parent == temp_dir / pyxel.BASE_DIR
            assert app2exe_dir.name.startswith("app2exe-")
            assert command[command.index("--workpath") + 1] == str(
                app2exe_dir / "build"
            )
            add_data = command[command.index("--add-data") + 1]
            assert add_data == f"{app_file}{os.pathsep}."
            assert not app2exe_dir.exists()

        assert work_dirs[0] != work_dirs[1]
        assert build_sentinel.read_text(encoding="utf-8") == "keep"
        assert spec_sentinel.read_text(encoding="utf-8") == "keep"

    @pytest.mark.skipif(sys.platform == "win32", reason="symlink may require elevation")
    def test_symlink_name_is_preserved_in_pyinstaller_command(
        self, tmp_path, monkeypatch
    ):
        app_file = tmp_path / "real.pyxapp"
        self._write_app(app_file)
        symlink = tmp_path / "alias.pyxapp"
        symlink.symlink_to(app_file)

        command = None
        bootstrap_script = None

        def run_pyinstaller(args, *, check):
            nonlocal command, bootstrap_script
            command = args
            bootstrap_script = Path(args[-1]).read_text(encoding="utf-8")
            return subprocess.CompletedProcess(args, 0)

        monkeypatch.setattr(
            pyxel.cli.importlib.util, "find_spec", lambda _name: object()
        )
        monkeypatch.setattr(pyxel.cli.subprocess, "run", run_pyinstaller)

        pyxel.cli.create_executable_from_pyxel_app(str(symlink))
        assert command is not None
        add_data = command[command.index("--add-data") + 1]
        assert add_data == f"{symlink.absolute()}{os.pathsep}."
        assert bootstrap_script is not None
        assert "alias.pyxapp" in bootstrap_script

    def test_uppercase_extension_is_preserved_in_bootstrap(self, tmp_path, monkeypatch):
        app_file = tmp_path / "Demo.PYXAPP"
        self._write_app(app_file)
        bootstrap_script = None

        def run_pyinstaller(args, *, check):
            nonlocal bootstrap_script
            bootstrap_script = Path(args[-1]).read_text(encoding="utf-8")
            return subprocess.CompletedProcess(args, 0)

        monkeypatch.setattr(
            pyxel.cli.importlib.util, "find_spec", lambda _name: object()
        )
        monkeypatch.setattr(pyxel.cli.subprocess, "run", run_pyinstaller)

        pyxel.cli.create_executable_from_pyxel_app(str(app_file))
        assert bootstrap_script is not None
        assert "Demo.PYXAPP" in bootstrap_script
        assert "Demo.pyxapp" not in bootstrap_script

    @pytest.mark.parametrize("app_name", ["pyxel", "pathlib"])
    def test_exe_runs_with_resource(self, tmp_path, monkeypatch, app_name):
        pytest.importorskip("PyInstaller")
        monkeypatch.setenv("PYINSTALLER_CONFIG_DIR", str(tmp_path / "pyinstaller"))
        sentinel = tmp_path / "resource.success"
        monkeypatch.setenv("PYXEL_RESOURCE_SENTINEL", str(sentinel))
        app_dir = tmp_path / app_name
        (app_dir / "assets").mkdir(parents=True)
        shutil.copy(
            Path(pyxel.__file__).parent / "examples" / "assets" / "sample.pyxres",
            app_dir / "assets" / "sample.pyxres",
        )
        (app_dir / "main.py").write_text(
            "import os\n"
            "from pathlib import Path\n"
            "from xml.etree import ElementTree\n"
            "\n"
            "import pyxel\n"
            "\n"
            "assert ElementTree.fromstring('<root />').tag == 'root'\n"
            "pyxel.init(64, 64, headless=True)\n"
            'pyxel.load("assets/sample.pyxres")\n'
            'Path(os.environ["PYXEL_RESOURCE_SENTINEL"]).write_text("ok")\n'
            "\n"
            "\n"
            "def update():\n"
            "    pyxel.quit()\n"
            "\n"
            "\n"
            "def draw():\n"
            "    pyxel.cls(0)\n"
            "    pyxel.blt(0, 0, 0, 0, 0, 16, 16)\n"
            "\n"
            "\n"
            "pyxel.run(update, draw)\n",
            encoding="utf-8",
        )

        monkeypatch.chdir(tmp_path)
        pyxel.cli.package_pyxel_app(app_name, f"{app_name}/main.py")
        pyxel.cli.create_executable_from_pyxel_app(f"{app_name}.pyxapp")

        exe_name = f"{app_name}.exe" if sys.platform == "win32" else app_name
        exe = tmp_path / "dist" / app_name / exe_name
        assert exe.is_file()
        result = subprocess.run(
            [str(exe)], capture_output=True, timeout=60, check=False
        )
        assert result.returncode == 0, (
            f"exe failed rc={result.returncode}\n"
            f"stdout={result.stdout.decode(errors='replace')}\n"
            f"stderr={result.stderr.decode(errors='replace')}"
        )
        assert sentinel.read_text(encoding="utf-8") == "ok"

    def test_exe_runs_with_parent_package_dependency(self, tmp_path, monkeypatch):
        pytest.importorskip("PyInstaller")
        monkeypatch.setenv("PYINSTALLER_CONFIG_DIR", str(tmp_path / "pyinstaller"))
        sentinel = tmp_path / "parent-import.success"
        monkeypatch.setenv("PYXEL_PARENT_IMPORT_SENTINEL", str(sentinel))
        app_dir = tmp_path / "my_app"
        pkg = app_dir / "pkg"
        (pkg / "sub").mkdir(parents=True)
        (pkg / "__init__.py").write_text(
            "import sqlite3\n"
            "with sqlite3.connect(':memory:') as connection:\n"
            "    VALUE = connection.execute('select 42').fetchone()[0]\n",
            encoding="utf-8",
        )
        (app_dir / "helper.py").write_text(
            "from fractions import Fraction\nVALUE = Fraction(84, 2)\n",
            encoding="utf-8",
        )
        (pkg / "sub" / "__init__.py").write_text(
            "import helper\nVALUE = helper.VALUE\n", encoding="utf-8"
        )
        (app_dir / "main.py").write_text(
            "import os\n"
            "from pathlib import Path\n"
            "import pkg.sub\n"
            "assert pkg.VALUE == pkg.sub.VALUE == 42\n"
            "Path(os.environ['PYXEL_PARENT_IMPORT_SENTINEL']).write_text('ok')\n",
            encoding="utf-8",
        )

        monkeypatch.chdir(tmp_path)
        pyxel.cli.package_pyxel_app("my_app", "my_app/main.py")
        pyxel.cli.create_executable_from_pyxel_app("my_app.pyxapp")

        exe_name = "my_app.exe" if sys.platform == "win32" else "my_app"
        executable = tmp_path / "dist" / "my_app" / exe_name
        result = subprocess.run(
            [str(executable)], capture_output=True, timeout=60, check=False
        )
        assert result.returncode == 0, (
            f"exe failed rc={result.returncode}\n"
            f"stdout={result.stdout.decode(errors='replace')}\n"
            f"stderr={result.stderr.decode(errors='replace')}"
        )
        assert sentinel.read_text(encoding="utf-8") == "ok"

    @pytest.mark.skipif(sys.platform == "win32", reason="symlink may require elevation")
    def test_exe_runs_with_symlinked_pyxapp(self, tmp_path, monkeypatch):
        pytest.importorskip("PyInstaller")
        monkeypatch.setenv("PYINSTALLER_CONFIG_DIR", str(tmp_path / "pyinstaller"))

        sentinel = tmp_path / "alias.success"
        monkeypatch.setenv("PYXEL_ALIAS_SENTINEL", str(sentinel))
        app_dir = tmp_path / "real"
        app_dir.mkdir()
        (app_dir / "main.py").write_text(
            "import os\n"
            "from pathlib import Path\n"
            "import pyxel\n"
            "pyxel.init(16, 16, headless=True)\n"
            'Path(os.environ["PYXEL_ALIAS_SENTINEL"]).write_text("ok")\n'
            "pyxel.quit()\n",
            encoding="utf-8",
        )
        monkeypatch.chdir(tmp_path)

        pyxel.cli.package_pyxel_app("real", "real/main.py")
        Path("alias.pyxapp").symlink_to("real.pyxapp")
        pyxel.cli.create_executable_from_pyxel_app("alias.pyxapp")

        executable = tmp_path / "dist" / "alias" / "alias"
        result = subprocess.run(
            [str(executable)], capture_output=True, timeout=60, check=False
        )
        assert result.returncode == 0, (
            f"exe failed rc={result.returncode}\n"
            f"stdout={result.stdout.decode(errors='replace')}\n"
            f"stderr={result.stderr.decode(errors='replace')}"
        )
        assert sentinel.read_text(encoding="utf-8") == "ok"

    def test_missing_pyxapp_exits_with_error(self, capsys, tmp_path):
        missing = tmp_path / "nope.pyxapp"
        with pytest.raises(SystemExit) as exc_info:
            pyxel.cli.create_executable_from_pyxel_app(str(missing))
        assert exc_info.value.code == 1
        assert capsys.readouterr().out == f"no such file: '{missing}'\n"

    def test_non_pyxapp_extension_rejected(self, capsys):
        with pytest.raises(SystemExit) as exc_info:
            pyxel.cli.create_executable_from_pyxel_app("foo.txt")
        assert exc_info.value.code == 1
        assert capsys.readouterr().out == (
            f"'app2exe' command only accepts {pyxel.APP_FILE_EXTENSION} files\n"
        )

    def test_missing_startup_marker_exits_with_exact_error(
        self, capsys, tmp_path, monkeypatch
    ):
        app_file = tmp_path / "broken.pyxapp"
        with zipfile.ZipFile(app_file, "w") as archive:
            archive.writestr("app/main.py", "pass")
        monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
        monkeypatch.setattr(
            pyxel.cli.importlib.util, "find_spec", lambda _name: object()
        )

        with pytest.raises(SystemExit) as exc:
            pyxel.cli.create_executable_from_pyxel_app(str(app_file))
        assert exc.value.code == 1
        assert (
            capsys.readouterr().out
            == f"no such file: '{pyxel.APP_STARTUP_SCRIPT_FILE}'\n"
        )
        assert list((tmp_path / pyxel.BASE_DIR).iterdir()) == []


class TestApp2html:
    def test_html_embeds_pyxapp_as_base64(self, tmp_path, monkeypatch):
        _make_app(tmp_path)
        monkeypatch.chdir(tmp_path)
        pyxel.cli.package_pyxel_app("my_app", "my_app/main.py")
        pyxel.cli.create_html_from_pyxel_app("my_app.pyxapp")

        html = (tmp_path / "my_app.html").read_text(encoding="utf-8")
        assert f"https://kitao.dev/pyxel/{pyxel.VERSION}/pyxel.js" in html
        assert "launchPyxel(" in html
        assert 'command: "play"' in html
        assert 'name: "my_app.pyxapp"' in html
        assert 'gamepad: "enabled"' in html

        match = re.search(r'base64:\s*"([^"]+)"', html)
        assert match is not None, "base64 payload not found in html"
        payload = base64.b64decode(match.group(1))
        assert payload == (tmp_path / "my_app.pyxapp").read_bytes()

    @pytest.mark.skipif(sys.platform == "win32", reason="requires POSIX filenames")
    def test_html_escapes_app_name_as_javascript_string(self, tmp_path, monkeypatch):
        pyxel_app_file = tmp_path / 'bad"name\\line.pyxapp'
        pyxel_app_file.write_bytes(b"payload")
        monkeypatch.chdir(tmp_path)
        pyxel.cli.create_html_from_pyxel_app(str(pyxel_app_file))
        html = (tmp_path / 'bad"name\\line.html').read_text(encoding="utf-8")
        assert 'name: "bad\\"name\\\\line.pyxapp"' in html

    def test_documented_gamepad_removal_keeps_valid_javascript(
        self, tmp_path, monkeypatch
    ):
        node = shutil.which("node")
        if node is None:
            pytest.skip("Node.js is required to check the generated JavaScript")

        web_usage = (
            Path(__file__).resolve().parents[2] / "web/web-usage/index.html"
        ).read_text(encoding="utf-8")
        instruction = re.search(
            r"""t\("app2html_gamepad"\)\.replace\("\{0\}", chip\('([^']+)'\)\)""",
            web_usage,
        )
        assert instruction is not None

        _make_app(tmp_path)
        monkeypatch.chdir(tmp_path)
        pyxel.cli.package_pyxel_app("my_app", "my_app/main.py")
        pyxel.cli.create_html_from_pyxel_app("my_app.pyxapp")

        html = (tmp_path / "my_app.html").read_text(encoding="utf-8")
        script = re.search(r"<script>\s*(.*?)\s*</script>", html, re.DOTALL)
        assert script is not None
        assert script.group(1).count(instruction.group(1)) == 1

        result = subprocess.run(
            [node, "--check"],
            input=script.group(1).replace(instruction.group(1), ""),
            text=True,
            capture_output=True,
            check=False,
        )
        assert result.returncode == 0, result.stderr

    def test_missing_pyxapp_exits_with_error(self, capsys, tmp_path):
        missing = tmp_path / "nope.pyxapp"
        with pytest.raises(SystemExit) as exc_info:
            pyxel.cli.create_html_from_pyxel_app(str(missing))
        assert exc_info.value.code == 1
        assert capsys.readouterr().out == f"no such file: '{missing}'\n"

    def test_non_pyxapp_extension_rejected(self, capsys):
        with pytest.raises(SystemExit) as exc_info:
            pyxel.cli.create_html_from_pyxel_app("foo.txt")
        assert exc_info.value.code == 1
        assert capsys.readouterr().out == (
            f"'app2html' command only accepts {pyxel.APP_FILE_EXTENSION} files\n"
        )


class TestCopyExamples:
    def test_creates_examples_dir(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        pyxel.cli.copy_pyxel_examples()
        dst = tmp_path / "pyxel_examples"
        assert dst.is_dir()
        assert (dst / "01_hello_pyxel.py").is_file()
        assert (dst / "assets").is_dir()

    @pytest.mark.parametrize(
        "parent_name", ["package", "__pycache__", "build__pycache__data"]
    )
    def test_excludes_only_pycache_path_components(
        self, tmp_path, monkeypatch, parent_name
    ):
        package_dir = tmp_path / parent_name
        examples_dir = package_dir / "examples"
        cache_dir = examples_dir / "__pycache__"
        cache_dir.mkdir(parents=True)
        (cache_dir / "main.pyc").write_bytes(b"cache")
        (examples_dir / "main.py").write_text("import pyxel\n", encoding="utf-8")
        (examples_dir / "module__pycache__.py").write_text(
            "VALUE = 1\n", encoding="utf-8"
        )
        named_dir = examples_dir / "build__pycache__data"
        named_dir.mkdir()
        (named_dir / "data.txt").write_text("data", encoding="utf-8")
        monkeypatch.setattr(pyxel.cli, "__file__", str(package_dir / "cli.py"))
        monkeypatch.chdir(tmp_path)

        pyxel.cli.copy_pyxel_examples()
        dst = tmp_path / "pyxel_examples"
        assert (dst / "main.py").read_text(encoding="utf-8") == "import pyxel\n"
        assert (dst / "module__pycache__.py").read_text(
            encoding="utf-8"
        ) == "VALUE = 1\n"
        assert (dst / "build__pycache__data" / "data.txt").read_text(
            encoding="utf-8"
        ) == "data"
        assert list(dst.rglob("__pycache__")) == []

    def test_prints_copied_paths(self, capsys, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        pyxel.cli.copy_pyxel_examples()
        out = capsys.readouterr().out
        path = Path("pyxel_examples") / "01_hello_pyxel.py"
        assert f"copied '{path}'" in out

    def test_replaces_existing_examples_dir(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        dst = Path("pyxel_examples")
        (dst / "assets").mkdir(parents=True)
        (dst / "my_game.py").write_text("my game", encoding="utf-8")
        resource = Path("assets/jump_game.pyxres")
        (dst / resource).write_bytes(b"my edited resource")

        pyxel.cli.copy_pyxel_examples()
        src = Path(pyxel.cli.__file__).parent / "examples"
        assert (dst / resource).read_bytes() == (src / resource).read_bytes()
        assert not (dst / "my_game.py").exists()
        assert (dst / "02_jump_game.py").is_file()

    @pytest.mark.skipif(sys.platform == "win32", reason="symlink may require elevation")
    def test_does_not_copy_through_a_linked_destination(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        outside = tmp_path / "elsewhere"
        outside.mkdir()
        Path("pyxel_examples").symlink_to(outside, target_is_directory=True)

        with pytest.raises(OSError):
            pyxel.cli.copy_pyxel_examples()
        assert list(outside.iterdir()) == []


# Private helper tests


class TestErrorHelpers:
    def test_exit_with_error_prints_message_and_exits(self, capsys):
        with pytest.raises(SystemExit) as exc_info:
            pyxel.cli._exit_with_error("boom")
        assert exc_info.value.code == 1
        assert capsys.readouterr().out == "boom\n"

    def test_complete_extension_appends_missing_ext(self):
        assert pyxel.cli._complete_extension("foo", "run", ".py") == "foo.py"


class TestWatchHelpers:
    @pytest.mark.parametrize("kind", ["play", "watch"])
    def test_cleanup_keeps_live_process_files_and_removes_exited_ones(
        self, kind, tmp_path, monkeypatch
    ):
        monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
        child = subprocess.Popen(
            [sys.executable, "-c", "import sys; sys.stdin.buffer.read(1)"],
            stdin=subprocess.PIPE,
        )
        try:
            parent = tmp_path / pyxel.BASE_DIR / kind
            parent.mkdir(parents=True)
            if kind == "play":
                path = parent / f"{child.pid}_active"
                path.mkdir()
                create = pyxel.cli._create_app_dir
            else:
                path = parent / str(child.pid)
                path.touch()
                create = pyxel.cli._create_watch_state_file
            os.utime(path, (1_000_000_000, 1_000_000_000))

            create()
            assert path.exists()

            child.communicate(input=b"x", timeout=10)
            assert child.returncode == 0
            create()
            assert not path.exists()
        finally:
            if child.poll() is None:
                child.kill()
            child.wait(timeout=10)

    @pytest.mark.skipif(sys.platform == "win32", reason="symlink may require elevation")
    def test_directory_links_preserve_aliases_without_following_cycles(self, tmp_path):
        app_dir = tmp_path / "app"
        app_dir.mkdir()
        shared = tmp_path / "shared"
        shared.mkdir()
        (shared / "data.txt").write_text("data", encoding="utf-8")
        (shared / "back").symlink_to(app_dir, target_is_directory=True)
        for name in ("first", "second"):
            (app_dir / name).symlink_to(shared, target_is_directory=True)

        expected = [str(app_dir / name / "data.txt") for name in ("first", "second")]
        assert pyxel.cli._files_in_dir(app_dir) == expected
        assert sorted(pyxel.cli._timestamps_in_dir(app_dir)) == expected

    @pytest.mark.skipif(sys.platform == "win32", reason="symlink may require elevation")
    def test_timestamps_in_dir_detects_linked_file_changes(self, tmp_path):
        app_dir = tmp_path / "app"
        app_dir.mkdir()
        shared = tmp_path / "shared"
        shared.mkdir()
        (app_dir / "linked").symlink_to(shared, target_is_directory=True)
        target = shared / "data.txt"
        target.write_text("before", encoding="utf-8")
        os.utime(target, (1_000_000_000, 1_000_000_000))
        before = pyxel.cli._timestamps_in_dir(app_dir)

        target.write_text("after", encoding="utf-8")
        os.utime(target, (1_000_000_002, 1_000_000_002))
        after = pyxel.cli._timestamps_in_dir(app_dir)
        linked_file = str(app_dir / "linked" / "data.txt")
        assert before == {linked_file: 1_000_000_000}
        assert after == {linked_file: 1_000_000_002}

        target.unlink()
        assert pyxel.cli._timestamps_in_dir(app_dir) == {}

    def test_create_app_dir_tolerates_concurrent_stale_cleanup(
        self, tmp_path, monkeypatch
    ):
        monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
        monkeypatch.setattr(pyxel.cli.pyxel, "_pid_exists", lambda _pid: False)
        stale_dir = tmp_path / pyxel.BASE_DIR / "play" / "999999_stale"
        stale_dir.mkdir(parents=True)
        original_stat = Path.stat

        def remove_before_stat(path, *args, **kwargs):
            if path == stale_dir:
                shutil.rmtree(stale_dir)
                raise FileNotFoundError(stale_dir)
            return original_stat(path, *args, **kwargs)

        monkeypatch.setattr(Path, "stat", remove_before_stat)
        app_dir = Path(pyxel.cli._create_app_dir())
        assert app_dir.is_dir()

    @pytest.mark.parametrize("disappear", [False, True])
    def test_timestamps_in_dir_lists_nested_files(
        self, disappear, tmp_path, monkeypatch
    ):
        (tmp_path / "a.py").write_text("a", encoding="utf-8")
        sub = tmp_path / "sub"
        sub.mkdir()
        nested_file = sub / "b.py"
        nested_file.write_text("b", encoding="utf-8")
        original_is_file = Path.is_file

        def remove_after_is_file(path):
            is_file = original_is_file(path)
            if disappear and path == nested_file and is_file:
                path.unlink()
            return is_file

        monkeypatch.setattr(Path, "is_file", remove_after_is_file)
        result = pyxel.cli._timestamps_in_dir(str(tmp_path))
        expected = {str(tmp_path / "a.py")}
        if not disappear:
            expected.add(str(nested_file))
        assert set(result.keys()) == expected

    def test_watch_ignores_generated_bytecode(self, tmp_path, monkeypatch):
        monkeypatch.setattr(sys, "pycache_prefix", None)
        module = tmp_path / "helper.py"
        module.write_text("value = 1", encoding="utf-8")
        before = pyxel.cli._timestamps_in_dir(tmp_path)
        py_compile.compile(str(module), doraise=True)
        assert pyxel.cli._timestamps_in_dir(tmp_path) == before

    def test_timestamps_in_dir_detects_modification(self, tmp_path):
        f = tmp_path / "a.py"
        f.write_text("a", encoding="utf-8")
        os.utime(f, (1_000_000_000, 1_000_000_000))
        before = pyxel.cli._timestamps_in_dir(str(tmp_path))

        f.write_text("b", encoding="utf-8")
        os.utime(f, (1_000_000_002, 1_000_000_002))
        after = pyxel.cli._timestamps_in_dir(str(tmp_path))
        assert before == {str(f): 1_000_000_000}
        assert after == {str(f): 1_000_000_002}

    def test_create_watch_state_file_touches_pid_file(self, tmp_path, monkeypatch):
        monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
        state_file = pyxel.cli._create_watch_state_file()
        assert Path(state_file).is_file()
        assert Path(state_file).name == str(os.getpid())

    def test_create_watch_state_file_cleans_dead_process_files(
        self, tmp_path, monkeypatch
    ):
        monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
        monkeypatch.setattr(pyxel.cli.pyxel, "_pid_exists", lambda _pid: False)
        watch_dir = tmp_path / pyxel.BASE_DIR / "watch"
        watch_dir.mkdir(parents=True)
        dead_file = watch_dir / str(os.getpid() + 1)
        dead_file.touch()

        pyxel.cli._create_watch_state_file()
        assert not dead_file.exists()

    def test_create_watch_state_file_tolerates_concurrent_cleanup(
        self, tmp_path, monkeypatch
    ):
        monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
        monkeypatch.setattr(pyxel.cli.pyxel, "_pid_exists", lambda _pid: False)
        watch_dir = tmp_path / pyxel.BASE_DIR / "watch"
        watch_dir.mkdir(parents=True)
        dead_file = watch_dir / "999999"
        dead_file.touch()
        original_unlink = Path.unlink

        def remove_before_unlink(path, *args, **kwargs):
            if path == dead_file and path.exists():
                original_unlink(path)
            return original_unlink(path, *args, **kwargs)

        monkeypatch.setattr(Path, "unlink", remove_before_unlink)
        state_file = pyxel.cli._create_watch_state_file()
        assert Path(state_file).is_file()


class TestExtractPyxelAppSafety:
    @staticmethod
    def _build_zip_with_entry(zip_path, entry_name):
        with zipfile.ZipFile(zip_path, "w") as zf:
            zf.writestr(entry_name, b"malicious content")

    @pytest.mark.parametrize("suffix", ["", "/"])
    def test_invalid_startup_marker(self, suffix, tmp_path, monkeypatch, capsys):
        monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
        app_file = tmp_path / "broken.pyxapp"
        marker = pyxel.APP_STARTUP_SCRIPT_FILE
        with zipfile.ZipFile(app_file, "w") as archive:
            archive.writestr(f"app/{marker}{suffix}", b"\xff" if not suffix else b"")

        with pytest.raises(SystemExit) as exc:
            pyxel.cli.play_pyxel_app(str(app_file))
        assert exc.value.code == 1
        assert capsys.readouterr().out == f"invalid startup script marker: '{marker}'\n"

    def test_rejects_path_traversal_entry(self, capsys, tmp_path, monkeypatch):
        monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
        zip_path = tmp_path / "evil.pyxapp"
        self._build_zip_with_entry(zip_path, "../evil.txt")
        with pytest.raises(SystemExit) as exc_info:
            pyxel.cli._extract_pyxel_app(str(zip_path))
        assert exc_info.value.code == 1
        assert capsys.readouterr().out == "unsafe path in Pyxel app: '../evil.txt'\n"

    def test_rejects_absolute_path_entry(self, capsys, tmp_path, monkeypatch):
        monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
        zip_path = tmp_path / "evil.pyxapp"
        self._build_zip_with_entry(zip_path, "/etc/passwd")
        with pytest.raises(SystemExit) as exc_info:
            pyxel.cli._extract_pyxel_app(str(zip_path))
        assert exc_info.value.code == 1
        assert capsys.readouterr().out == "unsafe path in Pyxel app: '/etc/passwd'\n"

    @pytest.mark.parametrize(
        "startup_path",
        [
            "",
            "../outside.py",
            "src/../../outside.py",
            "src\\..\\..\\outside.py",
            "/tmp/outside.py",
            "C:\\outside.py",
            "\\\\server\\share\\main.py",
            "main\0.py",
            "main.py\nother.py",
            "missing.py",
        ],
    )
    def test_rejects_invalid_startup_script_pointer(
        self, startup_path, capsys, tmp_path, monkeypatch
    ):
        monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
        app_file = tmp_path / "invalid-startup.pyxapp"
        with zipfile.ZipFile(app_file, "w") as zf:
            zf.writestr(f"app/{pyxel.APP_STARTUP_SCRIPT_FILE}", startup_path)
            zf.writestr("outside.py", "VALUE = 1\n")

        with pytest.raises(SystemExit) as exc_info:
            pyxel.cli._extract_pyxel_app(str(app_file))
        assert exc_info.value.code == 1
        assert capsys.readouterr().out == (
            f"invalid startup script path in Pyxel app: {startup_path!r}\n"
        )

    @pytest.mark.skipif(os.name == "nt", reason="paths are not valid on Windows")
    @pytest.mark.parametrize(
        "startup_path", ["main\\file.py", "main\tfile.py", "main\nfile.py"]
    )
    def test_reads_posix_startup_script_pointer(
        self, startup_path, tmp_path, monkeypatch
    ):
        monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
        app_file = tmp_path / "posix.pyxapp"
        with zipfile.ZipFile(app_file, "w") as zf:
            zf.writestr(f"app/{pyxel.APP_STARTUP_SCRIPT_FILE}", startup_path)
            zf.writestr(f"app/{startup_path}", "VALUE = 42\n")

        app_dir, startup_script = pyxel.cli._extract_pyxel_app(str(app_file))
        assert startup_script == app_dir / startup_path
        assert startup_script.read_text(encoding="utf-8") == "VALUE = 42\n"

    @pytest.mark.skipif(os.name == "nt", reason="backslash is native on Windows")
    def test_reads_windows_startup_script_pointer(self, tmp_path, monkeypatch):
        monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
        app_file = tmp_path / "windows.pyxapp"
        with zipfile.ZipFile(app_file, "w") as zf:
            zf.writestr(f"app/{pyxel.APP_STARTUP_SCRIPT_FILE}", "src\\main.py")
            zf.writestr("app/src/main.py", "VALUE = 42\n")

        app_dir, startup_script = pyxel.cli._extract_pyxel_app(str(app_file))
        assert startup_script == app_dir / "src" / "main.py"
        assert startup_script.read_text(encoding="utf-8") == "VALUE = 42\n"

    @pytest.mark.parametrize("startup_path", ["src/../main.py", "src\\..\\main.py"])
    def test_reads_normalized_startup_script_inside_application(
        self, startup_path, tmp_path, monkeypatch
    ):
        monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
        app_file = tmp_path / "normalized-startup.pyxapp"
        with zipfile.ZipFile(app_file, "w") as zf:
            zf.writestr(f"app/{pyxel.APP_STARTUP_SCRIPT_FILE}", startup_path)
            zf.writestr("app/src/helper.py", "")
            zf.writestr("app/main.py", "VALUE = 42\n")

        app_dir, startup_script = pyxel.cli._extract_pyxel_app(str(app_file))
        assert app_dir.name == "app"
        assert startup_script == app_dir / "main.py"
        assert startup_script.read_text(encoding="utf-8") == "VALUE = 42\n"


def _make_app(root: Path) -> Path:
    app_dir = root / "my_app"
    app_dir.mkdir()
    (app_dir / "main.py").write_text(
        "# title: My App\n# author: Me\nimport pyxel\n", encoding="utf-8"
    )
    (app_dir / "assets").mkdir()
    (app_dir / "assets" / "data.txt").write_text("hello", encoding="utf-8")
    return app_dir
