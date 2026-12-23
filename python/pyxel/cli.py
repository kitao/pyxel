import base64
import importlib.util
import json
import multiprocessing
import os
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
import uuid
import zipfile
from collections.abc import Callable
from contextlib import contextmanager
from pathlib import Path, PureWindowsPath

import pyxel
import pyxel.utils

_METADATA_FIELDS = ("title", "author", "desc", "site", "license", "version")
_METADATA_PATTERN = re.compile(r"#\s*(.+?)\s*:\s*(.+)")
_PACKAGE_SKIP_EXTENSIONS = (".gif", ".zip")


def cli() -> None:
    commands: list[tuple[list[str], Callable[..., None]]] = [
        (["run", "PYTHON_SCRIPT_FILE(.py)"], run_python_script),
        (
            ["watch", "WATCH_DIR", "PYTHON_SCRIPT_FILE(.py)"],
            watch_and_run_python_script,
        ),
        (["play", f"PYXEL_APP_FILE({pyxel.APP_FILE_EXTENSION})"], play_pyxel_app),
        (
            ["edit", f"[PYXEL_RESOURCE_FILE({pyxel.RESOURCE_FILE_EXTENSION})]"],
            edit_pyxel_resource,
        ),
        (
            ["builder", f"[PYXEL_RESOURCE_FILE({pyxel.RESOURCE_FILE_EXTENSION})]"],
            run_builder,
        ),
        (["package", "APP_DIR", "STARTUP_SCRIPT_FILE(.py)"], package_pyxel_app),
        (
            ["app2exe", f"PYXEL_APP_FILE({pyxel.APP_FILE_EXTENSION})"],
            create_executable_from_pyxel_app,
        ),
        (
            ["app2html", f"PYXEL_APP_FILE({pyxel.APP_FILE_EXTENSION})"],
            create_html_from_pyxel_app,
        ),
        (["copy_examples"], copy_pyxel_examples),
    ]

    def print_usage(command_name: list[str] | None = None) -> None:
        print("usage:")
        for command in commands:
            if command_name is None or command[0] == command_name:
                print(f"    pyxel {' '.join(command[0])}")

    num_args = len(sys.argv)
    if num_args <= 1:
        print(f"Pyxel {pyxel.VERSION}, a retro game engine for Python")
        print_usage()
        return

    for command in commands:
        if sys.argv[1] != command[0][0]:
            continue
        max_args = len(command[0]) + 1
        min_args = max_args - sum(1 for s in command[0] if s.startswith("["))
        if not (min_args <= num_args <= max_args):
            print("invalid number of parameters")
            print_usage(command[0])
            sys.exit(1)
        command[1](*sys.argv[2:])
        return

    print(f"invalid command: '{sys.argv[1]}'")
    print_usage()
    sys.exit(1)


# CLI commands


def run_python_script(python_script_file: str) -> None:
    python_script_file = _complete_extension(python_script_file, "run", ".py")
    _check_file_exists(python_script_file)

    sys.path.insert(0, str(Path(python_script_file).absolute().parent))
    runpy.run_path(python_script_file, run_name="__main__")


def watch_and_run_python_script(watch_dir: str, python_script_file: str) -> None:
    python_script_file = _complete_extension(python_script_file, "watch", ".py")
    _check_dir_exists(watch_dir)
    _check_file_exists(python_script_file)
    _check_file_under_dir(python_script_file, watch_dir)

    os.environ[pyxel.WATCH_STATE_FILE_ENV] = _create_watch_state_file()

    try:
        print(f"start watching '{watch_dir}' (Ctrl+C to stop)")
        cur_time = last_time = time.time()
        timestamps = _timestamps_in_dir(watch_dir)
        worker = _run_python_script_in_separate_process(python_script_file)

        while True:
            time.sleep(0.5)

            cur_time = time.time()
            if cur_time - last_time >= 10:
                last_time = cur_time
                print(f"watching '{watch_dir}' (Ctrl+C to stop)")

            last_timestamps = timestamps
            timestamps = _timestamps_in_dir(watch_dir)
            if (
                timestamps != last_timestamps
                or worker.exitcode == pyxel.WATCH_RESET_EXIT_CODE
            ):
                print(f"rerun {python_script_file}")
                if worker.is_alive():
                    worker.terminate()
                worker = _run_python_script_in_separate_process(python_script_file)

    except KeyboardInterrupt:
        print("\r", end="")
        print("stopped watching")


def get_pyxel_app_metadata(pyxel_app_file: str) -> dict[str, str]:
    metadata: dict[str, str] = {}
    comment = _read_metadata_comment(pyxel_app_file)

    for line in re.split(r"\r\n|\r|\n", comment):
        if line.startswith("-"):
            continue
        if ":" in line:
            key, value = line.split(":", 1)
            metadata[key.strip()] = value.strip()
    return metadata


def print_pyxel_app_metadata(pyxel_app_file: str) -> None:
    comment = _read_metadata_comment(pyxel_app_file)
    if comment:
        print(comment)


def play_pyxel_app(pyxel_app_file: str) -> None:
    file_ext = Path(pyxel_app_file).suffix.lower()
    if file_ext != ".zip":
        pyxel_app_file = _complete_extension(
            pyxel_app_file, "play", pyxel.APP_FILE_EXTENSION
        )
    print_pyxel_app_metadata(pyxel_app_file)
    _, startup_script = _extract_pyxel_app(pyxel_app_file)
    sys.path.insert(0, str(startup_script.parent))
    runpy.run_path(str(startup_script), run_name="__main__")


def run_builder(pyxel_resource_file: str | None = None) -> None:
    from pyxel.builder.app import App

    path = None
    if pyxel_resource_file is not None:
        filename = _complete_extension(
            pyxel_resource_file, "builder", pyxel.RESOURCE_FILE_EXTENSION
        )
        # pyxel.init changes the working directory.
        path = Path(filename).absolute()
        _check_dir_exists(path.parent)
        if path.is_dir():
            _exit_with_error(f"'{filename}' is a directory")
    App(path).run()


def edit_pyxel_resource(
    pyxel_resource_file: str | None = None, starting_editor: str = "image"
) -> None:
    import pyxel.editor

    if not pyxel_resource_file:
        pyxel_resource_file = "my_resource"
    pyxel_resource_file = _complete_extension(
        pyxel_resource_file, "edit", pyxel.RESOURCE_FILE_EXTENSION
    )
    pyxel.editor.App(pyxel_resource_file, starting_editor)


def package_pyxel_app(app_dir: str, startup_script_file: str) -> None:
    startup_script_file = _complete_extension(startup_script_file, "package", ".py")
    _check_dir_exists(app_dir)
    _check_file_exists(startup_script_file)
    _check_file_under_dir(startup_script_file, app_dir)

    app_path = Path(app_dir).resolve()
    startup_path = Path(startup_script_file).resolve()
    pyxel_app_path = Path(app_path.name + pyxel.APP_FILE_EXTENSION).absolute()
    files = []
    startup_marker = None
    for filename in _files_in_dir(app_path):
        if filename.lower().endswith(_PACKAGE_SKIP_EXTENSIONS):
            continue
        path = Path(filename)
        if path.suffix.lower() == pyxel.APP_FILE_EXTENSION and _same_file_entry(
            path.parent.resolve() / path.name, pyxel_app_path
        ):
            continue
        files.append(path)
        if str(path) == str(startup_path) or (
            startup_marker is None and _same_file_entry(path, startup_path)
        ):
            startup_marker = path.relative_to(app_path).as_posix()

    if startup_marker is None:
        _exit_with_error("startup script is excluded from the Pyxel app")
    if startup_marker != startup_marker.strip():
        _exit_with_error(
            "startup script path cannot be represented in a Pyxel app: "
            f"{startup_marker!r}"
        )

    metadata_comment = _make_metadata_comment(startup_script_file)
    comment = metadata_comment.encode("utf-8")
    if len(comment) > zipfile.ZIP_MAX_COMMENT:
        _exit_with_error("Pyxel app metadata is too long")
    if metadata_comment:
        print(metadata_comment)

    temp_app_path = pyxel_app_path.with_name(
        f".{pyxel_app_path.name}.{uuid.uuid4().hex}.tmp"
    )
    app_parent_dir = app_path.parent

    try:
        with zipfile.ZipFile(
            temp_app_path,
            "w",
            compression=zipfile.ZIP_DEFLATED,
        ) as zf:
            zf.comment = comment
            startup_arcname = (
                Path(app_path.name) / pyxel.APP_STARTUP_SCRIPT_FILE
            ).as_posix()
            zf.writestr(startup_arcname, startup_marker)
            print(f"added '{startup_arcname}'")

            for file_path in files:
                arcname = file_path.relative_to(app_parent_dir).as_posix()
                zf.write(file_path, arcname)
                print(f"added '{arcname}'")

        temp_app_path.replace(pyxel_app_path)
    finally:
        temp_app_path.unlink(missing_ok=True)


def create_executable_from_pyxel_app(pyxel_app_file: str) -> None:
    pyxel_app_file = _complete_extension(
        pyxel_app_file, "app2exe", pyxel.APP_FILE_EXTENSION
    )
    _check_file_exists(pyxel_app_file)

    app2exe_root = Path(tempfile.gettempdir()) / pyxel.BASE_DIR
    app2exe_root.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="app2exe-", dir=app2exe_root) as temp_dir:
        app2exe_dir = Path(temp_dir)
        pyxel_app_path = Path(pyxel_app_file)
        pyxel_app_name = pyxel_app_path.stem
        bootstrap_script_file = str(app2exe_dir / "_pyxel_bootstrap.py")
        pyxel_app_filename = pyxel_app_path.name
        Path(bootstrap_script_file).write_text(
            "import pyxel.cli; from pathlib import Path; pyxel.cli.play_pyxel_app("
            f"str(Path(__file__).parent / {pyxel_app_filename!r}))",
            encoding="utf-8",
        )

        if importlib.util.find_spec("PyInstaller") is None:
            _exit_with_error(
                "PyInstaller is not installed. Install app2exe support with: "
                'pip install "pyxel[app2exe]"'
            )

        app_dir, startup_script = _extract_pyxel_app(
            pyxel_app_file, app2exe_dir / "source"
        )
        imports = pyxel.utils.list_imported_modules(
            str(startup_script), app_dir=app_dir
        )
        hidden_imports = [
            arg for m in imports["system"] for arg in ("--hidden-import", m)
        ]
        command = [
            sys.executable,
            "-m",
            "PyInstaller",
            "--windowed",
            "--onedir",
            "--name",
            pyxel_app_name,
            "--workpath",
            str(app2exe_dir / "build"),
            "--specpath",
            str(app2exe_dir),
            "--add-data",
            f"{os.path.abspath(pyxel_app_file)}{os.pathsep}.",
            *hidden_imports,
            bootstrap_script_file,
        ]
        print(" ".join(command))
        result = subprocess.run(command, check=False)
        if result.returncode != 0:
            _exit_with_error(
                f"PyInstaller build failed with exit code {result.returncode}"
            )


def create_html_from_pyxel_app(pyxel_app_file: str) -> None:
    pyxel_app_file = _complete_extension(
        pyxel_app_file, "app2html", pyxel.APP_FILE_EXTENSION
    )
    _check_file_exists(pyxel_app_file)

    base64_string = base64.b64encode(Path(pyxel_app_file).read_bytes()).decode()

    pyxel_app_name = Path(pyxel_app_file).stem
    pyxel_app_filename = f"{pyxel_app_name}{pyxel.APP_FILE_EXTENSION}"
    Path(f"{pyxel_app_name}.html").write_text(
        "<!doctype html>\n"
        f'<script src="https://kitao.dev/pyxel/{pyxel.VERSION}/pyxel.js">'
        "</script>\n"
        "<script>\n"
        f'launchPyxel({{ command: "play", name: {_js_string_literal(pyxel_app_filename)}, '
        f'gamepad: "enabled", base64: "{base64_string}" }});\n'
        "</script>\n",
        encoding="utf-8",
    )


def copy_pyxel_examples() -> None:
    src_dir = Path(__file__).parent / "examples"
    dst_dir = Path("pyxel_examples")
    if dst_dir.exists():
        shutil.rmtree(dst_dir)

    for src_file in _files_in_dir(src_dir):
        dst_file = dst_dir / Path(src_file).relative_to(src_dir)
        dst_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src_file, dst_file)
        print(f"copied '{dst_file}'")


# Helpers


def _exit_with_error(message):
    print(message)
    sys.exit(1)


def _complete_extension(filename, command, valid_ext):
    file_ext = Path(filename).suffix.lower()
    if not file_ext:
        filename += valid_ext
    elif file_ext != valid_ext:
        _exit_with_error(f"'{command}' command only accepts {valid_ext} files")
    return filename


def _files_in_dir(dirname):
    def skip(name):
        return name.startswith(".") or name == "__pycache__"

    return sorted(str(path) for path in _iter_files_in_dir(dirname, skip=skip))


def _iter_files_in_dir(dirname, ancestors=(), skip=None):
    base = Path(dirname)
    resolved = base.resolve()
    if resolved in ancestors:
        return
    # Track ancestors only, so separate aliases retain their app-relative paths.
    ancestors = (*ancestors, resolved)
    for path in base.glob("*"):
        if skip is not None and skip(path.name):
            continue
        if path.is_dir():
            yield from _iter_files_in_dir(path, ancestors, skip)
        elif path.is_file():
            yield path


def _check_file_exists(filename):
    if not Path(filename).is_file():
        _exit_with_error(f"no such file: '{filename}'")


def _check_dir_exists(dirname):
    if not Path(dirname).is_dir():
        _exit_with_error(f"no such directory: '{dirname}'")


def _check_file_under_dir(filename, dirname):
    if not any(parent.samefile(dirname) for parent in Path(filename).resolve().parents):
        _exit_with_error("specified file is not under the directory")


def _same_file_entry(path, target):
    if str(path) == str(target):
        return True

    # Filesystems can accept another case or Unicode spelling, but ZIP names are exact.
    def normalized(name):
        return unicodedata.normalize("NFC", str(name)).casefold()

    if normalized(path) != normalized(target):
        return False
    try:
        # Replacing an output symlink preserves the input it points to.
        if not os.path.samestat(path.lstat(), target.lstat()):
            return False

        # Hard links can share an inode. Match the containing directory and
        # the name listed there, allowing alternate spellings of that entry.
        if not path.parent.samefile(target.parent):
            return False
        return path.name == target.name or target.name not in os.listdir(path.parent)
    except FileNotFoundError:
        return False


def _resolve_pyxel_app_startup_path(
    application_dir: Path, startup_path: str
) -> Path | None:
    if not startup_path:
        return None
    application_dir = application_dir.resolve()
    # Try native paths first to preserve POSIX filenames containing backslashes.
    relative_paths = [Path(startup_path)]
    portable_path = Path(startup_path.replace("\\", "/"))
    if portable_path != relative_paths[0] and not PureWindowsPath(startup_path).drive:
        relative_paths.append(portable_path)

    for relative_path in relative_paths:
        if relative_path.is_absolute():
            continue
        try:
            startup_file = (application_dir / relative_path).resolve()
            if startup_file.is_relative_to(application_dir) and startup_file.is_file():
                return startup_file
        except (OSError, ValueError):
            continue
    return None


def _create_app_dir():
    play_dir = Path(tempfile.gettempdir()) / pyxel.BASE_DIR / "play"
    play_dir.mkdir(parents=True, exist_ok=True)

    for path in play_dir.glob("*"):
        try:
            pid = int(path.name.split("_")[0])
        except ValueError:
            shutil.rmtree(path, ignore_errors=True)
            continue
        if pyxel._pid_exists(pid):
            continue
        try:
            is_stale = time.time() - path.stat().st_mtime > 300
        except FileNotFoundError:
            continue
        if is_stale:
            shutil.rmtree(path, ignore_errors=True)

    app_dir = play_dir / f"{os.getpid()}_{uuid.uuid4()}"
    if app_dir.exists():
        shutil.rmtree(app_dir)
    app_dir.mkdir()
    return str(app_dir)


def _create_watch_state_file():
    watch_dir = Path(tempfile.gettempdir()) / pyxel.BASE_DIR / "watch"
    watch_dir.mkdir(parents=True, exist_ok=True)

    for path in watch_dir.glob("*"):
        try:
            pid = int(path.name)
        except ValueError:
            continue
        if not pyxel._pid_exists(pid):
            path.unlink(missing_ok=True)

    watch_state_file = watch_dir / str(os.getpid())
    watch_state_file.touch()
    return str(watch_state_file)


def _timestamps_in_dir(dirname):
    timestamps = {}
    for path in _iter_files_in_dir(dirname):
        if path.parent.name == "__pycache__" and path.suffix == ".pyc":
            continue
        try:
            timestamps[str(path)] = path.stat().st_mtime
        except FileNotFoundError:
            continue
    return timestamps


def _run_python_script_in_separate_process(python_script_file):
    python_script_file = str(Path(python_script_file).absolute())
    worker = multiprocessing.Process(
        target=run_python_script, args=(python_script_file,), daemon=True
    )
    worker.start()
    return worker


@contextmanager
def _open_pyxel_app(pyxel_app_file):
    _check_file_exists(pyxel_app_file)
    try:
        with zipfile.ZipFile(pyxel_app_file) as zf:
            yield zf
    except zipfile.BadZipFile:
        _exit_with_error(f"invalid Pyxel app archive: '{pyxel_app_file}'")


def _read_metadata_comment(pyxel_app_file):
    with _open_pyxel_app(pyxel_app_file) as zf:
        try:
            return zf.comment.decode("utf-8")
        except UnicodeDecodeError:
            _exit_with_error("invalid Pyxel app metadata")


def _extract_pyxel_app(pyxel_app_file, app_dir=None):
    with _open_pyxel_app(pyxel_app_file) as zf:
        if app_dir is None:
            app_dir = Path(_create_app_dir())
        app_dir_abs = app_dir.resolve()
        for name in zf.namelist():
            target = (app_dir / name).resolve()
            if target != app_dir_abs and not target.is_relative_to(app_dir_abs):
                _exit_with_error(f"unsafe path in Pyxel app: '{name}'")

        zf.extractall(app_dir)

    for setting_file in app_dir.glob(f"*/{pyxel.APP_STARTUP_SCRIPT_FILE}"):
        # A carriage return inside a POSIX filename must survive the round trip.
        try:
            startup_path = setting_file.read_bytes().decode("utf-8").strip()
        except (OSError, UnicodeDecodeError):
            _exit_with_error(f"invalid startup script marker: '{setting_file.name}'")
        startup_file = _resolve_pyxel_app_startup_path(
            setting_file.parent, startup_path
        )
        if startup_file is None:
            _exit_with_error(
                f"invalid startup script path in Pyxel app: {startup_path!r}"
            )
        return setting_file.parent.resolve(), startup_file
    _exit_with_error(f"no such file: '{pyxel.APP_STARTUP_SCRIPT_FILE}'")


def _make_metadata_comment(startup_script_file):
    metadata = {}
    source = pyxel.utils._decode_python_source(Path(startup_script_file).read_bytes())
    for line in re.split(r"\r\n|\r|\n", source):
        match = _METADATA_PATTERN.match(line)
        if match:
            key, value = match.groups()
            key = key.strip().lower()
            if key in _METADATA_FIELDS:
                metadata[key] = value.strip()

    if not metadata:
        return ""

    max_key_len = max(len(key) for key in metadata)
    max_value_len = max(len(value) for value in metadata.values())
    border = "-" * min((max_key_len + max_value_len + 3), 80)

    metadata_comment = border + "\n"
    for key in _METADATA_FIELDS:
        if key in metadata:
            value = metadata[key]
            metadata_comment += f"{key.ljust(max_key_len)} : {value}\n"
    metadata_comment += border
    return metadata_comment


def _js_string_literal(value):
    # Inline script text is parsed as HTML before its JavaScript string literals.
    return json.dumps(value, ensure_ascii=True).replace("<", "\\u003c")
