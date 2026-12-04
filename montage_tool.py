"""The montages of the Montage page from the command line, for Claude: what it changes shows in the page at once.

python montage_tool.py list | show ID | search TEXT [--map de_mirage] | new NAME [--source ID] [--template]
python montage_tool.py throw ID EXPORT FILE [--index N] | film ID THROW VIEW… [--replace] [--side --distance --height]
python montage_tool.py take ID NAME VIDEO [--label --throw --view --zero] | frame ID SECONDS PICTURE
python montage_tool.py voice ID [FILE] [--shots plan-1,plan-2] | fixed ID COMMENT… | export ID

To change the shots, the texts or the effects, use edit() in a Python script:

    from montage_tool import edit
    with edit("fallen-mirage") as project:
        project["shots"][3]["effects"][0]["size"] = 560
"""
import argparse
import sys
from contextlib import contextmanager
from pathlib import Path

from clip_library import library_catalogue
from montage_capture import VIEWS, film, set_throw, throw_entry
from montage_project import (create_project, feedback_text, list_projects, plan, project_folder, read_project, throw_source,
                             write_project)
from montage_render import add_take, export_montage, frame_at
from montage_voice import guide_voice, import_voice
from utility_video import find_csdm

OUTPUT = Path(__file__).resolve().parent / "exports"


def report(phase, message):
    print(f"{phase} · {message}", flush=True)


@contextmanager
def edit(project_id):
    """The project, saved at the end unless the page changed it meanwhile."""
    project = read_project(OUTPUT, project_id)
    yield project
    plan(project)
    write_project(OUTPUT, project, expected=project["rev"])


def show(project_id):
    project = read_project(OUTPUT, project_id)
    timeline = plan(project)
    print(f"{project['name']} · version {project['version']} · {timeline['total']:.1f} s · modèle : {project.get('model') or 'aucun'}")
    for index, throw in enumerate(project["throws"]):
        print(f"  lancer {index} : {throw['label']} · {throw['player']} · {throw['map']} · {throw_source(throw)}")
    for name, take in project["takes"].items():
        print(f"  prise {name} : {take.get('label')} · {take['duration']} s · lancer à {take.get('zero')} s")
    effects = {effect["id"]: effect for effect in timeline["effects"]}
    for shot, source in zip(timeline["shots"], project["shots"]):
        clips = ", ".join(f"{clip['take']} {clip['in']:.2f}→{clip['out']:.2f}" for clip in shot["clips"])
        print(f"{shot['start']:6.2f} s  {shot['id']} ({shot['duration']:.2f} s) « {source['text']} » [{clips}]")
        for effect in source["effects"]:
            placed = effects[effect["id"]]
            print(f"          {placed['start']:.2f}→{placed['end']:.2f}  {effect['type']} {effect['id']} « {effect['name']} »")
    for note in timeline["notes"]:
        print(f"  alerte {note['shot']} : {note['text']}")
    for note in project["feedback"]:
        print(f"  retour {note['id']} [{note['status']}] {note.get('at')} {note.get('target')} : {note['text']}")
    print(feedback_text(project))


def search(text, map_name):
    words = text.lower().split()
    for match in library_catalogue(OUTPUT)["matches"]:
        for clip in match["clips"]:
            line = f"{match['map']} {clip['kind']} {clip.get('player')} round {clip.get('round')} {clip['exportId']} {clip['file']}"
            if clip.get("lineup") and (not map_name or match["map"] == map_name) and all(word in line.lower() for word in words):
                print(("★ " if clip.get("favorite") else "  ") + line)


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Les montages de la page Montage.")
    commands = parser.add_subparsers(dest="command", required=True)

    def command(name, *arguments, **options):
        added = commands.add_parser(name)
        for argument in arguments:
            added.add_argument(argument, **({"nargs": options[argument]} if argument in options else {}))
        return added
    command("list")
    command("show", "id")
    command("search", "text").add_argument("--map")
    created = command("new", "name")
    created.add_argument("--source", help="montage ou modèle à copier")
    created.add_argument("--template", action="store_true", help="crée un modèle")
    command("throw", "id", "export", "file").add_argument("--index", type=int)
    filmed = command("film", "id", "throw", "views", views="+")
    filmed.add_argument("--replace", action="store_true", help="remplace les prises de ce lancer")
    for name in ("--side", "--distance", "--height"):
        filmed.add_argument(name, type=float)
    added = command("take", "id", "name", "video")
    added.add_argument("--label")
    added.add_argument("--throw", type=int, default=0)
    added.add_argument("--view", choices=VIEWS, default="pov")
    added.add_argument("--zero", type=float, help="moment du lancer dans la prise")
    command("frame", "id", "seconds", "picture")
    command("voice", "id", "file", file="?").add_argument("--shots")
    command("fixed", "id", "comments", comments="+")
    command("export", "id")
    options = parser.parse_args()

    if options.command == "list":
        for item in list_projects(OUTPUT):
            print(f"{item['id']} · {item['name']}{' · modèle' if item['template'] else ''} · {item['open']} retours")
    elif options.command == "show":
        show(options.id)
    elif options.command == "search":
        search(options.text, options.map)
    elif options.command == "new":
        print(create_project(OUTPUT, options.name, options.source, options.template)["id"])
    elif options.command == "throw":
        entry = throw_entry(OUTPUT, find_csdm(None), options.id, options.export, options.file)
        with edit(options.id) as project:
            set_throw(project, options.index, entry)
    elif options.command == "film":
        camera = {name: value for name in ("side", "distance", "height") if (value := getattr(options, name)) is not None}
        request = {"throw": int(options.throw), "views": options.views, "replace": options.replace, **({"camera": camera} if camera else {})}
        print(film(OUTPUT, find_csdm(None), options.id, [request], report))
    elif options.command == "take":
        with edit(options.id) as project:
            source = throw_source(project["throws"][options.throw]) if options.throw < len(project["throws"]) else None
            add_take(project_folder(OUTPUT, options.id), project, options.name, options.video, label=options.label or options.name,
                     throw=options.throw, view=options.view, zero=options.zero, source=source)
    elif options.command == "frame":
        frame_at(OUTPUT, options.id, float(options.seconds), options.picture)
    elif options.command == "voice":
        shots = options.shots.split(",") if options.shots else None
        with edit(options.id) as project:
            folder = project_folder(OUTPUT, options.id)
            _, missing = import_voice(folder, project, options.file, shots=shots, report=report) if options.file \
                else guide_voice(folder, project, shots=shots, report=report)
            print("Plans non trouvés :", missing or "aucun")
    elif options.command == "fixed":
        with edit(options.id) as project:
            for note in project["feedback"]:
                if note["id"] in options.comments:
                    note["status"] = "fixed"
    elif options.command == "export":
        print(export_montage(OUTPUT, options.id, report))


if __name__ == "__main__":
    main()
