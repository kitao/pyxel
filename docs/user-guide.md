<!-- This file is generated from web/user-guide/index.html and web/user-guide/user-guide.json. -->

# Pyxel User Guide

*[Read online in other languages](https://kitao.dev/pyxel/user-guide/).*

[![Pyxel](images/pyxel_logo_152x64.png)](https://kitao.dev/pyxel/)

**Pyxel** (/ˈpɪksəl/) is a retro game engine for Python. With simple specifications inspired by retro gaming consoles, such as displaying only 16 colors and supporting 4 sound channels, you can easily enjoy making pixel-art-style games.

Pyxel is open source under the [MIT License](https://github.com/kitao/pyxel/blob/main/LICENSE) and free to use. Let's start making retro games with Pyxel!

This project is developed by one person. If you enjoy it, please consider supporting it with [a GitHub star](https://github.com/kitao/pyxel) or a donation through [GitHub Sponsors](https://github.com/sponsors/kitao), [Patreon](https://www.patreon.com/tkitao), or [Ko-fi](https://ko-fi.com/H2H27VDKD).

## Specifications

- Runs on Windows, Mac, Linux, and Web
- Programming in Python
- Customizable screen size
- 16-color palette
- 3 image banks (256x256 pixels)
- 8 tilemaps (256x256 tiles)
- 4 channels with 64 definable sounds
- 8 music tracks that can combine any sounds
- Keyboard, mouse, and gamepad inputs
- Image and sound editing tools
- User-extensible colors, sound channels, and banks

### Color Palette

![Color Palette](images/05_color_palette.png)

![Palette](images/pyxel_palette.png)

[GIMP palette file (.gpl)](pyxel.gpl)

## How to Install

### Windows / Mac / Linux

After installing [Python 3](https://www.python.org/) (version 3.11 or higher), run the following command:

```sh
pip install -U pyxel
```

**Note:** On Windows, if installing Python using the installer from python.org, make sure to check `Add python.exe to PATH` to enable the `pyxel` command.

### Web

The web version of Pyxel can be used without installation on PCs, smartphones, tablets, and other devices with a compatible browser.

The web-based development environment [Pyxel Code Maker](https://kitao.dev/pyxel/code-maker/) is ready to use simply by opening it in your browser.

For other usage, such as embedding Pyxel apps on your own site, please refer to [How to Use Pyxel for Web](https://kitao.dev/pyxel/web-usage/).

### VS Code

By adding the Pyxel extension to [Visual Studio Code](https://code.visualstudio.com/) (VS Code), you can develop and run Pyxel apps without installing Python or Pyxel.

To add the Pyxel extension, search for "[Pyxel](https://marketplace.visualstudio.com/items?itemName=kitao.pyxel-vscode)" in the VS Code Extensions view and click the install button.

## Basic Usage

### Pyxel Command

Installing Pyxel adds the `pyxel` command. Follow `pyxel` with the operation and the file to use.

| Command | What It Does |
| --- | --- |
| `pyxel run main.py` | Run a Python program |
| `pyxel watch . main.py` | Rerun the program automatically when files in the folder change |
| `pyxel builder my_resource.pyxres` | Create images and sounds with Pyxel Builder (the legacy tool, Pyxel Editor, is `pyxel edit`) |
| `pyxel package my_game my_game/main.py` | Create a Pyxel application file (.pyxapp) for distribution |
| `pyxel play my_game.pyxapp` | Run a Pyxel application file |
| `pyxel app2exe my_game.pyxapp` | Convert to an executable |
| `pyxel app2html my_game.pyxapp` | Convert to an HTML file that runs in a browser |
| `pyxel copy_examples` | Copy the bundled examples |

Run `pyxel` without arguments to see the list of available commands. You can omit the filename extensions (.py, .pyxres, and .pyxapp).

### Try Examples

This command copies the examples to pyxel_examples. If the folder already exists, the command replaces everything in it.

```sh
pyxel copy_examples
```

You can run examples locally with the following commands:

```sh
cd pyxel_examples
pyxel run 01_hello_pyxel.py

cd apps
pyxel play 30sec_of_daylight.pyxapp
```

You can browse the example list and run examples in your browser at [Pyxel Showcase](https://kitao.dev/pyxel/showcase/).

## Creating Applications

### Create a Program

In your Python script, import Pyxel, set the Pyxel screen size with `init`, and start the application with `run`.

```python
import pyxel

pyxel.init(160, 120)


def update():
    if pyxel.btnp(pyxel.KEY_Q):
        pyxel.quit()


def draw():
    pyxel.cls(0)
    pyxel.rect(10, 10, 20, 20, 11)


pyxel.run(update, draw)
```

On desktop, save the code as `main.py` and run `pyxel run main.py`. In [Pyxel Code Maker](https://kitao.dev/pyxel/code-maker/), replace the starter code with this example and press Run. A green square appears.

Pass `update`, which updates the state each frame, and `draw`, which draws the screen, to `run`.

A class keeps the application state and its methods together:

```python
import pyxel


class App:
    def __init__(self):
        pyxel.init(160, 120)
        self.x = 0
        pyxel.run(self.update, self.draw)

    def update(self):
        self.x = (self.x + 1) % pyxel.width

    def draw(self):
        pyxel.cls(0)
        pyxel.rect(self.x, 0, 8, 8, 9)


App()
```

Use `show` for a simpler program that displays a still image.

```python
import pyxel

pyxel.init(120, 120)
pyxel.cls(1)
pyxel.circb(60, 60, 40, 7)
pyxel.show()
```

### Run a Program

A created script can be executed using the `python` command:

```sh
python main.py
```

The `pyxel watch` command reruns the program when files in the specified directory change:

```sh
pyxel watch . main.py
```

Stop directory monitoring by pressing `Ctrl+C`.

### Special Key Controls

The following special key actions are available while a Pyxel application is running:

| Shortcut | Action |
| --- | --- |
| Esc | Quit the application |
| Alt(Option)+R or A+B+X+Y+BACK on gamepad | Reset the application |
| Alt(Option)+1 | Save the screenshot |
| Alt(Option)+2 | Reset the recording start time of the screen capture video |
| Alt(Option)+3 | Save a screen capture video (up to 10 seconds) |
| Alt(Option)+8 or A+B+X+Y+DL on gamepad | Toggle screen scaling between maximum and integer |
| Alt(Option)+9 or A+B+X+Y+DR on gamepad | Switch between screen modes (Crisp/Smooth/Retro) |
| Alt(Option)+0 or A+B+X+Y+DU on gamepad | Toggle the performance monitor (FPS/`update` time/`draw` time) |
| Alt(Option)+Enter or A+B+X+Y+DD on gamepad | Toggle fullscreen |
| Shift+Alt(Option)+1/2/3 | Save image bank 0, 1, or 2 |
| Shift+Alt(Option)+0 | Save the current color palette |

Files are saved to the desktop in the desktop version and to the browser's download location in the web version.

## Creating Resources

### Pyxel Builder

You can create the images, tilemaps, sounds, and music for your application with Pyxel Builder, which is included with Pyxel. Launch it with the following command.

```sh
pyxel builder my_resource.pyxres
```

You can place a drawing straight onto a map or fix a sound while listening to the song, moving freely between the screens.

The created data is saved as a Pyxel resource file (.pyxres), which your program can load with the `load` function.

For detailed usage instructions, see the [Pyxel Builder Manual](https://kitao.dev/pyxel/builder-manual/).

(Files made with the legacy tool, [Pyxel Editor](https://kitao.dev/pyxel/editor-manual/), open as is.)

### Other Creation Methods

Pyxel images and tilemaps can also be created using the following methods:

- Create images or tilemaps from lists of strings with the `Image.set` or `Tilemap.set` functions
- Load palette-ready image files (PNG/GIF/JPEG) with the `Image.load` function

Pyxel sounds and music can also be created using the following method:

- Create them with the `Sound.set` or `Music.set` functions

Refer to the [Pyxel API Reference](https://kitao.dev/pyxel/api-reference/) for details on these functions.

## Distributing Applications

Pyxel supports a cross-platform distribution format called a Pyxel application file.

If your application is in the `my_game` folder, run this command from its parent directory. It creates `my_game.pyxapp` there.

```sh
pyxel package my_game my_game/main.py
```

To include resources or additional modules, place them in `my_game`. When collecting files from the application directory, `pyxel package` excludes files with the `.gif` or `.zip` extension, hidden files and directories, and `__pycache__` directories.

Metadata can be displayed at runtime by specifying it in the following format within the startup script. When specifying metadata, `title` and `author` are required; the other fields are optional.

```python
# title: Pyxel Platformer
# author: Takashi Kitao
# desc: A Pyxel platformer example
# site: https://github.com/kitao/pyxel
# license: MIT
# version: 1.0
```

The created application file can be run using the `pyxel play` command:

```sh
pyxel play my_game.pyxapp
```

A Pyxel application file can be converted to an executable with the `pyxel app2exe` command or to an HTML file with the `pyxel app2html` command. Before converting to an executable, install PyInstaller with `pip install "pyxel[app2exe]"`.

## API Reference

A complete list of Pyxel APIs is available at [Pyxel API Reference](https://kitao.dev/pyxel/api-reference/).

Check "Advanced" on the reference page to show APIs for advanced features.

If you're confident in your skills, try using the Advanced API to create truly amazing works!

## Links

### Documentation

- [Pyxel API Reference](https://kitao.dev/pyxel/api-reference/)
- [Pyxel MML Commands](https://kitao.dev/pyxel/mml-studio/mml-commands.html)
- [Pyxel Builder Manual](https://kitao.dev/pyxel/builder-manual/) (legacy tool: [Pyxel Editor Manual](https://kitao.dev/pyxel/editor-manual/))
- [How to Use Pyxel for Web](https://kitao.dev/pyxel/web-usage/)
- [Pyxel Resource File Format](https://github.com/kitao/pyxel/blob/main/docs/pyxres-format.md)
- [FAQ](https://github.com/kitao/pyxel/blob/main/docs/faq.md)

### Examples & Tools

- [Pyxel Showcase](https://kitao.dev/pyxel/showcase/)
- [Pyxel Web Launcher](https://kitao.dev/pyxel/launcher/)
- [Pyxel Code Maker](https://kitao.dev/pyxel/code-maker/)
- [Pyxel MML Studio](https://kitao.dev/pyxel/mml-studio/)
- [VS Code Extension](https://marketplace.visualstudio.com/items?itemName=kitao.pyxel-vscode)
- [MCP Server](https://github.com/kitao/pyxel-mcp)
- [Claude Code Skill](https://github.com/kitao/pyxel-skill)

### Other Information

- [User Examples](https://kitao.dev/pyxel/user-examples/)
- [Developer's X Account](https://x.com/kitao)
- [Discord Server (English)](https://discord.gg/Z87eYHN)
- [Discord Server (Japanese)](https://discord.gg/qHA5BCS)
- [Official Guidebook (Japanese)](https://gihyo.jp/book/2025/978-4-297-14657-3)

## How to Contribute

### Submitting Issues

Use the [Issue Tracker](https://github.com/kitao/pyxel/issues) to submit bug reports and feature or enhancement requests. Before submitting a new issue, please check for similar issues.

### Functional Testing

Anyone who manually tests the code and reports bugs or suggestions for enhancements in the [Issue Tracker](https://github.com/kitao/pyxel/issues) is very welcome!

### Submitting Pull Requests

Patches and fixes are welcome as pull requests (PRs). Before submitting, check the Issue Tracker to see whether the issue has already been resolved.

Submitting a pull request implies that you agree to license your contribution under the [MIT License](https://github.com/kitao/pyxel/blob/main/LICENSE).

## License

Pyxel is licensed under the [MIT License](https://github.com/kitao/pyxel/blob/main/LICENSE). You may freely sell or distribute it as long as you include the copyright notice and the full license text in the source code, a file for license notices, or a similar place.
