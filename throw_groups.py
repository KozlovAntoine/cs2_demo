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


def duplicate_links(clips):
    """Pairs of clips of the same kind whose launch and activation both fall in the group box."""
    cells = defaultdict(list)
    links = defaultdict(list)
    for index, clip in enumerate(clips):
        launch, impact = clip.get("launch"), clip.get("impact")
        if not (isinstance(launch, list) and isinstance(impact, list) and len(launch) == len(impact) == 3
                and all(isinstance(value, (int, float)) and math.isfinite(value) for value in (*launch, *impact))):
            continue
        cell = tuple(math.floor(value / THROW_GROUP_SIZE_UNITS) for value in launch)
        for offset in product((-1, 0, 1), repeat=3):
            for other in cells.get((clip["kind"], *(a + b for a, b in zip(cell, offset))), ()):
                if positions_close(launch, clips[other]["launch"]) and positions_close(impact, clips[other]["impact"]):
                    links[index].append(other)
                    links[other].append(index)
        cells[(clip["kind"], *cell)].append(index)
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
