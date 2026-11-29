"""The pieces a compilation is made of, in the order chosen in its list.

An entry of the list is a library clip and one of its parts:
- "clip": a throw's whole clip;
- "pov": the thrower's view only: a throw's clip up to just after the release, or a combo's view while throwing;
- "view": a combo's landing camera (the shared angle, or its 3/4 views one after the other);
- "throws": a combo's utilities, each as the clip of a normal throw; "skip" lists the ones switched off. For a
  team setup, its throwers' parts: each one's view, the last grenade followed in flight;
- "victim": a team setup's victim view;
- "enemy": a throw's enemy POV, the end of its 1080p capture. With it in the list, the throw's whole clip stops
  before it, so that it is not shown twice.
Every entry becomes one or more segments, each rendered with its own titles. A segment's video is its 1080p
capture when it exists (compilation_capture.py), or the library video, cut to the part.
"""

from clip_library import find_library_clip, published_catalogues, published_clips
from compilation_capture import read_hq, same_throw
from enemy_pov import clip_povs
from throw_inputs import HELD_TAIL_SECONDS
from utility_combos import is_combo, is_team_setup, part_offsets, team_part_index


PARTS = ("clip", "pov", "view", "throws", "victim", "enemy")
TICK_RATE = 64
TITLE_LENGTH = 40
# The band of every part of a team setup: "DUST2 · GRENADES".
SETUP_BAND = "GRENADES"


def read_entries(raw):
    """The entries of a request or a compilation's history, checked. Older entries without a part are whole clips."""
    if not isinstance(raw, list):
        raise ValueError("Liste de clips invalide.")
    entries = []
    for entry in raw:
        if not isinstance(entry, dict):
            raise ValueError("Clip invalide.")
        part = entry.get("part") or "clip"
        if part not in PARTS and part != "throw":
            raise ValueError("Partie de clip invalide.")
        title = entry.get("title")
        title = title.strip()[:TITLE_LENGTH] if isinstance(title, str) and title.strip() else "Lineup"
        skip = entry.get("skip") or []
        if not isinstance(skip, list) or not all(type(index) is int for index in skip):
            raise ValueError("Utilitaires du combo invalides.")
        throw = entry.get("throw")
        if part == "throw" and type(throw) is not int:
            raise ValueError("Utilitaire du combo invalide.")
        entries.append({"exportId": entry.get("exportId"), "file": entry.get("file"), "part": part, "title": title,
                        "skip": skip, **({"throw": throw} if part == "throw" else {})})
    return entries


def expand(output, entries):
    """One segment per piece of video: {exportId, file, part, throw?, title, clip, map}, part being "clip", "pov",
    "view" or "throw"."""
    segments = []
    # The clips whose enemy POV has its own place in the list.
    apart = {(entry["exportId"], entry["file"]) for entry in entries if entry["part"] == "enemy"}
    for entry in entries:
        clip_file, map_name, clip = find_library_clip(output, entry["exportId"], entry["file"])
        base = {"exportId": entry["exportId"], "file": entry["file"], "title": entry["title"], "clip": clip,
                "map": map_name, "libraryFile": clip_file}
        combo = is_combo(clip)
        if is_team_setup(clip):
            segments += setup_segments(base, clip, entry)
            continue
        if entry["part"] == "victim":
            raise ValueError("La POV victime ne concerne que les setups de grenades.")
        if entry["part"] == "enemy" and combo:
            raise ValueError("La POV ennemie ne concerne que les lancers.")
        if entry["part"] == "clip" and not combo and (entry["exportId"], entry["file"]) in apart:
            segments.append({**base, "part": "clip", "withoutEnemy": True})
            continue
        if entry["part"] == "throws":
            if not combo:
                raise ValueError("Les utilitaires ne concernent que les combos.")
            segments += [{**base, "part": "throw", "throw": index} for index in range(len(clip["throws"]))
                         if index not in entry["skip"]]
        elif entry["part"] == "throw":
            if not combo or not 0 <= entry["throw"] < len(clip["throws"]):
                raise ValueError("Utilitaire du combo introuvable.")
            segments.append({**base, "part": "throw", "throw": entry["throw"]})
        elif entry["part"] == "view" and not combo:
            raise ValueError("La caméra angle ne concerne que les combos.")
        elif entry["part"] == "clip" and combo:
            # A combo as a whole: its thrower's view, then its landings.
            segments += [{**base, "part": "pov"}, {**base, "part": "view"}]
        else:
            segments.append({**base, "part": entry["part"]})
    return segments


def setup_segments(base, setup, entry):
    """The segments of an entry of a team setup: its throwers' parts, its victim's view, or both for the whole clip."""
    part, count = entry["part"], len(setup["throws"])
    if part in ("pov", "view"):
        raise ValueError("Un setup de grenades n’a ni POV combo ni caméra angle.")
    if part == "throw":
        if not 0 <= entry["throw"] < count:
            raise ValueError("Grenade du setup introuvable.")
        return [{**base, "part": "throw", "throw": entry["throw"]}]
    segments = []
    if part in ("clip", "throws"):
        skip = entry["skip"] if part == "throws" else []
        segments += [{**base, "part": "throw", "throw": index} for index in range(count) if index not in skip]
    if part in ("clip", "victim"):
        segments.append({**base, "part": "victim"})
    return segments


def capture_key(segment):
    """What has to be captured in 1080p for a segment: a throw's clip serves both its whole clip and its POV, a team
    setup's capture all of its parts."""
    if not is_combo(segment["clip"]) or is_team_setup(segment["clip"]):
        return "clip"
    return f"throw-{segment['throw']}" if segment["part"] == "throw" else segment["part"]


def hq_references(segments):
    """The 1080p captures the segments need, once each: [{exportId, file, part}]."""
    seen = {}
    for segment in segments:
        key = (segment["exportId"], segment["file"], capture_key(segment))
        seen.setdefault(key, {"exportId": key[0], "file": key[1], "part": key[2]})
    return list(seen.values())


def throw_clip(combo, index):
    """A combo's utility as the clip of a normal throw, for its titles."""
    throw = combo["throws"][index]
    return {key: combo.get(key) for key in ("player", "team", "side", "round")} | {
        key: throw[key] for key in ("kind", "launch", "impact", "launchTick", "activationTick", "startTick", "endTick",
                                    "estimated", "lineup") if key in throw}


def view_clip(combo):
    """The titles' clip of a combo's landing camera: its video starts with the first camera."""
    cameras = combo["combo"]["cameras"]
    first = min(cameras, key=lambda camera: camera["startTick"])
    activation = min(throw["activationTick"] for throw in combo["throws"])
    return {key: combo.get(key) for key in ("kind", "player", "team", "side", "round", "throws", "combo")} | {
        "startTick": first["startTick"], "activationTick": activation, "lineup": {"controls": {}},
        # A fixed camera far from the thrower: no freeze, even when a later throw leaves while it films.
        "freeze": False}


def setup_throw_clip(setup, index):
    """The titles' clip of a thrower's part of a team setup: their name, team and keys, the band of the setup."""
    throw = setup["throws"][index]
    part = setup["combo"]["parts"][team_part_index(setup, index)]
    return {"round": setup.get("round"), "side": setup.get("side"), "band": SETUP_BAND} | {
        key: throw[key] for key in ("kind", "player", "team", "launch", "impact", "launchTick", "activationTick",
                                    "estimated", "lineup") if key in throw} | {
        "startTick": part["startTick"], "endTick": part["endTick"]}


def victim_clip(setup):
    """The titles' clip of a team setup's victim view: no thrower, the enemy badge from the first frame."""
    part = setup["combo"]["parts"][team_part_index(setup)]
    victim = setup["combo"]["victim"]
    return {"kind": setup["throws"][0]["kind"], "band": SETUP_BAND, "round": setup.get("round"),
            "side": setup.get("side"), "startTick": part["startTick"], "endTick": part["endTick"],
            "activationTick": min(throw["activationTick"] for throw in setup["throws"]), "lineup": {"controls": {}},
            "povs": [{"player": victim["player"], "offset": 0.0, "effect": "damage", "value": victim["damage"],
                      "killed": victim["killed"]}]}


def library_throw(output, map_name, demo, combo, index):
    """The library clip of one of a combo's utilities, when the throw was captured on its own."""
    reference = {**combo["throws"][index], "round": combo.get("round"), "player": combo.get("player")}
    for folder, _, data in published_catalogues(output):
        for match in data["matches"]:
            if match["map"] != map_name or match.get("demo") != demo:
                continue
            for clip in published_clips(match, combos=False):
                if same_throw(reference, clip) and (folder / clip["video"]).is_file():
                    return folder / clip["video"], clip
    return None


def render_items(output, segments, report=None):
    """The items compilation_video renders, one per segment: its video, the clip for its titles, the part of the
    video to keep (trim: [start, length] in seconds) and the reference written to the history."""
    items = []
    for segment in segments:
        clip, part, combo = segment["clip"], segment["part"], is_combo(segment["clip"])
        reference = {"exportId": segment["exportId"], "file": segment["file"]}
        item = {"map": segment["map"], "title": segment["title"], "reference": reference, "segment": segment}
        hq = read_hq(output, segment["exportId"], segment["file"], capture_key(segment))
        if is_team_setup(clip):
            # The setup's video, 1080p or library, holds every part: each segment keeps its own.
            item["derived"] = True
            item["file"] = hq["file"] if hq else segment["libraryFile"]
            item["trim"] = list(part_offsets(clip, TICK_RATE)[team_part_index(clip, segment.get("throw"))])
            item["clip"] = setup_throw_clip(clip, segment["throw"]) if part == "throw" else victim_clip(clip)
            items.append(item)
            continue
        if not combo:
            item["file"] = hq["file"] if hq else segment["libraryFile"]
            item["clip"] = {key: value for key, value in clip.items() if key not in ("pov", "povs")} if hq else clip
            if hq:
                item["clip"]["povs"] = hq["povs"]
            povs = clip_povs(item["clip"])
            first = min((pov["offset"] for pov in povs if isinstance(pov.get("offset"), (int, float))), default=None)
            if part == "pov":
                # The thrower's view until just after the release; the enemy views come later in the clip.
                item["trim"] = [0.0, (clip["launchTick"] - clip["startTick"]) / TICK_RATE + HELD_TAIL_SECONDS]
                item["clip"] = {key: value for key, value in item["clip"].items() if key not in ("pov", "povs")}
            elif part == "enemy":
                if first is None:
                    if report:
                        report("Compilation", f"POV ennemie de {clip.get('player')} absente"
                               + ("" if hq else " · coche le réenregistrement 1080p pour la capturer") + ".")
                    continue
                # From the first enemy view to the end, its badges from the first frame.
                item["derived"] = True
                item["trim"] = [first, 3600.0]
                item["clip"] = {key: clip[key] for key in ("kind", "round", "side") if clip.get(key) is not None} | {
                    "lineup": {"controls": {}},
                    "povs": [{**pov, "offset": round(pov["offset"] - first, 3)} for pov in povs]}
            elif segment.get("withoutEnemy") and first is not None:
                # The enemy POV comes elsewhere in the list.
                item["trim"] = [0.0, first]
                item["clip"] = {key: value for key, value in item["clip"].items() if key not in ("pov", "povs")}
            items.append(item)
            continue
        # The titles of a piece of a combo do not come from the combo's own details.
        item["derived"] = True
        if part == "throw":
            index = segment["throw"]
            item["clip"] = throw_clip(clip, index)
            if hq:
                item["file"], item["clip"]["povs"] = hq["file"], hq["povs"]
            else:
                found = library_throw(output, segment["map"], clip_demo(output, segment), clip, index)
                if not found:
                    if report:
                        report("Compilation", f"Utilitaire {index + 1} du combo de {clip.get('player')} sans vidéo · "
                               "coche le réenregistrement 1080p pour l’ajouter.")
                    continue
                item["file"], library = found
                item["clip"] = {**item["clip"], "startTick": library["startTick"], "povs": library.get("povs") or []}
            items.append(item)
            continue
        offsets = part_offsets(clip, TICK_RATE)
        item["clip"] = clip if part == "pov" else view_clip(clip)
        if hq:
            item["file"] = hq["file"]
        else:
            item["file"] = segment["libraryFile"]
            # The library video holds the thrower's view, then every landing camera.
            item["trim"] = [0.0, offsets[0][1]] if part == "pov" else [offsets[1][0], sum(length for _, length in offsets[1:])]
        items.append(item)
    return items


def clip_demo(output, segment):
    """The demo name of a segment's clip, from its export's catalogue."""
    from compilation_capture import library_entry

    _, match, _ = library_entry(output, segment["exportId"], segment["file"])
    return match.get("demo")


def history_segments(output, meta):
    """The segments of an existing compilation, from its history."""
    entries = read_entries(meta.get("clips") or [])
    return expand(output, entries)

