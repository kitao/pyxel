import pyxel

from ..canvas import region
from ..resources import has_image_data, has_sound, has_tilemap_data, used_sounds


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
            if has_tilemap_data(tm) and isinstance(tm.imgsrc, int)
        }
        return used | {i for i, img in enumerate(bank) if has_image_data(img)}
    if kind == "TILEMAP":
        return {i for i, tm in enumerate(bank) if has_tilemap_data(tm)}
    if kind == "SOUNDS":
        return used_sounds() | {i for i, sound in enumerate(bank) if has_sound(sound)}
    return {i for i, music in enumerate(bank) if any(len(seq) for seq in music.seqs)}


# Preserve contiguous sound groups. Try the tightest fit first, then
# reconsider earlier placements if they would force an overwrite.
def sound_slots(size, groups, blocked):
    runs = []
    start = 0
    for end in sorted(i for i in blocked if 0 <= i < size) + [size]:
        if end > start:
            runs.append((end - start, start))
        start = end + 1
    total = sum(count for _, count in groups)
    if total > sum(length for length, _ in runs):
        return {}
    # Keep the file order when the whole set fits together.
    for length, start in runs:
        if length >= total:
            result = {}
            for i, count in groups:
                result[i] = start
                start += count
            return result

    groups = sorted(groups, key=lambda pair: -pair[1])
    pending = [(runs, {})]
    visited = set()
    # Bound search on unusually large, fragmented banks. The regular
    # placement still requires confirmation before replacing anything.
    while pending and len(visited) < 4096:
        runs, result = pending.pop()
        if len(result) == len(groups):
            return result
        runs.sort(reverse=True)
        sizes = tuple(length for length, _ in runs)
        if sizes in visited:
            continue
        visited.add(sizes)
        i, count = groups[len(result)]
        for j, (length, start) in enumerate(runs):
            if length < count:
                break
            if j and sizes[j - 1] == length:
                continue
            rest = runs[:j] + runs[j + 1 :]
            if length > count:
                rest.append((length - count, start + count))
            pending.append((rest, {**result, i: start}))
    return {}


# Prefer an empty run, then the one that replaces the fewest occupied slots.
def free_slot(size, count, taken, occupied, reserved):
    best, fewest = 0, (count + 1, 0)
    for start in range(size - count + 1):
        slots = range(start, start + count)
        if not taken.isdisjoint(slots):
            continue
        cost = sum(i in occupied for i in slots), sum(i in reserved for i in slots)
        if cost == (0, 0):
            return start
        if cost < fewest:
            best, fewest = start, cost
    return best


# An unchecked source keeps its original number in the destination.
def source_slots(rows):
    return {
        (item["kind"], item["index"] + i): dest + i
        for item, dest in rows
        for i in range(item["count"])
    }


def references(item):
    if item["kind"] == "TILEMAP":
        return "IMAGE", (item["imgsrc"],)
    if item["kind"] == "MUSIC":
        return "SOUNDS", item["sounds"]
    return None


def missing_reference(item, slots):
    ref = references(item)
    if not ref:
        return None
    kind, indices = ref
    limit = len(banks()[kind])
    for index in indices:
        if (kind, index) not in slots and not 0 <= index < limit:
            return kind, index
    return None


# Resolve every destination and reference before replacing the first bank.
def import_resources(rows, color_count):
    project = banks()
    slots = source_slots(rows)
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
        if missing := missing_reference(item, slots):
            kind, index = missing
            raise ValueError(f"MISSING {kind} {index}")

    replacements = {}
    for item, dest in rows:
        kind, source = item["kind"], item["data"]
        if kind == "IMAGE":
            if max(bytes(source.data_ptr()), default=0) >= color_count:
                raise ValueError("THIS IMAGE USES COLORS OUTSIDE THE PROJECT PALETTE")
            value = region(source, 0, 0, source.width, source.height)
        elif kind == "TILEMAP":
            value = region(source, 0, 0, source.width, source.height)
            value.imgsrc = slots.get(("IMAGE", item["imgsrc"]), item["imgsrc"])
        elif kind == "MUSIC":
            value = pyxel.Music()
            value.set(*[[slots.get(("SOUNDS", k), k) for k in seq] for seq in source])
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
