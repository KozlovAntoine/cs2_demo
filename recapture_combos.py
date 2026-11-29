"""Captures library combos again with the current camera rules, after a change of angle, ceiling or timing.

    python recapture_combos.py "spirit-vs-g2-m1-mirage-sxnta2s_/m1-0010-combo.mp4"
    python recapture_combos.py --export spirit-vs-g2-m1-mirage-sxnta2s_

Each combo's demo is found again (stored copy, archive or .dem), its throws are read once more, the cameras are
placed again and CS2 captures the combo. The new video replaces the library one under the same name, so favorites
and compilation lists keep pointing at it, and the 1080p captures of its parts are deleted to be made again.
"""

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path
from uuid import uuid4

from clip_library import CATALOGUE_PREFIX, clip_paths, read_catalogue
from clip_thumbnails import create_thumbnails, remove_thumbnail
from compilation_capture import HQ_FOLDER, demo_sources, stage_demo
from job_control import JobCancelled
from job_log import current_job_log
from replay_library import list_replays
from throw_inputs import add_held_keys, add_throw_inputs
from utility_combos import combo_clip, is_combo, is_team_setup, same_combo
from utility_video import (analyze_demo, clip_videos, create_video_job, demo_combo_groups, find_csdm, record_video,
                           reserve_export)


ROOT = Path(__file__).resolve().parent
CAPTURE_HEIGHT = 1080


def library_combos(output, references, export=None):
    """{(exportId, demo): {"catalogue", "match", "files"}} for the referenced combos, or every combo of an export."""
    groups = {}
    folders = [export] if export else sorted({reference.split("/", 1)[0] for reference in references})
    wanted = {tuple(reference.split("/", 1)) for reference in references}
    for export_id in folders:
        manifest, _ = clip_paths(output, export_id, "placeholder.mp4")
        catalogue = read_catalogue(manifest)
        for match in catalogue["matches"]:
            for clip in match["clips"]:
                filename = clip.get("video", "").removeprefix("clips/")
                # A team setup has no landing camera to place again.
                if is_combo(clip) and not is_team_setup(clip) and (export or (export_id, filename) in wanted):
                    group = groups.setdefault((export_id, match["demo"]), {"catalogue": catalogue, "match": match,
                                                                            "files": []})
                    group["files"].append(filename)
    found = {(export_id, filename) for (export_id, _), group in groups.items() for filename in group["files"]}
    missing = wanted - found
    if missing:
        raise ValueError(f"Combo introuvable dans la vidéothèque · {', '.join('/'.join(item) for item in missing)}")
    return groups


def write_catalogue(manifest, catalogue):
    temporary = manifest.with_name(f".catalogue-{uuid4().hex}.tmp")
    try:
        temporary.write_text(CATALOGUE_PREFIX + json.dumps(catalogue, ensure_ascii=True) + ";\n", encoding="utf-8")
        temporary.replace(manifest)
    finally:
        temporary.unlink(missing_ok=True)


def forget_hq(folder, filename):
    """The 1080p captures of a combo's parts no longer match its cameras."""
    for path in (folder / HQ_FOLDER).glob(f"{Path(filename).stem}-*"):
        path.unlink(missing_ok=True)


def recapture_group(output, installation, export_id, group, report):
    folder = output / export_id
    match = group["match"]
    sources = demo_sources(output, group["catalogue"], match, list_replays(output))
    if not sources:
        raise ValueError(f"Démo introuvable pour {match['demo']} : réimporte ce match.")
    with tempfile.TemporaryDirectory(prefix=".combo-recapture-", dir=output) as directory:
        work = Path(directory)
        report(f"Analyse de {match['demo']}…")
        demo = stage_demo(sources[0], work)
        map_name, tick_rate, throws, _ = analyze_demo(installation, demo, "all", work)
        from map_geometry import load_geometry
        geometry = load_geometry(map_name, output)
        groups = demo_combo_groups(demo, throws, tick_rate)
        library = {clip["video"].removeprefix("clips/"): clip for clip in match["clips"] if is_combo(clip)}
        pairs = []
        for filename in group["files"]:
            members = next((members for members in groups if same_combo(members, library[filename])), None)
            if members is None:
                report(f"{filename} · plus un combo avec les règles actuelles (déplacement de 2 m ou plus), gardé tel quel.")
                continue
            pairs.append((filename, members))
        if not pairs:
            return 0
        pending = [throw for _, members in pairs for throw in members]
        try:
            add_throw_inputs(demo, pending, tick_rate)
        except (JobCancelled, KeyboardInterrupt):
            raise
        except Exception:
            if logger := current_job_log():
                logger.warning("Commandes des combos indisponibles", exc_info=True)
        combos = [combo_clip(members, tick_rate, geometry) for _, members in pairs]
        try:
            add_held_keys(demo, combos, tick_rate)
        except (JobCancelled, KeyboardInterrupt):
            raise
        except Exception:
            pass
        for (filename, _), combo in zip(pairs, combos):
            cameras = combo["combo"]["cameras"]
            heights = ", ".join(f"{camera['height'] * 0.0254:.1f} m" for camera in cameras)
            report(f"{filename} · {'angle commun' if combo['combo']['mode'] == 'shared' else 'vues 3/4'} · {heights}")
        config, render = create_video_job(demo, combos, tick_rate, work / "capture", CAPTURE_HEIGHT)
        source = next((throw["analysisSource"] for _, members in pairs for throw in members if "analysisSource" in throw), None)
        report(f"CS2 enregistre {len(combos)} {'combo' if len(combos) == 1 else 'combos'}…")
        record_video(installation, demo, config, lambda: None, **({"source": source} if source else {}))
        videos = clip_videos(render, combos)
        replaced = {}
        for number, ((filename, _), combo) in enumerate(zip(pairs, combos), 1):
            if not (video := videos.get(number)):
                report(f"{filename} · capture incomplète, ancienne vidéo gardée.")
                continue
            target = folder / "clips" / filename
            shutil.move(video, target.with_suffix(".new.mp4"))
            target.with_suffix(".new.mp4").replace(target)
            remove_thumbnail(target)
            forget_hq(folder, filename)
            for key in ("flight", "yaw", "steamId"):
                combo.pop(key, None)
            replaced[filename] = {**combo, "video": f"clips/{filename}"}
        if replaced:
            manifest, _ = clip_paths(output, export_id, next(iter(replaced)))
            catalogue = read_catalogue(manifest)
            for library_match in catalogue["matches"]:
                library_match["clips"] = [replaced.get(clip.get("video", "").removeprefix("clips/"), clip)
                                          for clip in library_match["clips"]]
            write_catalogue(manifest, catalogue)
            create_thumbnails([folder / "clips" / filename for filename in replaced])
        return len(replaced)


def recapture_combos(output, installation, references=(), export=None, report=print):
    output = Path(output).resolve()
    done = 0
    with reserve_export(output):
        for (export_id, _), group in library_combos(output, references, export).items():
            done += recapture_group(output, installation, export_id, group, report)
    report(f"{done} {'combo réenregistré' if done == 1 else 'combos réenregistrés'}.")
    return done


def main():
    parser = argparse.ArgumentParser(description="Réenregistre des combos de la vidéothèque avec les caméras actuelles.")
    parser.add_argument("combos", nargs="*", help="Combos sous la forme export/fichier.mp4, comme dans l’adresse de la vidéothèque")
    parser.add_argument("--export", help="Réenregistre tous les combos de cet export")
    parser.add_argument("--output", type=Path, default=ROOT / "exports", help="Dossier de la vidéothèque")
    parser.add_argument("--csdm", type=Path, help="Dossier d’installation de CS Demo Manager")
    args = parser.parse_args()
    if not args.combos and not args.export:
        parser.error("Indique au moins un combo ou --export.")
    try:
        recapture_combos(args.output, find_csdm(args.csdm), args.combos, args.export,
                         report=lambda message: print(message, flush=True))
    except (OSError, ValueError) as error:
        print(f"Échec : {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
