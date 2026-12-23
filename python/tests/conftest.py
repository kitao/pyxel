import gc
from pathlib import Path

import pytest
import pyxel
from _capture import compare_or_update_all  # type: ignore[reportMissingImports]

ASSETS_DIR = Path(__file__).parent.parent / "pyxel" / "examples" / "assets"

# Pytest option and ordering hooks


def pytest_addoption(parser):
    parser.addoption(
        "--update-references",
        action="store_true",
        help="Update reference files instead of comparing",
    )


def pytest_collection_modifyitems(items):
    # Run subprocess-based regression tests last so cheap failures surface early.
    regression = []
    others = []

    for item in items:
        path = str(item.fspath)
        if any(name in path for name in ("test_apps", "test_examples", "test_editor")):
            regression.append(item)
        else:
            others.append(item)

    items[:] = others + regression


# Shared fixtures


@pytest.fixture(scope="session")
def update_references(request):
    return request.config.getoption("--update-references")


@pytest.fixture(scope="session", autouse=True)
def init_pyxel():
    pyxel.init(160, 120, headless=True)


@pytest.fixture(scope="module", autouse=True)
def collect_pyxel_cycles():
    # Pytest releases the previous test's arguments after fixture teardown.
    # Collect cycles holding thread-bound Pyxel objects before workers start.
    gc.collect()


@pytest.fixture(autouse=True)
def reset_pyxel_state():
    pyxel.clip()
    pyxel.camera()
    pyxel.pal()
    pyxel.dither(1.0)
    pyxel.rseed(0)
    pyxel.nseed(0)
    yield


@pytest.fixture
def assets_dir():
    return ASSETS_DIR


@pytest.fixture(scope="session")
def panic_exception():
    # PyO3 creates PanicException in an unimportable module.
    with pytest.raises(BaseException) as exc_info:
        pyxel.btnv(pyxel.KEY_A)
    panic_type = exc_info.type
    assert not issubclass(panic_type, Exception)
    assert (panic_type.__module__, panic_type.__name__) == (
        "pyo3_runtime",
        "PanicException",
    )
    return panic_type


@pytest.fixture
def compare_screenshots(update_references):
    def _compare(name, results, refs_dir):
        compare_or_update_all(name, results, refs_dir, update_references)

    return _compare
