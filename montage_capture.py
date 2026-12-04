"""The shots of a montage: library throws filmed again in CS2, without any HUD but the crosshair.

Four views per throw: "pov", through the thrower's eyes; "follow", behind the utility in flight; "place", around the
thrower, to see how they stand; and "result", where the utility lands. The last two are tried from several sides, and
the best one is picked in the page.
The "zero" of a take is the moment of the throw in it (of the landing for "result"): a shot keeps its timing when its
take is filmed again for another throw.
"""
import json
import math
import re
import shutil
import tempfile
from pathlib import Path

from callout_zones import read_zones
from clip_library import read_clip_states
from combo_cameras import (angles_from_axis, camera_is_free, candidates, foreground_clear, np, rounded, shared_view,
                           split_view, view_angles, visible_shares)
from compilation_capture import demo_sources, library_entry, match_info, same_throw, stage_demo
from job_control import job_checkpoint
from map_geometry import load_geometry
from montage_project import COLORS, project_folder, read_project, throw_source, write_project
from montage_render import add_media
from replay_library import list_replays
from utility_combos import COMBO_KIND, is_combo
from utility_video import (analyze_demo, create_video_job, radar_layout, record_video, reserve_export, sequence_videos)

VIEWS = {"pov": "Vue du joueur", "follow": "Suivi de l’utilitaire", "place": "Placement", "result": "Résultat"}
SIZE = (2560, 1440)
# Seconds kept around the throw, or around the landing for "result". "follow" lasts until after the
# landing: not long for a smoke, which hides everything.
SPANS = {"pov": (4.0, 2.0), "follow": (1.0, 1.5), "place": (4.0, 0.8), "result": (3.0, 8.0)}
SMOKE_AFTER = 0.3
PLACE_FOV, PLACE_DISTANCES, PLACE_PITCHES = 60, (230, 200, 265, 170, 310, 130), (14, 22, 8, 32, 45)
# From behind on each side, then from the front: degrees from where the thrower looks.
PLACE_SIDES = (150, -150, 40, -40, 90, -90)
PLACE_VIEWS, RESULT_VIEWS = 3, 2
TOGETHER = 8


def zone_contains(x, y, vertices):
    inside = False
    for (ax, ay), (bx, by) in zip(vertices, [*vertices[1:], vertices[0]]):
        if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
            inside = not inside
    return inside


def callout(output, map_name, clip, radar, override=None):
    """The zone where a throw lands, as the library names it."""
    if isinstance(override, str) and override.strip():
        return override.strip()
    x, y, z = clip["impact"]
    level = "lower" if radar.get("lower") and z < radar["thresholdZ"] else "upper"
    try:
        zones = [zone for zone in read_zones(output, map_name) if zone["level"] == level and zone_contains(x, y, zone["points"])]
    except (OSError, ValueError):
        return ""
    return max(zones, key=lambda zone: (zone.get("priority") or 0, -zone["area"]))["name"] if zones else ""


def throw_entry(output, installation, project_id, export_id, filename):
    """What a montage keeps of a library throw, with the radar of its map."""
    _, match, clip = library_entry(output, export_id, filename)
    if is_combo(clip):
        raise ValueError("Ajoute les lancers d’un combo un par un.")
    folder = project_folder(output, project_id) / "media"
    folder.mkdir(parents=True, exist_ok=True)
    radar = match.get("radar") or radar_layout(match["map"], installation)
    if not radar:
        raise ValueError("Le radar de cette carte est introuvable.")
    level = "lower" if radar.get("lower") and clip["impact"][2] < radar["thresholdZ"] else "upper"
    image = f"radar-{match['map']}{'-lower' if level == 'lower' else ''}.png"
    # Published radars are relative to their export.
    shutil.copyfile(output / export_id / radar[level], folder / image)
    lineup = clip.get("lineup") or {}
    override = read_clip_states(output / export_id).get(filename, {}).get("calloutOverride")
    return {"export": export_id, "file": filename, "map": match["map"], "demo": match["demo"], "kind": clip["kind"],
            "player": clip.get("player") or "", "team": clip.get("team") or "", "round": clip.get("round"), "label": callout(output, match["map"], clip, radar, override),
            "position": lineup.get("position") or clip["launch"], "angles": lineup.get("angles"), "impact": clip["impact"],
            "controls": lineup.get("controls") or {},
            "radar": {"originX": radar["originX"], "originY": radar["originY"], "units": radar["units"], "image": image}}


def key_names(controls):
    """The keys of a throw, as the chips of a montage."""
    names = ["Crouch"] if controls.get("crouch") else []
    names += ["Walk"] if controls.get("walk") else []
    names += controls.get("directions") or []
    mouse = {"left": "Left click", "right": "Right click"}.get(controls.get("mouse"), "Left + right click")
    return names + (["Jump throw"] if controls.get("jump") else [mouse])


def set_throw(project, index, entry):
    """Adds a throw, or puts it in the place of another one: its name and zone replace the former ones in the texts."""
    if index is None or index >= len(project["throws"]):
        entry["color"] = COLORS[len(project["throws"]) % len(COLORS)]
        project["throws"].append(entry)
        return
    before = project["throws"][index]
    entry["color"] = before.get("color") or COLORS[index % len(COLORS)]
    project["throws"][index] = entry
    pairs = [(before.get(field), entry.get(field)) for field in ("player", "team", "label")
             if before.get(field) and entry.get(field) and before[field] != entry[field]]
    old_keys, new_keys = key_names(before["controls"]), key_names(entry["controls"])

    def change(text):
        for old, new in pairs:
            text = re.sub(rf"(?<![\w]){re.escape(old)}(?![\w])", lambda _: new, text, flags=re.IGNORECASE)
        return text
    for shot in project["shots"]:
        shot["text"] = change(shot["text"])
        for effect in shot["effects"]:
            if isinstance(effect.get("text"), str):
                effect["text"] = change(effect["text"])
            if effect.get("labels"):
                effect["labels"] = [change(label) for label in effect["labels"]]
            if effect["type"] == "keys" and effect.get("keys") == old_keys:
                effect["keys"] = new_keys


def camera(position, aim, fov):
    pitch, yaw = view_angles(position, aim)
    return {"position": rounded(position), "pitch": round(pitch, 2), "yaw": round(yaw, 2), "fov": fov}


def place_cameras(position, yaw, geometry):
    """Cameras around the thrower that see them from head to feet, from different sides."""
    center = np.array(position, np.float64) + (0, 0, 40)
    body = np.array(position, np.float64) + np.array([(0, 0, 12), (0, 0, 40), (0, 0, 66)])
    chosen = []
    for side in PLACE_SIDES:
        if len(chosen) == PLACE_VIEWS:
            break
        # Some may be against a wall: the closest free angle to this side is taken.
        ranked = sorted((step / 60 + index / 12, number, spot) for number, (step, distance, pitch, spot) in
                        enumerate(candidates(center, yaw + side, PLACE_DISTANCES, PLACE_PITCHES)) if step <= 30
                        for index in [PLACE_DISTANCES.index(distance) + PLACE_PITCHES.index(pitch)])
        for _, _, spot in ranked:
            if any(np.linalg.norm(spot - other) < 120 for other in chosen):
                continue
            if geometry is None or (camera_is_free(geometry, spot) and foreground_clear(geometry, spot, center)
                                    and visible_shares(geometry, spot, [body])[0] > 0.6):
                chosen.append(spot)
                break
    if not chosen:
        chosen = [center + np.array([-200 * math.cos(math.radians(yaw)), -200 * math.sin(math.radians(yaw)), 70])]
    return [camera(spot, center, PLACE_FOV) for spot in chosen]


def result_cameras(throw, together, geometry):
    """Cameras on the landing, with the other throws of the montage that land at the same time."""
    shared = shared_view([throw, *together], geometry) if geometry is not None else None
    views = [view for view in (shared, split_view(throw, throw["launch"], geometry)) if view]
    return [camera(view["position"], view["aim"], 90) for view in views[:RESULT_VIEWS]]


def manual_camera(throw, view, settings):
    """A camera set in the page: the side (degrees from where the thrower looks), the distance and the height."""
    place = view == "place"
    center = np.array(throw["position"] if place else throw["impact"], np.float64) + (0, 0, 40)
    values = [float(settings.get(name, default)) for name, default in (("side", 180), ("distance", 240), ("height", 60))]
    if not all(math.isfinite(value) for value in values):
        raise ValueError("Réglage de caméra invalide.")
    side, distance, height = values[0], max(60.0, min(2000.0, values[1])), max(-200.0, min(1500.0, values[2]))
    azimuth = math.radians(throw_yaw(throw) + side)
    spot = center + np.array([distance * math.cos(azimuth), distance * math.sin(azimuth), height])
    return camera(spot, center, PLACE_FOV if place else 90)


def throw_yaw(throw):
    if throw.get("angles"):
        return throw["angles"][1]
    return math.degrees(math.atan2(throw["impact"][1] - throw["position"][1], throw["impact"][0] - throw["position"][0]))


def store_take(project, index, view, number, media, replace):
    """Keeps a new take. Replacing one, its shots follow the moment of the throw in the new one."""
    same = [name for name, take in project["takes"].items() if take.get("throw") == index and take.get("view") == view]
    if replace and number < len(same):
        name = same[number]
    else:
        count = number + 1 if replace else 1
        while (name := f"t{index + 1}-{view}-{count}") in project["takes"]:
            count += 1
    before = project["takes"].get(name)
    project["takes"][name] = {**media, "throw": index, "view": view}
    shift = media["zero"] - before["zero"] if before and before.get("zero") is not None else 0
    length = project["takes"][name]["duration"]
    for shot in project["shots"] if shift else ():
        for clip in shot["clips"]:
            if clip.get("take") == name:
                for key in ("in", "out", "at"):
                    if clip.get(key) is not None:
                        clip[key] = round(max(0.0, min(length, clip[key] + shift)), 3)
                clip["keys"] = [[key[0] + shift, *key[1:]] if key[0] else key for key in clip.get("keys") or []]
    return name


def film(output, installation, project_id, requests, report, on_take=lambda project: None):
    """Films the requested views: [{throw, views, camera?, replace?}]. One CS2 session per demo."""
    project = read_project(output, project_id)
    folder = project_folder(output, project_id)
    groups = {}
    for request in requests:
        index, views = request.get("throw"), request.get("views")
        if type(index) is not int or not 0 <= index < len(project["throws"]) or not views or set(views) - set(VIEWS):
            raise ValueError("Choisis au moins une vue à filmer.")
        throw = project["throws"][index]
        groups.setdefault((throw["export"], throw.get("demo") or ""), []).append((request, throw))
    replays = list_replays(output)
    filmed = []
    for number, ((export_id, _), entries) in enumerate(groups.items(), 1):
        job_checkpoint()
        catalogue, match, _ = library_entry(output, export_id, entries[0][1]["file"])
        sources = demo_sources(output, catalogue, match, replays)
        if not sources:
            raise ValueError(f"Démo introuvable pour {match_info(output, export_id, catalogue, match, replays)['label']}. "
                             "Réimporte ce match, puis filme de nouveau.")
        report("Tournage", f"Démo {number}/{len(groups)} · Analyse de {match['demo']}…")
        with tempfile.TemporaryDirectory(prefix=".montage-capture-", dir=output) as directory, reserve_export(output):
            work = Path(directory)
            demo = stage_demo(sources[0], work)
            _, rate, throws, _ = analyze_demo(installation, demo, "all", work, enemy_pov=True)
            geometry = load_geometry(match["map"], output)
            kept = [library_entry(output, export_id, item["file"])[2] for item in project["throws"] if item["export"] == export_id]
            landings = [item for item in throws if any(same_throw(clip, item) for clip in kept)]
            shots, takes, warnings = [], [], []
            for request, saved in entries:
                clip = library_entry(output, export_id, saved["file"])[2]
                throw = next((item for item in throws if same_throw(clip, item)), None)
                if throw is None:
                    warnings.append(saved["label"] or saved["file"])
                    continue
                cameras, parts = [], []
                name = " · ".join(filter(None, (saved["label"], saved["player"]))) or f"Lancer {request['throw'] + 1}"
                for view in request["views"]:
                    zero = throw["activationTick" if view == "result" else "launchTick"]
                    before, after = SPANS[view]
                    if view == "follow" and throw["kind"] == "smoke":
                        after = SMOKE_AFTER
                    last = throw["activationTick"] if view == "follow" else zero
                    span = {"startTick": int(zero - before * rate), "endTick": int(last + after * rate)}
                    if view in ("pov", "follow"):
                        found = [None]
                    elif request.get("camera"):
                        found = [manual_camera(saved, view, request["camera"])]
                    elif view == "place":
                        found = place_cameras(saved["position"], throw_yaw(saved), geometry)
                    else:
                        together = [item for item in landings if item is not throw
                                    and abs(item["activationTick"] - throw["activationTick"]) < TOGETHER * rate]
                        found = result_cameras(throw, together, geometry)
                    for order, chosen in enumerate(found):
                        part = {"name": view, **span}
                        if chosen:
                            part = {"name": "view", "camera": len(cameras), **span}
                            cameras.append(chosen)
                        parts.append(part)
                        title = VIEWS[view] + (f" {order + 1}" if len(found) > 1 else "")
                        takes.append((request, view, order, {"label": f"{title} · {name}", "zero": before, "source": throw_source(saved),
                                                             **({"camera": request["camera"]} if request.get("camera") else {})}))
                shots.append({**throw, "kind": COMBO_KIND, "povs": [], "startTick": min(part["startTick"] for part in parts),
                              "endTick": max(part["endTick"] for part in parts),
                              "combo": {"mode": "split", "cameras": cameras, "parts": parts}})
            if not shots:
                raise ValueError(f"Lancer introuvable dans la démo · {', '.join(warnings)}")
            config, render = create_video_job(demo, shots, rate, work / "capture", 1080)
            data = json.loads(config.read_text(encoding="utf-8"))
            data["width"], data["height"] = SIZE
            data["ffmpegSettings"]["constantRateFactor"] = 14
            for sequence in data["sequences"]:
                sequence["showOnlyDeathNotices"] = True
            config.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            options = next(({"source": throw["analysisSource"]} for throw in throws if "analysisSource" in throw), {})
            report("Tournage", f"Démo {number}/{len(groups)} · CS2 filme {len(takes)} {'plan' if len(takes) == 1 else 'plans'}…")
            record_video(installation, demo, config, lambda: None, **options)
            videos = {int(re.match(r"sequence-(\d+)", name)[1]): file for name, file in sequence_videos(render).items()}
            report("Tournage", "Préparation des plans pour la page…")
            ready = [(request, view, rank, {**details, **add_media(folder, f"t{request['throw'] + 1}-{view}", videos[order], move=True)})
                     for order, (request, view, rank, details) in enumerate(takes, 1) if order in videos]
            # The page may have changed the project meanwhile.
            project = read_project(output, project_id)
            filmed += [store_take(project, request["throw"], view, rank, media, request.get("replace") is True)
                       for request, view, rank, media in ready]
            write_project(output, project)
            on_take(project)
    if not filmed:
        raise ValueError("CS2 n’a enregistré aucun plan. Réessaie, et ferme FACEIT s’il est ouvert.")
    return filmed
