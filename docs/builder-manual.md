<!-- This file is generated from web/builder-manual/index.html and web/builder-manual/builder-manual.json. -->

# Pyxel Builder Manual

*[Read online in other languages](https://kitao.dev/pyxel/builder-manual/).*

## Overview

Pyxel Builder is a tool for creating the images, tilemaps, sounds, and music used in your game. You can place a drawing straight onto a map or fix a sound while listening to the song, moving freely between the four screens.

- **IMAGE:** Draw sprites and tiles
- **TILEMAP:** Arrange drawings as tiles to build a map
- **SOUND:** Create sound effects and melodies
- **MUSIC:** Arrange sounds into a song

Hover over a button or field to see its description and shortcut at the bottom right of the screen.

(Files made with the legacy tool, [Pyxel Editor](https://kitao.dev/pyxel/editor-manual/), open as is.)

## Getting Started

Launch Pyxel Builder with the following command.

```sh
pyxel builder [PYXEL_RESOURCE_FILE]
```

If the specified file exists, it opens. Otherwise, a new project starts, and the file is created when you save. If you omit the filename, a sample opens.

## Your First Project

Draw one picture, place it on a map, and display the map from a game.

1. Open the ▼ menu of ![OPEN](https://kitao.dev/pyxel/builder-manual/images/btn_open.png) and choose NEW to start a new project.
2. Choose a color in PALETTE and draw in the second square from the left. Leave the top-left square empty, because it becomes the background of the map.
   ![IMAGE](https://kitao.dev/pyxel/builder-manual/images/step_drawn.png)
3. Press ![USE TILE](https://kitao.dev/pyxel/builder-manual/images/edit_use_tile.png). The screen switches to TILEMAP, ready for you to place your drawing.
4. Click anywhere on the map to place the drawing.
   ![TILEMAP](https://kitao.dev/pyxel/builder-manual/images/step_placed.png)
5. Press `Ctrl(Cmd)+S`, enter a filename, and press Enter. This example uses the name `my_resource.pyxres`.
6. Save the following program in the same folder and run it to display your map.

```python
import pyxel

pyxel.init(128, 128)
pyxel.load("my_resource.pyxres")
pyxel.bltm(0, 0, 0, 0, 0, 128, 128)
pyxel.show()
```

## IMAGE — Drawing Pictures

Draw characters and tiles one pixel at a time on this screen.

### Screen Layout

![IMAGE — Drawing Pictures](https://kitao.dev/pyxel/builder-manual/images/image_screen.png)

#### Bank and View

Use the IMAGE number to choose the image bank (0-2) to draw in. The … button copies, cuts, or pastes the whole bank. The buttons on the right toggle the grid and change the zoom level.

| Control | Action |
| --- | --- |
| Ctrl(Cmd)+Shift+C / X / V | Copy / cut / paste the whole bank |

#### Tools

With the shape tools, hold Shift while dragging to draw a square or a perfect circle.

- ![](https://kitao.dev/pyxel/builder-manual/images/tool_select.png) S — Select an area
- ![](https://kitao.dev/pyxel/builder-manual/images/tool_pencil.png) P — Draw freely. Hold Shift while dragging to draw a straight line
- ![](https://kitao.dev/pyxel/builder-manual/images/tool_line.png) L — Draw a straight line
- ![](https://kitao.dev/pyxel/builder-manual/images/tool_rectb.png) R — Draw a rectangle outline
- ![](https://kitao.dev/pyxel/builder-manual/images/tool_rect.png) Shift+R — Draw a filled rectangle
- ![](https://kitao.dev/pyxel/builder-manual/images/tool_circb.png) C — Draw an ellipse outline
- ![](https://kitao.dev/pyxel/builder-manual/images/tool_circ.png) Shift+C — Draw a filled ellipse
- ![](https://kitao.dev/pyxel/builder-manual/images/tool_bucket.png) B — Fill a connected area of the same color
- ![](https://kitao.dev/pyxel/builder-manual/images/tool_replace.png) Shift+B — Drag to select an area, then click the color you want to change inside it to replace all of that color in the area with the color selected in PALETTE
- ![](https://kitao.dev/pyxel/builder-manual/images/tool_pick.png) I — Pick the color you click
- ![](https://kitao.dev/pyxel/builder-manual/images/tool_hand.png) Drag to move the view

#### Canvas

Draw with the selected tool and color. We recommend leaving the top-left tile (0, 0) empty, because it appears in every cell of a new tilemap.

| Control | Action |
| --- | --- |
| Right Click | Pick the color at that position |
| Right Drag | Move the view |
| ↑ / ↓ / ← / → | Move the view by 8 pixels |
| Ctrl(Cmd)+Wheel | Change the zoom level |

#### PALETTE

Choose the color to draw with. Hover over a color to see its number and hexadecimal value.

| Control | Action |
| --- | --- |
| 1-8 | Select colors 0-7 |
| Shift+1-8 | Select colors 8-15 |

#### OVERVIEW

A reduced view of the whole image bank. The white frame shows the part visible on the canvas. Click or drag to move it.

#### PREVIEW

Shows the picture without enlarging it. When an area is selected, only that area is shown.

#### Edit Buttons

Edit the selection. Press USE TILE to place the drawn tile or the selection on a tilemap.

- ![](https://kitao.dev/pyxel/builder-manual/images/edit_copy.png) Ctrl(Cmd)+C — Copy
- ![](https://kitao.dev/pyxel/builder-manual/images/edit_cut.png) Ctrl(Cmd)+X — Cut
- ![](https://kitao.dev/pyxel/builder-manual/images/edit_paste.png) Ctrl(Cmd)+V — Paste
- ![](https://kitao.dev/pyxel/builder-manual/images/edit_delete.png) Delete — Delete
- ![](https://kitao.dev/pyxel/builder-manual/images/edit_fliph.png) H — Flip horizontally
- ![](https://kitao.dev/pyxel/builder-manual/images/edit_flipv.png) V — Flip vertically
- ![](https://kitao.dev/pyxel/builder-manual/images/edit_rotate.png) T — Rotate 90 degrees

### Selecting and Editing an Area

While an area is selected, a line you start inside it does not go outside the area. Starting to draw outside the area clears the selection. The drag and double-click operations below are for the select tool (S).

| Control | Action |
| --- | --- |
| Drag | Select an area |
| Double Click | Select one 8×8 tile |
| Drag inside the selection | Move the selected drawing |
| Shift+Drag inside the selection | Duplicate the selected drawing |
| Ctrl(Cmd)+A | Select the whole bank |
| Esc | Clear the selection |

## TILEMAP — Building Maps

Build a game map on this screen by arranging the pictures drawn in IMAGE as 8×8-pixel tiles.

### Screen Layout

![TILEMAP — Building Maps](https://kitao.dev/pyxel/builder-manual/images/tilemap_screen.png)

#### Bank and View

Use the TILEMAP number to choose the tilemap (0-7) to edit. The … button, grid, and zoom level work as in IMAGE. The flag button is explained in "Cell Flags".

#### Tools

The tools are the same as in IMAGE, but they place tiles instead of colors. The shortcuts are also the same.

#### Canvas

Place the selected tile. If you select several tiles and drag, their arrangement repeats as you place them.

| Control | Action |
| --- | --- |
| Right Click | Pick the tile at that position |
| Right Drag | Move the view |
| ↑ / ↓ / ← / → | Move the view by one cell |
| Ctrl(Cmd)+Wheel | Change the zoom level |

#### OVERVIEW

A reduced view of the whole tilemap. The white frame shows the part visible on the canvas. Click or drag to move it.

#### IMAGE (Tiles to Place)

Choose the tile to place. Click to select one tile, or drag to select several at once. Changing the number switches the image bank used by the whole map.

Press NEW TILE to open an empty tile in IMAGE. Draw a picture and press USE TILE to return to the map and place that tile.

| Control | Action |
| --- | --- |
| Shift+↑ / ↓ / ← / → | Move the tile selection by one tile |
| Enter | Open the drawing of the selected tile in IMAGE |

#### Recent Tiles

Shows up to 8 recently selected tiles.

| Control | Action |
| --- | --- |
| 1-8 | Select one of the tiles shown |

#### Edit Buttons

Edit the tiles in the area selected on the map, with the same operations as in IMAGE. Flipping and rotating change how the tiles are arranged, not the drawings themselves. The IMAGE button at the right end also opens the drawing of the selected tile.

### Cell Flags

Press ![CELL FLAGS](https://kitao.dev/pyxel/builder-manual/images/btn_flag.png) to mark each cell with any of eight kinds of flags, 0-7. They are handy as notes while you plan things like "impassable floors" or "places where enemies appear".

![Cell Flags](https://kitao.dev/pyxel/builder-manual/images/tilemap_flags.png)

| Control | Action |
| --- | --- |
| Drag | Set the flag of the selected number. Start on a cell that already has it to clear it instead |
| Hold MASK | Show only the cells with the selected kind of flag, in white |

Flags are not saved to the file. They disappear when you close the project and cannot be used from a game.

## SOUND — Creating Sounds

Create sound effects and melodies on this screen. Arrange notes from left to right and give them tones, volumes, and effects.

### Screen Layout

![SOUND — Creating Sounds](https://kitao.dev/pyxel/builder-manual/images/sound_screen.png)

#### Sound Settings

Use the SOUND number to choose the sound (0-63) to edit. SPEED is the length of one step, and smaller values play faster (1 is 1/120 second). The fields on the right set how notes are entered, the beat lines, and the horizontal zoom level.

#### Playback Buttons

Listen to the sound you made.

- ![](https://kitao.dev/pyxel/builder-manual/images/play_play.png) Space — Play from the beginning
- ![](https://kitao.dev/pyxel/builder-manual/images/play_cursor.png) Shift+Space — Play from the cursor position
- ![](https://kitao.dev/pyxel/builder-manual/images/play_stop.png) Space — Stop playback
- ![](https://kitao.dev/pyxel/builder-manual/images/play_loop.png) L — Toggle loop playback

#### Keyboard

Click a key to hear its note. Your computer keyboard also works as a two-octave piano keyboard. Hold a note key and press Enter to write the note at the cursor position.

| Control | Action |
| --- | --- |
| Z S X D C V G B H N J M | Lower octave, C to B |
| Q 2 W 3 E R 5 T 6 Y 7 U | Higher octave, C to B |
| A | Rest |
| PageUp / PageDown | Change the octave |
| 1 | Change the tone used for listening (the tone of written notes stays the same) |

#### Piano Roll

The vertical axis is pitch and the horizontal axis is time. The width of one note is one step, and the vertical lines mark the beats. The REST row at the bottom is for rests.

| Control | Action |
| --- | --- |
| Click / Drag | Write notes |
| Shift+Drag | Select notes |
| Right Click | Check a note's tone, volume, and effect |
| ← / → | Move the cursor. Hold Shift to select |
| Home / End | Move to the beginning / end |

#### TONE / VOLUME / EFFECT

Set these for each note. Click a row, or move to it from the piano roll with the ↓ key, and enter values with the following keys. If there are fewer values than notes, the values repeat from the beginning.

| Control | Action |
| --- | --- |
| TONE: T / S / P / N | Triangle / square / pulse / noise |
| VOLUME: 0-7 | Volume. 0 is silent and 7 is the loudest |
| EFFECT: N | No effect |
| EFFECT: S | Slide smoothly from the pitch of the previous note |
| EFFECT: V | Make the pitch waver |
| EFFECT: F / H / Q | Fade out over the whole note / the second half / the last quarter |

#### Input Buttons

The three buttons on the left switch between selecting, writing, and moving the view. WRITE enters the note chosen on the keyboard, and REST enters a rest. STEP is the number of steps to advance each time, and LEN is how many of those steps the note sounds for.

| Control | Action |
| --- | --- |
| Ctrl(Cmd)+C / X / V | Copy / cut / paste |
| Delete | Delete. In REPLACE mode, change to a rest |
| Backspace | Delete the note before the cursor. In REPLACE mode, change it to a rest |
| Ctrl(Cmd)+U / D | Raise / lower by a semitone |
| Ctrl(Cmd)+A | Select all |

#### SOUNDS (Sound List)

Click a sound to edit it. Right-drag to listen to the sounds you pass over. Sounds with a blue mark are used in MUSIC. Press ALL KEYS to close the list and show all five octaves.

### Changing Notes You Entered

Hold Shift and drag to select notes, and MOVE and SET appear to the right of REST. MOVE moves the selected notes to another position, and SET changes their tone, volume, and effect together.

INSERT and REPLACE at the top set what happens when you enter notes with your computer keyboard or the buttons. INSERT adds notes in between, so the sound becomes longer. REPLACE overwrites notes without changing the length. When you change a sound that is used in a song, REPLACE is convenient because the sound stays in time with the other channels.

## MUSIC — Making Songs

Make a song on this screen by arranging sounds in playback order and layering several channels. Each sound you place is called a clip.

### Screen Layout

![MUSIC — Making Songs](https://kitao.dev/pyxel/builder-manual/images/music_screen.png)

#### Music Settings

Use the MUSIC number to choose the music (0-7) to edit. The fields on the right set the time grid and the horizontal zoom level.

#### Playback Buttons

These work as in SOUND.

#### Channels

Channels CH0 to CH3 play at the same time. Click an empty area to move the cursor to the end of that channel.

| Control | Action |
| --- | --- |
| Click | Select a clip |
| Drag / Shift+Click | Select consecutive clips together |
| Double Click | Open the sound in SOUND |
| ↑ / ↓ / ← / → | Select another clip |

#### Clip Edit Buttons

Edit the selected clip.

- ![](https://kitao.dev/pyxel/builder-manual/images/music_copy.png) Ctrl(Cmd)+C — Copy
- ![](https://kitao.dev/pyxel/builder-manual/images/music_cut.png) Ctrl(Cmd)+X — Cut
- ![](https://kitao.dev/pyxel/builder-manual/images/music_paste.png) Ctrl(Cmd)+V — Paste
- ![](https://kitao.dev/pyxel/builder-manual/images/music_delete.png) Delete — Delete
- ![](https://kitao.dev/pyxel/builder-manual/images/music_repeat.png) R — Place the selected clip again right after itself
- ![](https://kitao.dev/pyxel/builder-manual/images/music_insert.png) Insert — Move the cursor in front of the selected clip
- ![](https://kitao.dev/pyxel/builder-manual/images/music_edit_copy.png) Shift+Enter — Duplicate the sound and edit only that clip
- ![](https://kitao.dev/pyxel/builder-manual/images/music_sound.png) Enter — Open the sound in SOUND
- Ctrl(Cmd)+U / D — Increase / decrease the sound number by 1

#### SOUNDS (Sounds to Place)

Click a sound to place it at the cursor position. Keep holding to place it repeatedly. If a clip is selected, the sound replaces that clip. If you click an empty sound, or press NEW SOUND with nothing selected, SOUND opens and the notes you write there become the clip.

### Changing Only One Use of a Sound

Clips with the same number all change when you edit one of them. To change only the selected clip, press ![EDIT COPY](https://kitao.dev/pyxel/builder-manual/images/music_edit_copy.png). The sound is copied to an unused number, and only that clip switches to the new sound.

### Starting a Sound Partway Through the Song

Set TIME at the top to a time signature such as 4/4, then click past the end of a channel. When you place a sound there, a clip of rests is added in front of it automatically. The rests use one unused sound.

### Editing Clips Together

Select clips and press ![ARRANGE](https://kitao.dev/pyxel/builder-manual/images/music_arrange_button.png) to move them, repeat them, or insert rests in one step. If you choose other channels in ALSO APPLY TO, the same edit is made there too. Check the result with AFTER, then press APPLY.

![Editing Clips Together](https://kitao.dev/pyxel/builder-manual/images/music_arrange.png)

## Importing Files

You can bring images, tilemaps, and resources from other projects into the current project. Drop a file onto the window, or open the ▼ menu of ![OPEN](https://kitao.dev/pyxel/builder-manual/images/btn_open.png). Choose IMPORT IMAGE OR TILEMAP... for images and tilemaps, or IMPORT RESOURCES... for resources from other projects.

### Images

PNG, BMP, GIF, JPG, and WEBP images can be imported. Set the position by dragging or with the arrow keys, then press Enter. Colors are replaced with the closest colors in the project's palette.

![Images](https://kitao.dev/pyxel/builder-manual/images/import_image.png)

| Control | Action |
| --- | --- |
| SNAP TO 8X8 | Align to tile boundaries |
| SKIP TRANSPARENT | Keep the original drawing under transparent parts |
| Hold BEFORE | Show the state before importing |

### Loading TMX Files

In Tiled Map Editor ([Tiled](https://www.mapeditor.org/)), create a finite map with 8×8-pixel tiles, one embedded tileset, and CSV layer data. Set the position as you do for images, and layer 0 is loaded. Load the tileset image separately into the image bank used by the map. Tile flips and rotations are not imported. Empty cells become tile (0, 0), at the top-left of the image bank.

### Resources from Other Projects

Drop a .pyxres file to choose which of its resources to bring in. Select the items on the left, set their destination numbers on the right, and press IMPORT.

![Resources from Other Projects](https://kitao.dev/pyxel/builder-manual/images/import_resource.png)

Images used by tilemaps and sounds used by music stay correctly linked even if their numbers change. A number marked REPLACE has its current contents replaced. After importing, press Ctrl(Cmd)+Z to undo the whole import at once.

To open a file as a project, use Ctrl(Cmd)+O instead of dropping it.

## Saving and Common Operations

These operations are available on every screen.

| Control | Action |
| --- | --- |
| Ctrl(Cmd)+N | Start a new project |
| Ctrl(Cmd)+O | Open a project |
| Ctrl(Cmd)+S | Save |
| Ctrl(Cmd)+Shift+S | Save under a new name |
| Ctrl(Cmd)+Z | Undo |
| Ctrl(Cmd)+Y / Ctrl(Cmd)+Shift+Z | Redo |
| Alt(Option)+← / → | Switch between screens |
| Esc | Clear the selection. If you came from another screen, return to it |

When there are unsaved changes, * appears to the right of the save button. If you quit or open another project in that state, you are asked whether to save.

IMAGE and TILEMAP have separate undo histories (a drawing you made after opening it from TILEMAP can also be undone in TILEMAP). SOUND and MUSIC share one history.

### Palette

If the resource file's folder contains a palette file with the same name and the extension `.pyxpal`, its colors are used for display. Palette colors cannot be changed in Pyxel Builder.

### Using Resources in a Program

Load the saved resource file with `pyxel.load` and use its contents by number.

```python
pyxel.load("my_resource.pyxres")

pyxel.blt(0, 0, 0, 8, 0, 8, 8)  # IMAGE 0
pyxel.bltm(0, 0, 0, 0, 0, 128, 128)  # TILEMAP 0
pyxel.play(0, 0)  # SOUND 0
pyxel.playm(0, loop=True)  # MUSIC 0
```
