#
# Prerequisites:
#   - git, make, cmake, rustup, Python 3.11+, Node.js 22.19.0+
#   - Windows: Git Bash
#   - Linux: python3-pip, python3-venv, clang, libclang-dev, libsdl2-dev 2.32.10
#
# Setup once:
#   - ./scripts/setup_venv (replaces an existing .venv directory)
#   - npm ci --prefix web
#   - npx --prefix web playwright install --with-deps chromium webkit
#
# Each new shell:
#   - macOS/Linux: source .venv/bin/activate
#   - Windows (Git Bash): source .venv/Scripts/activate
#
# Common checks:
#   - Format: make format
#   - Test: make test (Python/Rust/JavaScript; builds and installs native)
#
# Native:
#   - Lint: make lint
#   - Build: make clean build
#   - Run: make run
#
# WASM:
#   - Local lint, build, and run use Pyodide's Emscripten version (5.0.3).
#     Source its emsdk environment in each new shell.
#   - Lint: make lint-wasm
#   - Build a development wheel in dist/: make build-wasm
#   - Run the local Showcase with that build: make run-wasm
#   - With make run-wasm running in another shell, test its development wheel:
#     PYXEL_TEST_SHOWCASE_URL=http://127.0.0.1:8000 make test
#   - Release: run ./scripts/update_version <version>, then
#     cargo update --workspace --manifest-path crates/Cargo.toml.
#     Commit the version changes and lockfile, then run the build-wasm
#     workflow on that source commit.
#     On that clean checkout, run make setup-wasm-github RUN_ID=<Actions run ID>
#     with gh installed. Commit the wheel directly on top of the source commit.
#
# Web pages:
#   - Rebuild the stylesheet: make pages
#   - Build the site in dist/site/: ./scripts/build_site
#   - Social image: node web/scripts/build-og.mjs
#   - Test: npm test --prefix web (Node.js), npm run test:browser --prefix web
#

# Project directories
ROOT_DIR := .
CRATES_DIR := $(ROOT_DIR)/crates
DIST_DIR := $(ROOT_DIR)/dist
PYTHON_DIR := $(ROOT_DIR)/python
SCRIPTS_DIR := $(ROOT_DIR)/scripts
WASM_DIR := $(ROOT_DIR)/wasm
WEB_DIR := $(ROOT_DIR)/web

# Extensionless Python scripts, passed to ruff explicitly since it only discovers *.py files
PYTHON_SCRIPTS = $(shell grep -sl '^\#!/usr/bin/env python3' $(SCRIPTS_DIR)/*)

# Build targets
PYEMSCRIPTEN_PLATFORM_VERSION := 2026_0
SOURCE_DATE_EPOCH ?= 315532800
TARGET ?= $(shell rustc -vV | awk '/^host:/ {print $$2}')
WASM_TARGET := wasm32-unknown-emscripten

export SOURCE_DATE_EPOCH

# WASM path remap flags
REMAP_SRC_PATH := $(abspath $(ROOT_DIR))
REMAP_USER_HOME ?= /user
RUST_REMAP_FLAGS := --remap-path-prefix=$(REMAP_SRC_PATH)=/src/pyxel
WASM_PREFIX_MAP_FLAGS := -ffile-prefix-map=$(REMAP_SRC_PATH)=/src/pyxel
ifneq ($(HOME),)
RUST_REMAP_FLAGS += --remap-path-prefix=$(HOME)=$(REMAP_USER_HOME)
WASM_PREFIX_MAP_FLAGS += -ffile-prefix-map=$(HOME)=$(REMAP_USER_HOME)
endif

# Build options
CARGO_OPTS := --release --target $(TARGET)

ifeq ($(TARGET),$(WASM_TARGET))
export MATURIN_PYEMSCRIPTEN_PLATFORM_VERSION := $(PYEMSCRIPTEN_PLATFORM_VERSION)
# Link SDL2 from the PIC cache so the relocatable side module resolves it statically
EM_SDL2_PIC_DIR := $(shell em-config CACHE)/sysroot/lib/wasm32-emscripten/pic
RUSTFLAGS += \
	$(RUST_REMAP_FLAGS) \
	-C panic=abort \
	-C target-feature=+simd128 \
	-C link-arg=-fwasm-exceptions \
	-C link-arg=-sSIDE_MODULE=2 \
	-C link-arg=-L$(EM_SDL2_PIC_DIR) \
	-C link-arg=-lSDL2 \
	-C link-arg=-lhtml5
CFLAGS += $(WASM_PREFIX_MAP_FLAGS)
CXXFLAGS += $(WASM_PREFIX_MAP_FLAGS)
CARGO_OPTS += -Zbuild-std=std,panic_abort
endif

ifneq (,$(or $(findstring windows,$(TARGET)),$(findstring darwin,$(TARGET))))
CARGO_OPTS += --features sdl2_static
else
CARGO_OPTS += --features sdl2_dynamic
endif

# Tool options
CLIPPY_OPTS := --all-targets -q -- --no-deps -D warnings
MATURIN_OPTS := --manylinux off

# PyO3 environment
ifneq ($(TARGET),$(WASM_TARGET))
PYTHON ?= python3
PYO3_PYTHON ?= $(shell which $(PYTHON))
PYO3_ENVIRONMENT_SIGNATURE ?= $(shell $(PYTHON) -c \
	"import sys,platform; v=sys.version_info; \
	a=platform.architecture()[0]; \
	print(f'{sys.implementation.name}-{v.major}.{v.minor}-{a}')")

lint build install test run: export PYO3_PYTHON := $(PYO3_PYTHON)
lint build install test run: export PYO3_ENVIRONMENT_SIGNATURE := $(PYO3_ENVIRONMENT_SIGNATURE)
endif

.PHONY: \
	all clean distclean update format lint build build-wheel install test run \
	clean-wasm lint-wasm build-wasm run-wasm setup-wasm-github \
	pages

all: build

clean:
	@cd $(CRATES_DIR); cargo clean --target $(TARGET)

distclean:
	@rm -rf $(DIST_DIR)
	@rm -rf $(CRATES_DIR)/target

update:
	@rustup -q update
	@cargo -q install cargo-outdated
	@cd $(CRATES_DIR); cargo -q update
	@cd $(CRATES_DIR); cargo -q outdated --workspace --root-deps-only
	@pip3 install --upgrade pip
	@pip3 -q install -U -r $(PYTHON_DIR)/requirements.txt

format:
	@cd $(CRATES_DIR); cargo fmt -- --emit=files
	@ruff format $(ROOT_DIR) $(PYTHON_SCRIPTS)
	@npx --no-install --prefix $(ROOT_DIR)/web prettier --write --log-level warn \
		"$(ROOT_DIR)/.vscode/settings.json" \
		"$(ROOT_DIR)/.github/workflows/*.{yml,yaml}" \
		"$(WASM_DIR)/**/*.{css,html,js,json}" \
		"$(PYTHON_DIR)/pyxel/examples/cube/tools/*.js" \
		"$(WEB_DIR)/**/*.{css,html,js,json}" \
		"!$(WEB_DIR)/styles.css"
	@$(SCRIPTS_DIR)/format_prose

lint:
	@cd $(CRATES_DIR); cargo clippy $(CARGO_OPTS) $(CLIPPY_OPTS)
	@ruff check $(ROOT_DIR) $(PYTHON_SCRIPTS)

# Share the wheel build when several goals include an installation.
build: $(if $(filter install test run,$(MAKECMDGOALS)),install,build-wheel)

build-wheel install:
	@$(SCRIPTS_DIR)/update_version --check-build
	@rustup component add rust-src
	@rustup target add $(TARGET)
	@$(SCRIPTS_DIR)/generate_pyi_docstrings
	@$(SCRIPTS_DIR)/generate_docs
	@cp LICENSE $(PYTHON_DIR)/pyxel
	@cp README.md $(PYTHON_DIR)/pyxel
	@mkdir -p "$(DIST_DIR)"
	@set -e; wheel_dir=$$(mktemp -d "$(abspath $(DIST_DIR))/wheel-XXXXXX"); \
		trap 'rm -rf "$$wheel_dir"' EXIT; \
		(cd "$(PYTHON_DIR)" && \
		RUSTFLAGS="$(RUSTFLAGS)" \
		CFLAGS="$(CFLAGS)" \
		CXXFLAGS="$(CXXFLAGS)" \
		maturin build -o "$$wheel_dir" $(CARGO_OPTS) $(MATURIN_OPTS)); \
		if [ "$(TARGET)" = "$(WASM_TARGET)" ]; then \
			$(SCRIPTS_DIR)/check_wasm_wheel --dist-dir "$$wheel_dir"; \
		fi; \
		set -- "$$wheel_dir"/*.whl; \
		if [ "$@" = install ] && { [ "$$#" -ne 1 ] || [ ! -f "$$1" ]; }; then \
			echo "Expected one wheel to install" >&2; exit 1; \
		fi; \
		mv "$$wheel_dir"/* "$(DIST_DIR)/"; \
		if [ "$@" = install ]; then \
			pip3 install --force-reinstall "$(DIST_DIR)/$${1##*/}"; \
		fi

test: install
	@cd $(ROOT_DIR); python -m pytest python/tests/ -v
	@cd $(CRATES_DIR); cargo test -p pyxel-core $(CARGO_OPTS)
	@cd $(WEB_DIR); npm test
	@cd $(WEB_DIR); npm run test:browser

run: install
	@$(SCRIPTS_DIR)/check_window_startup
	@$(SCRIPTS_DIR)/run_examples

clean-wasm:
	@$(MAKE) clean TARGET=$(WASM_TARGET)

lint-wasm:
	@$(MAKE) lint TARGET=$(WASM_TARGET)

build-wasm:
	@embuilder build sdl2 --pic
	@$(MAKE) build TARGET=$(WASM_TARGET)

run-wasm: build-wasm
	@$(SCRIPTS_DIR)/start_showcase --wheel "$$($(SCRIPTS_DIR)/check_wasm_wheel --print-path)"

setup-wasm-github:
	@$(SCRIPTS_DIR)/install_wasm_wheel --github-run "$$RUN_ID"

pages:
	@cd $(ROOT_DIR)/web && npx @tailwindcss/cli -i styles/input.css -o styles.css --minify
