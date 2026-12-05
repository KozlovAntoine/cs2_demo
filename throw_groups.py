import math
from collections import defaultdict
from itertools import product


RADAR_GROUP_RADIUS = 4  # Percent of the radar width.
# Source coordinates use inches. Valve documents this in src/public/vphysics_interface.h.
METERS_PER_GAME_UNIT = 0.0254
THROW_GROUP_SIZE_METERS = 2
THROW_GROUP_SIZE_UNITS = THROW_GROUP_SIZE_METERS / METERS_PER_GAME_UNIT


def positions_close(first, second):
    return (len(first) == len(second) == 3 and all(
        math.isfinite(a) and math.isfinite(b) and abs(a - b) <= THROW_GROUP_SIZE_UNITS
        for a, b in zip(first, second)
    ))


NEIGHBOUR_CELLS = tuple(product((-1, 0, 1), repeat=3))


def duplicate_links(clips):
    """Pairs of clips of the same kind whose launch and activation both fall in the group box."""
    size = THROW_GROUP_SIZE_UNITS
    cells = defaultdict(list)
    links = defaultdict(list)
    points = []
    for index, clip in enumerate(clips):
        launch, impact = clip.get("launch"), clip.get("impact")
        if not (isinstance(launch, list) and isinstance(impact, list) and len(launch) == len(impact) == 3
                and all(isinstance(value, (int, float)) and math.isfinite(value) for value in (*launch, *impact))):
            points.append(None)
            continue
        # Same test as positions_close, written out: it runs for every pair of nearby clips of a map.
        lx, ly, lz = launch
        ix, iy, iz = impact
        points.append((lx, ly, lz, ix, iy, iz))
        kind = clip["kind"]
        cx, cy, cz = math.floor(lx / size), math.floor(ly / size), math.floor(lz / size)
        for dx, dy, dz in NEIGHBOUR_CELLS:
            for other in cells.get((kind, cx + dx, cy + dy, cz + dz), ()):
                ox, oy, oz, jx, jy, jz = points[other]
                if (abs(lx - ox) <= size and abs(ly - oy) <= size and abs(lz - oz) <= size
                        and abs(ix - jx) <= size and abs(iy - jy) <= size and abs(iz - jz) <= size):
                    links[index].append(other)
                    links[other].append(index)
        cells[(kind, cx, cy, cz)].append(index)
    return links


def group_throws(clips, previous, *, removed=()):
    representatives = defaultdict(list)
    for clip in (*previous, *removed):
        representatives[clip["kind"]].append(clip)

    kept = []
    occurrences = defaultdict(list)
    for clip in clips:
        candidates = representatives[clip["kind"]]
        # Both 3D endpoints must match the same throw, including removed videos.
        matches = [candidate for candidate in candidates
                   if positions_close(clip["launch"], candidate["launch"])
                   and positions_close(clip["impact"], candidate["impact"])]
        if matches:
            for candidate in matches:
                occurrences[id(candidate)].append(clip)
            continue
        candidates.append(clip)
        kept.append(clip)
        occurrences[id(clip)].append(clip)
    return kept, occurrences
