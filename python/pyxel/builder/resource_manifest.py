import tomllib
from dataclasses import dataclass
from zipfile import ZipFile

import pyxel


@dataclass
class ResourceItem:
    kind: str
    index: int
    count: int = 1
    needs: str = ""
    thumb: object = None

    @property
    def name(self):
        return f"{self.kind} {self.index}" + (
            f"-{self.index + self.count - 1}" if self.count > 1 else ""
        )


def read_manifest(path):
    # Inspect the source without loading it into the open document.
    with ZipFile(path) as archive, archive.open("pyxel_resource.toml") as member:
        resource = tomllib.load(member)
    items = []
    for i, image in enumerate(resource.get("images", ())):
        rows = image["data"]
        if any(any(row) for row in rows):
            thumb = pyxel.Image(31, 15)
            for y in range(15):
                for x in range(31):
                    if y * 8 < image["height"] and x * 4 < image["width"]:
                        row = rows[min(y * 8, len(rows) - 1)]
                        thumb.pset(x, y, row[min(x * 4, len(row) - 1)])
            items.append(ResourceItem("IMAGE", i, thumb=thumb))
    for i, tm in enumerate(resource.get("tilemaps", ())):
        if any(any(row) for row in tm["data"]):
            items.append(ResourceItem("TILEMAP", i, needs=f"IMAGE {tm['imgsrc']}"))
    sounds = [i for i, s in enumerate(resource.get("sounds", ())) if s["notes"]]
    if sounds:
        items.append(ResourceItem("SOUNDS", sounds[0], sounds[-1] - sounds[0] + 1))
    for i, m in enumerate(resource.get("musics", ())):
        keys = [k for seq in m["seqs"] for k in seq]
        if keys:
            items.append(
                ResourceItem("MUSIC", i, needs=f"SOUNDS {min(keys)}-{max(keys)}")
            )
    return items
