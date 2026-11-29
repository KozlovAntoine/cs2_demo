"""The "Analyser" button of a compilation: which combos the clips of its list belong to, and their enemy POV.

Clips imported before combos existed come from demos whose combos were never looked for. Each such demo is found
again (stored copy, archive or .dem) and imported once more for its combos only: CS2 captures every combo found,
like an import does, and the demo is marked as searched. Then every clip is linked to the library combos that
contain its throw.

The enemy POV of a clip is the one its 1080p capture shows (compilation_capture.py): read from that capture when
it exists, otherwise found by analysing the demo again, without CS2, and kept in exports/.enemy-povs.json.
"""

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from clip_library import published_catalogues
from compilation_capture import MissingDemos, demo_sources, library_entry, match_info, read_hq, same_throw, stage_demo
from enemy_pov import clip_povs
from replay_library import list_replays
from utility_combos import COMBO_KIND, LAUNCH_TOLERANCE, is_combo


SEARCHED_FILE = ".combos-searched.json"
ENEMY_FILE = ".enemy-povs.json"
# 1: the enemy POV rules of enemy_pov.py with the 1080p captures' HQ_VERSION 5.
ENEMY_VERSION = 1
# 2: the team grenade setups are looked for with the combos. A demo searched with older rules is searched again.
SEARCH_VERSION = 2


def searched_key(map_name, demo):
    return f"{map_name}/{demo}"


def read_marks(output):
    try:
        data = json.loads((Path(output) / SEARCHED_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def read_searched(output):
    """The demos searched with the current rules. Older marks are dates only."""
    return {key: value for key, value in read_marks(output).items()
            if isinstance(value, dict) and value.get("version", 0) >= SEARCH_VERSION}


def mark_searched(output, map_name, demo):
    """Remembers that a demo's combos were looked for, so that the button does not import it again."""
    path = Path(output) / SEARCHED_FILE
    data = read_marks(output)
    data[searched_key(map_name, demo)] = {"version": SEARCH_VERSION,
                                          "at": datetime.now().astimezone().isoformat(timespec="seconds")}
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def library_combos(output):
    """Every combo of the library: (map, demo, reference id, clip)."""
    for folder, _, data in published_catalogues(output):
        for match in data["matches"]:
            for clip in match["clips"]:
                if is_combo(clip) and (folder / clip.get("video", "")).is_file():
                    yield match["map"], match.get("demo"), f"{folder.name}/{Path(clip['video']).name}", clip


def contains(combo, clip):
    """True when the clip's throw is one of the combo's. A team setup's throws each name their thrower."""
    return combo.get("round") == clip.get("round") and any(
        throw.get("kind") == clip.get("kind") and throw.get("player", combo.get("player")) == clip.get("player")
        and abs(throw.get("launchTick", -10_000) - clip.get("launchTick", 10_000)) <= LAUNCH_TOLERANCE
        for throw in combo.get("throws") or [])


def stage_named(source, match, work):
    """The demo under its own name, as the library knows it, ready for an import."""
    kind, path, member = source
    if kind == "archive":
        return path, member
    folder = work / "source"
    folder.mkdir(exist_ok=True)
    target = folder / match["demo"]
    try:
        target.hardlink_to(path)
    except OSError:
        shutil.copyfile(path, target)
    return target, None


def import_combos(output, installation, match, source, report):
    """Imports one demo again for its combos only. Combos already in the library are not captured twice."""
    from utility_video import generate

    with tempfile.TemporaryDirectory(prefix=".combo-search-", dir=output) as directory:
        demo, member = stage_named(source, match, Path(directory))
        options = argparse.Namespace(
            demo=demo, output=output, csdm=installation, type=COMBO_KIND, map=None, demo_member=member, limit=None,
            prepare=False, no_open=True, all_clips=True, score_threshold=None, keep_demo=False, top_count=None,
            top_mixed=False, enemy_pov=False, capture_height=1080)
        try:
            generate(options, report)
        except ValueError as error:
            # A demo without any combo has nothing to capture.
            report("Analyse", f"{match['demo']} · {error}")
    # The import marks the demo as searched once its combos are saved: a failed capture is tried again later.


def enemy_summary(povs):
    """What a list shows of a clip's enemy POV: each enemy's name, effect and kill."""
    return [{key: pov.get(key) for key in ("player", "effect", "value", "killed")} for pov in povs]


def enemy_povs(output, installation, groups, report):
    """{clip id: enemy POV summaries} for the clips of groups (analyze_combos), [] for a clip without one."""
    path = output / ENEMY_FILE
    try:
        cache = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    if not isinstance(cache, dict) or cache.get("version") != ENEMY_VERSION:
        cache = {"version": ENEMY_VERSION, "clips": {}}
    known, found = cache["clips"], {}
    replays = list_replays(output)
    todo = []
    for group in groups.values():
        pending = []
        for clip_id, clip in group["clips"]:
            export_id, filename = clip_id.split("/", 1)
            if hq := read_hq(output, export_id, filename):
                found[clip_id] = enemy_summary(hq["povs"])
            elif clip_id in known:
                found[clip_id] = known[clip_id]
            else:
                pending.append((clip_id, clip))
        if pending:
            todo.append((group, pending))
    for number, (group, pending) in enumerate(todo, 1):
        demo_name = group["match"].get("demo")
        sources = demo_sources(output, group["catalogue"], group["match"], replays)
        if not sources:
            report("Analyse", f"{demo_name} · démo introuvable, POV ennemie inconnue.")
            continue
        report("Analyse", f"Démo {number}/{len(todo)} · {demo_name} · recherche des POV ennemies")
        with tempfile.TemporaryDirectory(prefix=".enemy-search-", dir=output) as directory:
            work = Path(directory)
            demo = stage_demo(sources[0], work)
            from utility_video import analyze_demo
            _, _, throws, _ = analyze_demo(installation, demo, "all", work, enemy_pov=True)
        for clip_id, clip in pending:
            throw = next((item for item in throws if same_throw(clip, item)), None)
            found[clip_id] = known[clip_id] = enemy_summary(clip_povs(throw)) if throw else []
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    temporary.replace(path)
    return found


def analyze_combos(output, installation, references, report):
    """{"combos": {clip id: [combo ids]}, "enemy": {clip id: enemy POV summaries}} for the referenced library
    clips, after looking for the combos of their demos."""
    output = Path(output).resolve()
    groups = {}
    for reference in references:
        catalogue, match, clip = library_entry(output, reference["exportId"], reference["file"])
        if is_combo(clip):
            continue
        group = groups.setdefault((match["map"], match.get("demo")), {"catalogue": catalogue, "match": match,
                                                                       "exportId": reference["exportId"], "clips": []})
        group["clips"].append((f"{reference['exportId']}/{reference['file']}", clip))
    searched = read_searched(output)
    replays = list_replays(output)
    todo, missing = [], []
    for key, group in groups.items():
        if searched_key(*key) in searched:
            continue
        sources = demo_sources(output, group["catalogue"], group["match"], replays)
        if sources:
            todo.append((group, sources[0]))
        else:
            info = match_info(output, group["exportId"], group["catalogue"], group["match"], replays)
            missing.append({**info, "clips": len(group["clips"])})
    if missing:
        raise MissingDemos(missing)
    for number, (group, source) in enumerate(todo, 1):
        report("Analyse", f"Démo {number}/{len(todo)} · {group['match']['demo']} · recherche des combos")
        import_combos(output, installation, group["match"], source, report)
    combos = list(library_combos(output))
    links = {}
    for (map_name, demo), group in groups.items():
        for clip_id, clip in group["clips"]:
            links[clip_id] = [combo_id for combo_map, combo_demo, combo_id, combo in combos
                              if combo_map == map_name and combo_demo == demo and contains(combo, clip)]
    enemies = enemy_povs(output, installation, groups, report)
    found = sum(bool(value) for value in links.values())
    seen = sum(bool(value) for value in enemies.values())
    report("Analyse terminée", f"{found}/{len(links)} {'clip fait' if len(links) == 1 else 'clips font'} partie d’un combo"
           f" · POV ennemie pour {seen}/{len(links)}.")
    return {"combos": links, "enemy": enemies}


def library_demos(output):
    """Every demo the library knows, once: [(match, catalogue, export id)], from the clips' exports, then the
    stored demos of the replays that have no clip."""
    demos = {}
    for folder, _, data in published_catalogues(output):
        for match in data["matches"]:
            demos.setdefault((match["map"], match.get("demo")), (match, data, folder.name))
    for replay in list_replays(output):
        if replay.get("demoSaved") and replay.get("demo"):
            demos.setdefault((replay["map"], replay["demo"]), ({"map": replay["map"], "demo": replay["demo"]}, {}, None))
    return list(demos.values())


def search_all(output, installation, report, again=False):
    """Looks for the combos of every demo of the library, even the ones searched before when again is True.
    Returns (demos searched, demos whose file is gone)."""
    output = Path(output).resolve()
    searched = {} if again else read_searched(output)
    replays = list_replays(output)
    todo, missing = [], []
    for match, catalogue, _ in library_demos(output):
        if searched_key(match["map"], match["demo"]) in searched:
            continue
        sources = demo_sources(output, catalogue, match, replays)
        if sources:
            todo.append((match, sources[0]))
        else:
            missing.append(match)
    for match in missing:
        report("Analyse", f"{match['demo']} · démo introuvable (ni copie conservée, ni .rar ou .dem d’origine).")
    for number, (match, source) in enumerate(todo, 1):
        report("Analyse", f"Démo {number}/{len(todo)} · {match['demo']} · recherche des combos")
        try:
            import_combos(output, installation, match, source, report)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            report("Analyse", f"{match['demo']} · échec · {error}")
    return len(todo), len(missing)


def main():
    from utility_video import find_csdm

    parser = argparse.ArgumentParser(description="Cherche et enregistre les combos des démos de la vidéothèque.")
    parser.add_argument("--all", action="store_true", required=True, help="Toutes les démos de la vidéothèque")
    parser.add_argument("--again", action="store_true", help="Y compris les démos déjà fouillées")
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parent / "exports")
    parser.add_argument("--csdm", type=Path, help="Dossier d’installation de CS Demo Manager")
    args = parser.parse_args()
    done, missing = search_all(args.output, find_csdm(args.csdm), lambda phase, message: print(message, flush=True),
                               args.again)
    print(f"Terminé · {done} démos fouillées · {missing} introuvables.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
