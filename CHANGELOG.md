# Change Log

## 3.0.8

- Sped up pyxel-mcp runs at the game's FPS with frame-synced audio
- Sped up Pyxel Cube updates and drawing in deep node hierarchies
- Fixed old button presses and releases recurring after 2³² frames
- Fixed stale mouse coordinates after resizing the screen
- Preserved window position and size across headless resets
- Fixed delays after short PCM sounds in a playlist
- Kept Code Maker from overwriting a project selected during startup
- Clarified setup instructions, export names, and Spanish audio terms

## 3.0.7

- Sped up perspective drawing
- Reduced the cost of passing Image and Tilemap objects to blit functions
- Sped up clipped copies within an image or tilemap
- Skipped missed frame deadlines in one step after a pause
- Handled frame count wraparound in updates, GIF timing, and editor clicks
- Fixed overflow in performance monitor averages
- Reported final PNG and GIF write errors and kept GIF frames for retry
- Fixed resource version checks when multiline text contains `format_version`
- Sped up Cube collision checks after edits to shared primitives
- Improved angle and interpolation accuracy in Vec3 and Quat
- Fixed precision loss in Mat4 determinants and inverses
- Fixed Cube poses when keyframes round to the same positive frame
- Sped up Cube scene export from deeply nested Blockbench groups
- Restored Blockbench objects when preparing a Cube export fails
- Fixed timing errors in very long MML ties and rests
- Prevented PCM resampling from adding an extra sample
- Reused chord data across voices when generating BGM
- Reduced memory use when saving large sounds
- Sped up slice deletion in Pyxel sequences, including Music.seqs
- Sped up edits as the undo history grows in Pyxel Editor
- Kept the sound editor keyboard and cursors in sync with playback
- Kept large sound numbers from overlapping in the music editor
- Fixed case and Unicode normalization issues in packaged app startup paths
- Stopped packaging if the startup script is excluded or metadata is too long
- Made the CLI report unreadable app metadata and startup paths
- Cleaned up extracted app files even when app2exe fails
- Removed duplicate error headings in Pyxel Web
- Skipped duplicate writes when running or exporting Code Maker projects
- Made Code Maker report interrupted saves
- Sped up playback progress updates for long songs in MML Studio
- Reduced work in the Perlin Noise and Synthesizer examples
- Clarified API, MML, and Code Maker guides, examples, and editor illustrations
- Updated wheel builds to Python 3.15.3 and Rust nightly-2026-12-14
- Updated setup-python to 7.1.0 and action-gh-release to 3.0.6
- Updated chrono to 0.4.46, rand to 0.10.5, and tar to 0.4.47
- Updated indexmap to 2.15.0, serde to 1.0.230, and serde_json to 1.0.157
- Updated sha2 to 0.11.3, sysinfo to 0.40.5, toml to 1.2.3, and zip to 9.9.0
- Raised the minimum Node.js version for web development to 22.19.0
- Updated Ace to 1.45.2 and Tailwind CSS to 4.3.5
- Updated Wrangler to 4.173.1 and Undici to 8.14.1
- Updated Prettier to 3.10.3, Playwright to 1.66.0, and axe-core to 4.14.1

## 3.0.6

- Made pyxel.flip() raise a recoverable RuntimeError on Pyxel Web
- Fixed web file drops not appearing in pyxel.dropped_files
- Prevented pending file drops from overwriting files after a web runtime reset

## 3.0.5

- Made image and tilemap imports undoable in Pyxel Editor
- Made editor panning consistent across mouse event rates and separate drags
- Fixed unrelated bubbles moving twice after a merge in the Click Game example
- Fixed gaps and early stops when looping a sound list with empty entries
- Sped up copying small regions within the same image or tilemap
- Reduced scene traversal overhead when returning a single Cube raycast hit
- Reduced copying when saving image and tilemap resources
- Fixed user_data_dir returning a file as a save directory
- Skipped scanning hidden and cache directories when packaging apps
- Fixed pyxel watch restarting on imports that create files in `__pycache__`
- Made the CLI report damaged Pyxel app archives before starting a game
- Kept app2exe from scanning relative imports above the app directory
- Made the outline toggle independent of shading in the Mesh and Motion example
- Made API reference searches recognize qualified Python names
- Added a retry for GitHub file lookups in the Web Launcher URL Builder
- Fixed Code Maker failing to open a project stored alongside other Gist files
- Fixed Code Maker's resource editor ignoring a project ZIP's custom palette
- Kept files outside a Code Maker project folder from replacing its contents
- Fixed Code Maker resource path imports while preserving comments and strings
- Made MML Studio generate sharing QR codes in the browser
- Labeled animation previews and book links in Pyxel Showcase
- Made localized web pages use the browser's first supported language
- Added a reload option when web page data fails to load
- Clarified first runs, saving game progress, and selecting editor colors
- Restored GitHub Actions builds and path checks for WebAssembly release wheels
- Protected unrelated site directories when replacing a previous website build
- Fixed documentation image generators failing on Python 3.11 with no names

## 3.0.4

- Added one-pixel outlines for Cube models and groups of drawing primitives
- Fixed Cube raycast accuracy on rounded boxes, thin capsules, and distant hits
- Fixed invalid screen modes causing a crash on the next frame
- Preserved sound data when a Sound.set or individual setter call fails

## 3.0.3

- Fixed clipping changing pixels inside rotated, scaled, and perspective blits
- Fixed Vec3.lerp missing the target vector at the end of interpolation
- Fixed Vec3.project losing small vectors when projecting onto large axes
- Fixed missed Cube raycasts and swept collisions at shallow angles
- Fixed incorrect raycast normals on very small Cube spheres
- Reduced memory use when loading compressed image and tilemap data
- Prevented saving images with tilemaps that reference a missing image
- Fixed flat and textured GLB material tints in linear color space
- Fixed the editor overwriting tilemap image bank indices of 3 or higher
- Fixed editor selection and display for resources with fewer banks
- Fixed the editor drawing a selection mark outside the visible color palette
- Preserved notes and music sequence entries beyond the editor grid during edits
- Fixed app2exe failing on imports from nested namespace packages
- Restored the lst keyword for legacy from_list calls
- Restored MML Studio songs shared with Pyxel 2.5.5
- Updated the firing sound in the 3D Physics example
- Clarified the API, MML, editor, and resource format documentation and examples
- Fixed make run-wasm failing before a new Pyodide version was hosted
- Updated Pyodide to 314.0.8 and Rust to nightly-2026-11-19
- Updated zip to 9.8.0, flate2 to 1.1.11, toml to 1.2.1, and sysinfo to 0.40.4
- Updated rand to 0.10.4 and rand_xoshiro to 0.8.2

## 3.0.2

- Made Node.draw follow the target's 2D camera, clip, pal, and dither settings
- Improved 2D and Cube drawing performance, including Cube sample models
- Reduced overhead in tilemap/Cube collisions and Cube coordinate conversions
- Improved Sound.save and Music.save performance for longer exports
- Fixed tilemap collisions with fractional rectangle positions and sizes
- Fixed mouse coordinate conversion and position overrides
- Fixed mouse wheel movement lost when multiple events arrive in one frame
- Fixed BDF font bounds validation and horizontal text positioning
- Fixed app2exe dependency discovery when packages and modules share a name
- Fixed image-reference getters failing during Python garbage collection
- Fixed GIF screencasts playing too fast at common frame rates
- Fixed overflow during infinite MML repeats in debug builds
- Preserved Unicode line-separator characters in app metadata
- Prevented delayed resource drops from changing new Code Maker projects
- Fixed lost or misplaced editor edits during commands and resource drops
- Fixed uppercase file extensions in editor and Code Maker drops
- Fixed sound and music editor cursors after undo and at full rows
- Fixed MML Studio startup playback and removed a redundant runtime load
- Fixed stale error displays and fatal-error recovery when restarting web apps
- Forwarded legacy web tool and guide pages to kitao.dev
- Set Cube Model References' minimum Blockbench version to 5.2
- Corrected the tileset filename used by the drawing example
- Updated API descriptions and translations, editor views, and web/GLB guidance

## 3.0.1

- Restored visual guides and improved pacing in Pyxel Cube tutorial videos
- Clarified palette replacement in the API reference and translations
- Removed unused vertices from indexed GLB imports to improve rendering speed
- Rejected GLB primitives whose supported attributes have unequal vertex counts
- Fixed smeared texture seams on Pyxel Cube spheres
- Fixed the local Showcase browser URL to use its actual server address
- Updated Rust to nightly-2026-11-10
- Fixed crate update checks in the virtual Cargo workspace

## 3.0.0

- Added Pyxel Cube software-rendered 3D and Blockbench model references
- Removed old MML syntax and pre-2.0 resource loading
- Updated Rust to nightly-2026-11-05 and Pyodide to 314.0.7
- Updated native wheel builds to Python 3.15.2
- Updated pyo3 to 0.30.1, libc to 0.2.191, rand to 0.10.3, and toml to 1.2.0
- Updated zip to 9.3.0 and sysinfo to 0.40.1
- Updated Ace to 1.44.0 and highlight.js to 11.12.0 in web pages
- Updated JSZip to 3.10.2 and lz-string to 1.5.0 in web tools
- Updated Tailwind CSS to 4.3.4, Prettier to 3.9.10, and Wrangler to 4.158.0
- Updated WebAssembly wheel platform tags
- Added an app2exe install extra for PyInstaller
- Improved Python type hints and catchable API errors
- Fixed blit clipping, primitive and text drawing, and tilemap collisions
- Fixed capture and image saving with large images or extended palettes
- Fixed key repeat, modifier states, and mouse positioning
- Fixed duplicate gamepad startup registration and hotplug key mapping
- Fixed frame timing during long-running sessions
- Fixed MML timing, sound playback, and audio exports
- Fixed generated BGM timing and generation hangs
- Fixed resource saving, version parsing, and TMX imports
- Fixed data view lifetimes, sequence loss, and garbage collection deadlocks
- Fixed resource editing, input, and saving in Pyxel Editor and examples
- Fixed collisions in the shooter example
- Fixed view widths in the perspective example
- Fixed sound, enemy updates, and terrain collisions in bundled games
- Fixed app packaging, startup paths, overwrites, and directory handling
- Fixed app2exe imports, app names, and concurrent builds
- Fixed source encoding in app packaging, app2exe, and Code Maker
- Updated app2html to use the official versioned web runtime
- Fixed preservation of released web runtimes when building later versions
- Moved web apps' Pyodide runtime downloads to kitao.dev
- Fixed play and watch process cleanup
- Fixed web startup, resets, imports, and virtual gamepad resizing
- Fixed loading Python scripts and modules with a UTF-8 BOM in the Web Launcher
- Improved virtual gamepad diagonals, touch tracking, and short taps
- Fixed project loading, saving, downloads, and share URLs in web tools
- Improved web layouts, accessibility, and API reference search
- Fixed local web preview serving and restricted access to public files
- Improved rendering, audio, tilemap collision, and editor performance
- Fixed OpenGL cleanup on application shutdown
- Fixed gamepad cleanup during resets and application shutdown
- Improved wheel builds, release version checks, and SDL2 download verification
- Switched PyPI publishing to short-lived OIDC authentication
- Updated Undici to 7.30.2 to fix security vulnerabilities in web development
- Fixed Windows development setup and partial version updates
- Fixed playback timing in documentation GIFs
- Improved documentation and translations

## 2.9.9

- Updated Rust to nightly-2026-08-12 and Pyodide to 314.0.4
- Updated blip_buf to 0.2 and pyo3 to 0.29.2
- Added browser downloads for sound and music saves on Pyxel Web
- Fixed browser export filenames and empty screencast saves
- Fixed Image.from_image palette corruption with more than 256 colors
- Fixed app2exe imports of package submodules
- Fixed Pyxel Editor resource drops and number picker input
- Fixed Web Launcher and Code Maker share URLs pinning to a commit SHA

## 2.9.8

- Updated Rust to nightly-2026-07-14 and glow to 0.18
- Fixed crashes and partial updates from malformed resource and image data
- Fixed API calls during frame callbacks and window state preservation
- Fixed Web asset loading, imports, and memory retained across resets
- Fixed MML timing, note transitions, and resuming mixed PCM/note playback
- Fixed audio hangs from extreme tempos, pitches, and zero-duration repeats
- Fixed playing and saving sounds with empty tone banks
- Rejected invalid playback start times and zero-sample save durations
- Rejected invalid sound speeds, music indexes, and tone sample widths
- Fixed FFmpeg failures being reported as successful saves
- Improved rendering and audio performance

## 2.9.7

- Added a GIMP palette file for Pyxel's default colors
- Updated Pyodide to 314.0.2 and Rust to nightly-2026-07-05
- Updated SDL2 to 2.32.10 for Linux builds
- Fixed TMX imports with flipped tiles
- Fixed reversed slice assignment for Pyxel sequence objects
- Fixed music channel synchronization and audio after macOS app restarts
- Fixed playing or saving sounds with out-of-range tones
- Fixed escaping in generated HTML and browser file exports
- Fixed app packaging cleanup and palette loss on failed image imports
- Improved audio, resource saving, Web export, and editor performance
- Improved documentation and translations

## 2.9.6

- Raised the minimum Python version to 3.11
- Updated Pyodide to 314.0, Emscripten to 5.0.3, and SDL2 to 2.32.10
- Updated Rust to nightly-2026-06-12
- Updated pyo3 to 0.29, symphonia to 0.6, and sysinfo to 0.39
- Fixed WASM linking and wheel README packaging
- Trimmed encoder delay and padding from decoded PCM audio
- Rejected unresolved ties, invalid lengths, and unmatched repeats in MML
- Fixed primitive drawing and flipped blit clipping
- Fixed PCM playlist playback, seeking, and resuming after interruptions
- Fixed BGM generation hanging on empty custom chords
- Fixed crashes on malformed MML, resource palettes, and BDF fonts
- Fixed Pyxel Editor bank cutting, speed display, and color picking
- Fixed Pyxel MML Studio sample and legacy share URLs
- Improved drawing performance and Web page responsiveness
- Improved audio gain accuracy and profiler timing
- Improved documentation and translations

## 2.9.5

- Fixed self-referencing tilemap rendering
- Switched image color matching to plain RGB Euclidean distance
- Fixed Image.from_image accepting over 256 colors with include_colors
- Fixed Tone.sample_bits range allowing zero or shift-overflow values
- Fixed vibrato modulation skipped when MML period equals initial value
- Made Tone wavetable, sample_bits, and gain take effect mid-note
- Fixed sound memory leaks and audio synchronization
- Enabled WASM SIMD128 and improved Web startup and input performance
- Improved drawing performance
- Removed Tone.waveform and replaced Seq[T] with list[T] in type hints
- Added Tone.sample_bits and Channel.detune docs and refined translations

## 2.9.4

- Fixed Pyxel Editor palettes and color picking with more than 16 colors
- Rejected invalid gen_bgm presets
- Added explicit error for BDF fonts wider than 32 pixels
- Added Python 3.14 to PyPI classifiers

## 2.9.3

- Improved Web pages, share links, and translations

## 2.9.2

- Updated the bundled Pyxel wheel to 2.9.2

## 2.9.1

- Added line numbers to palette file parsing errors
- Fixed palette loader failing on whitespace-only lines
- Updated Pyxel MML Studio to use shorter share URLs
- Fixed Pyxel Web Launcher to load the latest version of each user app
- Enabled thin LTO and inlining hints in release builds
- Prevented zip path traversal in the play and app2exe commands
- Fixed relative path handling in the package command
- Fixed app2exe output colliding with the Pyxel app source directory
- Renamed get_pixel/tile/value accessor methods to pixel/tile/value
- Added custom chord progression support to bgm_generator
- Added Pyxel Web Launcher to the showcase
- Optimized rendering, audio, and parsing performance
- Refined documentation terminology and translations

## 2.9.0

- Redesigned the gen_bgm function to share code with Pyxel Composer
- Added the transp argument back to the gen_bgm function
- Made the transp, instr, and seed of the gen_bgm function required
- Added Cargo.lock to version control for reproducible builds
- Added the resize function to change the screen size at runtime
- Fixed wrong screencast last-frame delay on frame drops
- Raised minimum Python version to 3.10

## 2.8.10

- Fixed WASM public API functions lost by const refactor
- Renamed user guide 'Tools' section to 'Examples & Tools'

## 2.8.9

- Improved rendering and audio performance
- Fixed memory leaks in MML playback
- Fixed tilemap editor selection and rendering
- Removed undefined constants from type hints and API reference
- Added frame pipeline and input injection to headless mode

## 2.8.8

- Added GitHub issue and discussion templates
- Fixed MML audio engine edge cases
- Fixed editor input and copy/paste issues
- Fixed temporary image, tilemap, and sound memory leaks
- Fixed doc generator stripping HTML tags inside inline code
- Changed the tilemap tile coordinate type from u8 to u16
- Fixed mouse coordinate handling on startup

## 2.8.7

- Updated script-test.html showcase example
- Fixed headless mode to run the same frame loop as normal mode
- Added SIGINT handling to allow Ctrl+C during event loop
- Added filename option to screenshot and screencast
- Removed the 'packages' option from Pyxel Web Launcher

## 2.8.6

- Fixed Web keyboard keys sticking

## 2.8.5

- Improved drawing, display updates, and GIF capture performance
- Increased the maximum color palette size from 255 to 256
- Enabled Python atexit handlers on program termination
- Enabled audio playback in headless mode
- Fixed Web keyboard keys sticking on rapid input
- Migrated User Examples from GitHub wiki to a dedicated gh-pages site

## 2.8.4

- Added multilingual guides and simplified the README
- Moved Web pages to web/ with redirects from their previous URLs
- Replaced Tailwind CDN with a local build
- Fixed arrow keys not working in Safari
- Fixed sound editor crashes when playback reaches the end of notes

## 2.8.3

- Added URL loading support to Pyxel Code Maker
- Changed Pyxel Code Maker to load its initial project from a ZIP file
- Added docstrings to type hints from the API reference
- Added the editor manual in 12 languages

## 2.8.2

- Prioritized system SDL2 over bundled SDL2 on Linux
- Added external file drop support for web-based editor
- Fixed crash when dropping non-image files on the image editor
- Fixed crash when dropping non-TMX files on the tilemap editor

## 2.8.1

- Removed URL loading from Pyxel Code Maker
- Added system SDL2 fallback for non-X11/Wayland Linux environments

## 2.8.0

- Reverted default window icon padding
- Added project sharing via Gist, GitHub, and URL to Pyxel Code Maker
- Changed Pyxel Web Launcher URL format from dot to slash separators
- Added drag-and-drop for .py and .pyxres files in Pyxel Code Maker
- Fixed deprecated warning in vortexion.pyxapp

## 2.7.12

- Added channel count info to the gen_bgm instr descriptions
- Added preset mood descriptions to the gen_bgm API reference
- Fixed quit causing fatal error on web

## 2.7.11

- Added headless guards to platform facade layer

## 2.7.10

- Added the headless argument to the init function
- Added padding to default window icon for better OS integration

## 2.7.9

- Aligned the 3D coordinate system so rot=(0,0,0) matches 2D screen axes
- Renamed the cam parameter to pos in 3D drawing functions
- Fixed reversed FOV controls (T/G keys) in the perspective example

## 2.7.8

- Unified README installation instructions across platforms
- Simplified venv setup with --upgrade-deps
- Fixed inconsistent naming and return types in Rust and Python
- Added console.error output for WASM runtime errors
- Added Example 19 for perspective rendering
- Added the blt3d and bltm3d functions for pseudo-3D perspective rendering
- Updated glow crate to version 0.17

## 2.7.7

- Added Wayland native driver preference
- Migrated Linux CI to manylinux_2_28 (dropped i686 support)
- Fixed mouse input on Linux with cross-compiled SDL2

## 2.7.6

- Fixed mouse not working on Wayland with XWayland fallback
- Consolidated manylinux options in Makefile

## 2.7.5

- Fixed SDL2 mouse handling on Wayland and outside the window

## 2.7.4

- Fixed module import failure after directory change
- Added VS Code extension info to the README files
- Fixed mouse not working on Wayland and in virtual machines

## 2.7.3

- Improved error handling and unified error messages
- Rewrote examples 06 and 07 for consistency
- Added VS Code extension
- Added MCP server for AI-assisted development
- Added KMSDRM video driver for embedded Linux devices

## 2.7.2

- Added manual pages for Pyxel Code Maker and Pyxel MML Studio
- Removed the version number from the pyxel command in the README files
- Revamped Pyxel Web documentation and the FAQ for clarity
- Removed keyword-only separators from pyi and PyO3 bindings

## 2.7.1

- Redesigned Pyxel Examples page as Pyxel Showcase
- Improved web tools with i18n support and other enhancements
- Added API Reference page for Pyxel Web
- Fixed type hints in pyi for Seq, Tilemap, Sound, and Music

## 2.7.0

- Removed mutexes for resource types to improve performance
- Renamed internal Python module to pyxel_binding
- Optimized drawing performance with bulk fills and reduced overhead
- Renamed the pyxel-core public API to idiomatic Rust names
- Refactored imports and cleanup across Rust, Python, and JS

## 2.6.9

- Restructured project layout and reorganized Rust crates
- Removed crates.io publishing from release workflow
- Added pre-release versioning support for PyPI
- Added Python list-like operations to sequence types
- Fixed Linux SDL2 build to include X11/Wayland/ALSA/PulseAudio drivers

## 2.6.8

- Bundled SDL2 in Linux wheels for easier installation
- Renamed the SDL2 feature flags to sdl2_system and sdl2_bundle
- Updated Linux CI SDL2 version to 2.32.0

## 2.6.7

- Refined the Makefile for safer WASM builds
- Renamed and simplified tools scripts
- Updated Pyxel thanks image
- Fixed keyboard input for non-US layouts on the web version
- Removed the version update check from the pyxel command

## 2.6.6

- Reduced synth load with fixed-point amplitude mixing
- Reduced PCM load with fixed-point mixing
- Fixed the gen_bgm function parity and seed determinism
- Removed the transp argument from the gen_bgm function
- Added BGM generation feature to Example 15
- Updated toml crate to version 1.0
- Updated zip crate to version 8.1

## 2.6.5

- Removed unnecessary files to reduce the wheel size
- Added the gen_bgm function for automatic BGM generation and playback
- Added the clamp function
- Added the collide method to Tilemap
- Updated Examples 10 and 15 to use collide
- Updated the sgn function to preserve input types in Python
- Updated rand crate to version 0.10
- Updated rand_xoshiro crate to version 0.8

## 2.6.4

- Removed unnecessary files to reduce the wheel size

## 2.6.3

- Adjusted initialization order for the web version
- Normalized HTML doctypes to lowercase
- Added the pcm method to Sound for audio playback
- Added Example 18 for audio playback
- Renamed incl_colors to include_colors in Image

## 2.6.2

- Updated Pyodide to version 0.29.3
- Updated pyo3 crate to version 0.28
- Disabled pinch/double-tap zoom on mobile browsers
- Fixed loading of additional files in Pyxel Code Maker

## 2.6.1

- Increased audio buffer size to 1024 for the web version
- Updated Pyodide to version 0.29.2
- Updated sysinfo crate to version 0.38

## 2.6.0

- Added font rendering feature using TTF and OTF fonts
- Updated Example 13 to demonstrate custom font rendering

## 2.5.13

- Fixed memory leak in MML parser
- Added slur (legato) support to MML
- Added links to tool manuals in the README files

## 2.5.12

- Fixed double slashes in README-abspath URLs
- Refined the README files
- Renamed scripts directory to tools
- Updated Pyodide to version 0.29.1
- Updated Rust to version nightly-2025-12-10
- Updated image crate to version 0.25
- Updated sysinfo crate to version 0.37

## 2.5.11

- Updated web version to display all errors
- Improved error handling for the web version
- Updated gif crate to version 0.14
- Updated zip crate to version 7.0
- Updated the quit function behavior in the web version
- Downgraded the image crate to version 0.24

## 2.5.10

- Updated Pyodide to version 0.29.0
- Updated pyo3 crate to version 0.27
- Added Pyxel Code Maker web page
- Added Pyxel Code Maker zip file support to the play command

## 2.5.9

- Added the load_pal and save_pal functions
- Enabled palette file loading for new files in Pyxel Editor
- Enabled automatic color picker size adjustment in Pyxel Editor
- Updated Pyodide to version 0.28.3
- Updated Emscripten to version 4.0.9
- Updated SDL2 to version 2.32.0
- Updated web pages to refer to the main branch
- Updated zip crate to version 6.0

## 2.5.8

- Set the desktop OpenGL internal format to GL_R8
- Fixed Tilemap.data_ptr to expose full map data
- Updated build environment version for Mac to macOS 15

## 2.5.7

- Specified Tailwind CSS version 3.4.17 for web pages
- Added links to web tools and examples for Pyxel in the README files
- Updated URL on reload in Pyxel MML Studio
- Improved usability of Pyxel MML Studio
- Enabled parent HTML window to control the initial input wait

## 2.5.6

- Updated Pyxel MML Studio to use compressed URLs
- Improved usability of Pyxel MML Studio
- Updated design of the web pages

## 2.5.5

- Updated exe packaging for the reset function with PyInstaller
- Fixed touch device detection for Firefox in the web version
- Reworked the reset function and the play command behavior
- Removed extra directories after the app2exe command
- Improved automatic file download for the web version
- Adjusted error output display size in the web version
- Updated tone selection to use 0 for non-existent tone numbers
- Separated the web MML commands into the Pyxel MML Studio page

## 2.5.4

- Added two Pyxel apps by Adam for the app launcher
- Fixed Example 17 Python command execution issue
- Fixed the reset function issue when called inside pyxapp
- Updated design of the web pages
- Updated zip crate to version 5.0

## 2.5.3

- Updated HTML pages to use the latest Pyxel from CDN
- Added a gamepad shortcut for the reset operation
- Excluded GIF and ZIP files from Pyxel application files
- Added START and BACK buttons to the virtual gamepad for the web

## 2.5.2

- Fixed cargo publish error by adding features sdl2_bundle
- Added an environment variable for the reset function's window state
- Added three sample games from the Pyxel book
- Added Example 17 for the app launcher and the reset function
- Updated pyo3 crate to version 0.26
- Added gamepad support to Example 15

## 2.5.1

- Updated the reset function to preserve environment variables
- Fixed cargo publish error by adding features sdl2
- Added line break support for custom font rendering
- Fixed app2exe issue with white spaces

## 2.5.0

- Refactored the platform abstraction layer
- Reduced error output in the web version
- Added the reset function
- Added automatic use of old_mml when '~' is used
- Fixed delayed sound playback on Android browsers
