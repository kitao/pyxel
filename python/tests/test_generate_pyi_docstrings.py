import ast
import importlib.util
import json
from importlib.machinery import SourceFileLoader
from pathlib import Path

import pytest

MODULE_PATH = Path(__file__).parents[2] / "scripts" / "generate_pyi_docstrings"


def test_add_docstrings_normalizes_overload_groups():
    generator = _load_generate_pyi_docstrings()
    content = """\
from typing import overload

@overload
def clip() -> None: ...
@overload
def clip(x: int) -> None: ...
def clip(x: int | None = None) -> None: ...

"""
    doc_map = {
        (None, "clip"): {
            "description": {"en": "Set the clipping area."},
            "params": [
                {
                    "name": "x",
                    "description": {"en": "X coordinate"},
                }
            ],
        }
    }

    result = generator._add_docstrings(content, doc_map)

    assert result.count("def clip(") == 2
    assert result.count("Set the clipping area.") == 1
    assert "def clip(x: int | None = None)" not in result
    assert 'def clip() -> None:\n    """Set the clipping area.' in result
    assert "def clip(x: int) -> None: ...\n\n" not in result


@pytest.mark.parametrize("class_name", ["Image", "Tilemap"])
def test_class_fallback_adapts_destination_without_mutating_module(class_name):
    generator = _load_generate_pyi_docstrings()
    source = {
        "description": {"en": "Clear the screen with color col."},
        "params": [{"name": "col", "description": {"en": "Drawing color"}}],
    }
    item = generator._fallback_item(class_name, "cls", {(None, "cls"): source})

    assert source == {
        "description": {"en": "Clear the screen with color col."},
        "params": [{"name": "col", "description": {"en": "Drawing color"}}],
    }
    if class_name == "Image":
        assert item == {
            "description": {"en": "Clear the image with color col."},
            "params": [{"name": "col", "description": {"en": "Drawing color"}}],
        }
    else:
        assert item == {
            "description": {"en": "Clear the tilemap with tile."},
            "params": [
                {"name": "tile", "description": {"en": "Tile (image_tx, image_ty)"}}
            ],
        }


def test_tilemap_drawing_descriptions_use_tiles_instead_of_pixels_and_colors():
    generator = _load_generate_pyi_docstrings()
    data = json.loads(generator.API_REF_JSON.read_bytes())
    stub = generator._strip_docstrings(generator.PYI_PATH.read_text(encoding="utf-8"))
    result = generator._add_docstrings(stub, generator._build_doc_map(data))

    tilemap = next(
        node
        for node in ast.parse(result).body
        if isinstance(node, ast.ClassDef) and node.name == "Tilemap"
    )
    docs = {
        method.name: ast.get_docstring(method)
        for method in tilemap.body
        if isinstance(method, ast.FunctionDef)
        and any(arg.arg == "tile" for arg in method.args.args)
    }
    assert docs
    for name, doc in docs.items():
        assert doc and "tile:" in doc, name
        description = doc.splitlines()[0]
        assert "tile" in description, name
        assert "color" not in description and "pixel" not in description, name


def test_docstring_links_preserve_label_and_url():
    generator = _load_generate_pyi_docstrings()
    item = {
        "description": {
            "en": "See [Commands](https://example.com/commands) for syntax."
        }
    }
    assert generator._make_docstring(item, "    ") == [
        '    """See Commands (https://example.com/commands) for syntax."""'
    ]


def _load_generate_pyi_docstrings():
    loader = SourceFileLoader("generate_pyi_docstrings_test", str(MODULE_PATH))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec is not None
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module
