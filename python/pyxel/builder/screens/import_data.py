import pyxel

from .. import sample
from ..canvas import region


def banks():
    return {
        "IMAGE": pyxel.images,
        "TILEMAP": pyxel.tilemaps,
        "SOUNDS": pyxel.sounds,
        "MUSIC": pyxel.musics,
    }


def occupied_slots(kind):
    bank = banks()[kind]
    if kind == "IMAGE":
        used = {
            tm.imgsrc
            for tm in pyxel.tilemaps
            if sample.has_tilemap_data(tm) and isinstance(tm.imgsrc, int)
        }
        return used | {i for i, img in enumerate(bank) if sample.has_image_data(img)}
    if kind == "TILEMAP":
        return {i for i, tm in enumerate(bank) if sample.has_tilemap_data(tm)}
    if kind == "SOUNDS":
        return sample.used_sounds() | {
            i for i, sound in enumerate(bank) if sample.has_sound(sound)
        }
    return {i for i, music in enumerate(bank) if any(len(seq) for seq in music.seqs)}


# Resolve every destination and reference before replacing the first bank.
def import_resources(rows):
    project = banks()
    slots = {}
    targets = set()
    for item, dest in rows:
        kind = item["kind"]
        for i in range(item["count"]):
            key = (kind, dest + i)
            if not 0 <= dest + i < len(project[kind]):
                raise ValueError(f"{kind} {dest + i} IS OUTSIDE THE PROJECT")
            if key in targets:
                raise ValueError(f"TWO ITEMS TARGET {kind} {dest + i}")
            targets.add(key)
            slots[kind, item["index"] + i] = dest + i

    def reference(kind, index):
        slot = slots.get((kind, index), index)
        if not 0 <= slot < len(project[kind]):
            raise ValueError(f"MISSING {kind} {index}")
        return slot

    replacements = {}
    for item, dest in rows:
        kind, source = item["kind"], item["data"]
        if kind == "IMAGE":
            if max(bytes(source.data_ptr()), default=0) >= 16:
                raise ValueError("THIS IMAGE USES COLORS OUTSIDE THE BUILDER PALETTE")
            value = region(source, 0, 0, source.width, source.height)
        elif kind == "TILEMAP":
            value = region(source, 0, 0, source.width, source.height)
            value.imgsrc = reference("IMAGE", item["imgsrc"])
        elif kind == "MUSIC":
            value = pyxel.Music()
            value.set(*[[reference("SOUNDS", k) for k in seq] for seq in source])
        else:
            for i, sound in enumerate(source):
                value = pyxel.Sound()
                value.notes[:] = sound.notes
                value.tones[:] = sound.tones
                value.volumes[:] = sound.volumes
                value.effects[:] = sound.effects
                value.speed = sound.speed
                replacements[kind, dest + i] = value
            continue
        replacements[kind, dest] = value
    return replacements
