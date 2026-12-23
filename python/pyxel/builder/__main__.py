import sys

from ..cli import run_builder

if len(sys.argv) > 2:
    sys.exit("usage: python -m pyxel.builder [PYXEL_RESOURCE_FILE(.pyxres)]")
run_builder(*sys.argv[1:])
