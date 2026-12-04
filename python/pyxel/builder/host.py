import sys
from pathlib import Path


def choose_resources(selected, failed):
    """Ask the platform for import sources. A cancelled picker has no result."""
    if sys.platform == "emscripten":
        from js import document, navigator
        from pyodide.ffi import JsException, create_proxy

        picker = document.createElement("input")
        picker.type = "file"
        picker.accept = ".pyxres,.png,.tmx"
        picker.multiple = True
        # A visible control also works when the frame callback has no browser activation.
        picker.style.cssText = (
            "position:fixed;top:10px;left:10px;z-index:10000;background:white"
        )
        document.body.appendChild(picker)

        closed = False

        def close():
            nonlocal closed
            if closed:
                return
            closed = True
            picker.onchange = picker.oncancel = None
            picker.remove()
            change.destroy()
            cancel.destroy()

        async def finish(event):
            from tempfile import TemporaryDirectory

            from js import Uint8Array

            try:
                if event.type == "change":
                    with TemporaryDirectory() as directory:
                        paths = []
                        for i in range(picker.files.length):
                            file = picker.files.item(i)
                            folder = Path(directory) / str(i)
                            folder.mkdir()
                            path = folder / Path(str(file.name)).name
                            path.write_bytes(
                                bytes(Uint8Array.new(await file.arrayBuffer()).to_py())
                            )
                            paths.append(str(path))
                        selected(paths)
                else:
                    selected(())
            except (JsException, OSError, ValueError) as exc:
                failed(str(exc))
            finally:
                close()

        change = create_proxy(finish)
        cancel = create_proxy(finish)
        picker.onchange = change
        picker.oncancel = cancel
        if navigator.userActivation.isActive:
            picker.click()
        return close
    if sys.platform == "darwin":
        import subprocess

        script = 'set choices to choose file with prompt "Import Pyxel resources" with multiple selections allowed\nset resultPaths to ""\nrepeat with choice in choices\nset resultPaths to resultPaths & POSIX path of choice & linefeed\nend repeat\nreturn resultPaths'
        try:
            result = subprocess.run(
                ["osascript", "-e", script], capture_output=True, text=True, check=False
            )
        except OSError as exc:
            failed(str(exc))
            return
        if result.returncode == 0:
            selected(result.stdout.strip().splitlines())
        elif "-128" in result.stderr:
            selected(())
        else:
            failed("FILE PICKER UNAVAILABLE - DROP A RESOURCE FILE")
        return
    try:
        import tkinter as tk
        from tkinter.filedialog import askopenfilenames

        root = tk.Tk()
        root.withdraw()
        try:
            paths = askopenfilenames(
                parent=root,
                filetypes=[
                    ("Pyxel resources", "*.pyxres"),
                    ("Images", "*.png"),
                    ("Tilemaps", "*.tmx"),
                    ("All files", "*"),
                ],
            )
        finally:
            root.destroy()
    except (ImportError, RuntimeError) as exc:
        failed(str(exc))
        return
    except tk.TclError:
        failed("FILE PICKER UNAVAILABLE - DROP A RESOURCE FILE")
        return
    selected(paths)
