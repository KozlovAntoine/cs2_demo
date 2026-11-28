"""What older library clips lack for the compilation titles, read again from their demo.

Clips exported before the team, the side and the held keys were recorded only know the thrower's name. For a
compilation, the demo is opened once more (from its stored copy or its archive), the thrower found at the
release, and their team, side and held buttons kept next to the clip's 1080p capture, so later renders need
no demo.
"""
import json
import tempfile
from pathlib import Path

from compilation_capture import HQ_FOLDER, demo_sources, library_entry, stage_demo
from job_control import job_checkpoint
from replay_library import list_replays
from throw_inputs import add_held_keys, open_demo_parser

DETAILS_VERSION = 1
SIDES = {2: "t", 3: "ct"}


def details_path(output, export_id, filename):
    return output / export_id / HQ_FOLDER / f"{Path(filename).stem}.details.json"


def read_details(output, export_id, filename):
    try:
        data = json.loads(details_path(output, export_id, filename).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if data.get("version") == DETAILS_VERSION else None


def apply_details(clip, details):
    """The clip with its thrower's team and side, and the keys held, when they were missing."""
    clip = dict(clip)
    clip.setdefault("team", details.get("team"))
    if not clip.get("side") and details.get("side"):
        clip["side"] = details["side"]
    lineup = dict(clip.get("lineup") or {})
    if details.get("held") is not None and not isinstance(lineup.get("held"), dict):
        lineup["held"] = details["held"]
        clip["lineup"] = lineup
    return clip


def missing(clip):
    return not clip.get("team") or not clip.get("side") or not isinstance((clip.get("lineup") or {}).get("held"), dict)


def read_from_demo(demo, clips, tick_rate=64):
    """{id(clip): details} for library clips of one demo, found by thrower name at their release tick."""
    parser = open_demo_parser(demo)
    ticks = sorted({clip["launchTick"] for clip in clips})
    frame = parser.parse_ticks(["team_num", "team_clan_name"], ticks=ticks)
    players = {}
    for row in frame.to_dict("records"):
        players[(row["tick"], str(row.get("name", "")).casefold())] = row
    found = {}
    for clip in clips:
        row = players.get((clip["launchTick"], clip.get("player", "").casefold()))
        if row is None:
            continue
        team = row.get("team_clan_name")
        found[id(clip)] = {"steamId": str(row["steamid"]), "team": team if isinstance(team, str) and team else None,
                           "side": SIDES.get(row.get("team_num"))}
    # The held keys, read like an export does, on copies that carry the thrower's id.
    copies = {key: {**clip, "steamId": found[id(clip)]["steamId"], "lineup": dict(clip.get("lineup") or {"controls": {}})}
              for clip in clips if (key := id(clip)) in found}
    if copies:
        add_held_keys(demo, list(copies.values()), tick_rate)
        for key, copy in copies.items():
            found[key]["held"] = copy["lineup"].get("held")
    return found


def fill_details(output, items, report):
    """Adds the missing team, side and held keys to the compilation items' clips, from saved details or the demo."""
    output = Path(output).resolve()
    todo = {}
    for item in items:
        reference = item.get("reference") or {}
        export_id, filename = reference.get("exportId"), reference.get("file")
        # The pieces of a combo carry the combo's details already.
        if not export_id or item.get("derived") or not missing(item["clip"]):
            continue
        if details := read_details(output, export_id, filename):
            item["clip"] = apply_details(item["clip"], details)
            continue
        catalogue, match, clip = library_entry(output, export_id, filename)
        todo.setdefault((export_id, match["demo"]), {"catalogue": catalogue, "match": match, "items": []})["items"].append(
            (item, clip, filename))
    if not todo:
        return
    replays = list_replays(output)
    for (export_id, demo_name), group in todo.items():
        job_checkpoint()
        sources = demo_sources(output, group["catalogue"], group["match"], replays)
        if not sources:
            report("Détails", f"{demo_name} introuvable : équipe, côté et touches restent inconnus.")
            continue
        report("Détails", f"Lecture de {demo_name} · équipe, côté et touches de {len(group['items'])} clips")
        with tempfile.TemporaryDirectory(prefix=".details-", dir=output) as directory:
            demo = stage_demo(sources[0], Path(directory))
            found = read_from_demo(demo, [clip for _, clip, _ in group["items"]])
        for item, clip, filename in group["items"]:
            details = found.get(id(clip))
            if not details:
                continue
            path = details_path(output, export_id, filename)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"version": DETAILS_VERSION, **details}, indent=2), encoding="utf-8")
            item["clip"] = apply_details(item["clip"], details)
