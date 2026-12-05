"""The montages of the Montage page: their project files, and the timeline computed from them.

A montage is a folder of exports/montages/ with a project.json. Its shots follow each other, and each shot says a
part of the script: the voice sets how long it lasts. Everything on screen is placed from the words of its shot, so
a new recording moves everything with it.

A shot: {id, text, voice, seconds, after, volume, clips, effects}
- text: what is said, "*" before a coloured word, "|" between two captions;
- voice: {track, said, words}, the recording of this text and when each word starts and ends in it;
- seconds: how long a shot without text lasts; after: what is added after the voice;
- clips: one to three pictures, stacked: {take, in, out, speed, follow, word, at, zoom, keys}. With "follow", the
  video goes on from the last picture of the shot before, when it shows the same take. With a word, the video shows
  its moment "at" as that word is said. keys are the centre of the frame along the video: [time, x, y];
- effects: {id, name, type, from, to, …}, "from" and "to" being {"word": n} or {"t": seconds in the shot}.
  "to" may be in a later shot, {"shot": id, …}, and lasts until the end of that shot without a word or t.
  The follow banner ("banner") has no "to": its video plays from "from", over the next shots, at the height y. With
  "seconds", it lasts that long: it closes earlier.

The page, the export and montage_tool.py all read the same plan(), so they show the same thing.
"""
import json
import math
import re
import shutil
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path

from follow_banner import DURATION as BANNER_SECONDS, LEAVE as BANNER_LEAVE

FOLDER = "montages"
PROJECT_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,60}")
FILE_NAME = re.compile(r"[\w-][\w .@-]{0,120}\.(mp4|webm|png|jpg|wav|json|ttf)")
# The follow banner of the compilations (follow_banner.py), without its voice: its preview copy in the page.
BANNER_PREVIEW, BANNER_Y = "follow-banner.webm", 1420
# A shorter banner keeps its button clicked (follow_banner.CLICK) before it closes.
BANNER_SHORTEST = 2.6
WIDTH, HEIGHT = 1080, 1920
COLORS = ("#f29423", "#8dd3f3", "#7fe08a")
# Around the words of a shot: before the first one, after the last one, and at the end of the video.
LOUPE_COLUMNS, LOUPE_PICTURES = 8, 120
LEAD, TAIL, LAST_TAIL = 0.1, 0.25, 0.7
# Two shots that share a sentence: the voice goes on without a cut.
SAME_SENTENCE = 0.22
MAX_FROZEN = 2.5
MAX_WORDS_PER_SECOND = 6


class StaleProject(ValueError):
    """The project changed since the page read it."""


def slug(text):
    text = re.sub(r"[^a-z0-9]+", "-", text.lower().translate(str.maketrans("àâäéèêëîïôöùûüç", "aaaeeeeiioouuuc")))
    return text.strip("-")[:50].strip("-") or "montage"


def project_folder(output, project_id):
    if not isinstance(project_id, str) or not PROJECT_ID.fullmatch(project_id):
        raise ValueError("Montage introuvable.")
    return output / FOLDER / project_id


def read_project(output, project_id):
    try:
        return json.loads((project_folder(output, project_id) / "project.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ValueError("Montage introuvable.") from None


def write_project(output, project, *, expected=None):
    """Saves the project. With expected, only when its saved revision is still that one."""
    folder = project_folder(output, project.get("id"))
    file = folder / "project.json"
    if expected is not None and file.is_file() and read_project(output, project["id"])["rev"] != expected:
        raise StaleProject("Ce montage a été modifié ailleurs.")
    folder.mkdir(parents=True, exist_ok=True)
    project["rev"] = project.get("rev", 0) + 1
    project["updated"] = datetime.now().astimezone().isoformat(timespec="seconds")
    temporary = file.with_suffix(".tmp")
    temporary.write_text(json.dumps(project, ensure_ascii=False, indent=1), encoding="utf-8")
    temporary.replace(file)
    return project


def list_projects(output):
    projects = []
    for file in (output / FOLDER).glob("*/project.json"):
        try:
            project = json.loads(file.read_text(encoding="utf-8"))
            projects.append({"id": project["id"], "name": project["name"], "template": project.get("template") is True,
                             "updated": project["updated"], "version": project["version"],
                             "open": sum(note["status"] != "ok" for note in project["feedback"]),
                             "exports": project["exports"], "shots": len(project["shots"]), "model": project.get("model"),
                             "picture": next((take["file"] for take in project["takes"].values()), None)})
        except (OSError, ValueError, KeyError):
            continue
    return sorted(projects, key=lambda project: project["updated"], reverse=True)


def new_id(output, name):
    base, number = slug(name), 2
    chosen = base
    while (output / FOLDER / chosen).exists():
        chosen, number = f"{base}-{number}", number + 1
    return chosen


def empty_project(project_id, name):
    return {"id": project_id, "name": name, "version": 1, "rev": 0, "nextId": 2, "throws": [], "takes": {},
            "shots": [{"id": "plan-1", "text": "", "seconds": 2.0, "clips": [], "effects": []}],
            "feedback": [], "exports": [], "posts": {}}


def link_file(source, target):
    """The videos are never changed in place: a copy of a montage shares them."""
    try:
        Path(target).hardlink_to(source)
    except OSError:
        shutil.copyfile(source, target)


def create_project(output, name, source=None, template=False):
    """A new montage, empty or from another one. From a template, the shots, texts and effects are kept; the pictures
    stay as examples to replace."""
    name = name.strip()[:80] if isinstance(name, str) else ""
    if not name:
        raise ValueError("Donne un nom au montage.")
    project = empty_project(new_id(output, name), name)
    if source:
        original = read_project(output, source)
        project = {**json.loads(json.dumps(original)), "id": project["id"], "name": name, "version": 1, "rev": 0,
                   "feedback": [], "exports": [], "template": template}
        project["model"] = original["name"] if original.get("template") and not template else original.get("model")
        shutil.copytree(project_folder(output, source), project_folder(output, project["id"]),
                        ignore=shutil.ignore_patterns("project.json", "export", "versions", "build"), copy_function=link_file)
    return write_project(output, project)


def save_version(output, project):
    """Keeps the project as it is under its version number, then moves to the next one."""
    folder = project_folder(output, project["id"]) / "versions"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{project['version']}.json").write_text(json.dumps(project, ensure_ascii=False), encoding="utf-8")
    project["version"] += 1
    return project


def delete_project(output, project_id):
    folder = project_folder(output, project_id)
    if not (folder / "project.json").is_file():
        raise ValueError("Montage introuvable.")
    shutil.rmtree(folder)


def project_file(output, project_id, name):
    """A file of a montage served to the page: media/…, takes/…, voice/… or export/…"""
    folder, _, file = name.partition("/")
    if folder not in ("takes", "proxy", "voice", "media", "export", "stills") or not FILE_NAME.fullmatch(file):
        raise ValueError("Fichier introuvable.")
    return project_folder(output, project_id) / folder / file


def parse_text(text):
    """The script of a shot: its words, each with its colour, and the number of the caption it belongs to."""
    words = []
    for line in (text or "").splitlines():
        said, first = [], words[-1]["caption"] + 1 if words else 0
        for caption, part in enumerate(line.split("|"), first):
            for word in part.split():
                accent = word.startswith("*")
                word = word.lstrip("*")
                if word:
                    said.append({"text": word, "accent": accent, "caption": caption})
        if "|" not in line:
            auto_captions(said, first)
        words += said
    return words


def auto_captions(words, caption):
    """Captions of a few words, cut after the punctuation when the script does not say where."""
    length = count = 0
    for index, word in enumerate(words):
        if count and (length + len(word["text"]) > 17 or count == 4 or re.search(r"[,.;:!?]$", words[index - 1]["text"])):
            caption, length, count = caption + 1, 0, 0
        word["caption"] = caption
        length, count = length + len(word["text"]) + 1, count + 1


def plain(text):
    return " ".join(word["text"] for word in parse_text(text))


# A line that starts like a sentence ends the one before, even without a full stop: the voice must not run them together.
NEW_SENTENCE = re.compile(r"[A-Z][a-z]")


def script(project):
    """What the voice reads: one paragraph per sentence, even when several shots share it."""
    text = ""
    for said in filter(None, (plain(line) for shot in project["shots"] for line in shot["text"].splitlines())):
        if text and text[-1].isalnum() and NEW_SENTENCE.match(said):
            text += "."
        text += (" " if text[-1:] not in "….!?" else "\n\n") * bool(text) + said
    return text


def spoken(word):
    return re.sub(r"[^\w]", "", word.lower())


def estimated_times(words):
    """When each word would be said, without a recording."""
    times, at = [], 0.0
    for word in words:
        length = 0.13 + 0.045 * len(spoken(word["text"]))
        times.append([round(at, 3), round(at + length, 3)])
        at += length + (0.3 if re.search(r"[,.;:!?]$", word["text"]) else 0.02)
    return times


def word_times(shot, words):
    """(start and end of each word from the first one, True when the recording says this text)."""
    voice = shot.get("voice")
    if not voice or not voice["words"]:
        return estimated_times(words), False
    first = voice["words"][0][0]
    recorded = [[start - first, end - first] for start, end in voice["words"]]
    said, wanted = [spoken(word) for word in voice["said"]], [spoken(word["text"]) for word in words]
    if said == wanted:
        return recorded, True
    # The text was edited since: the words that did not change keep their moment.
    times = [None] * len(wanted)
    for block in SequenceMatcher(None, said, wanted, autojunk=False).get_matching_blocks():
        times[block.b:block.b + block.size] = recorded[block.a:block.a + block.size]
    length = recorded[-1][1]
    known = [-1] + [index for index, time in enumerate(times) if time] + [len(times)]
    for left, right in zip(known, known[1:]):
        start = times[left][1] if left >= 0 else 0.0
        end = times[right][0] if right < len(times) else max(length, start + 0.25 * (right - left - 1))
        step = (end - start) / max(1, right - left - 1)
        for offset in range(right - left - 1):
            times[left + 1 + offset] = [start + offset * step, start + (offset + 1) * step]
    return times, False


def throw_source(throw):
    return f"{throw['export']}/{throw['file']}"


def is_outdated(project, take):
    """A take filmed for a throw that another one replaced since."""
    index = take.get("throw")
    return bool(take.get("source") and type(index) is int and index < len(project["throws"])
                and take["source"] != throw_source(project["throws"][index]))


def moment(anchor, times, lead, duration, default):
    """A moment of an effect, in seconds from the start of its shot."""
    if not anchor:
        return default
    if anchor.get("word") is not None and times:
        return lead + times[max(0, min(len(times) - 1, int(anchor["word"])))][0] + float(anchor.get("offset") or 0)
    return float(anchor.get("t") or 0)


def extend_effects(effects, shots, places):
    """Moves the end of the effects that last until a later shot."""
    order = [shot["id"] for shot in shots]
    for effect in effects:
        until = effect.get("to") or {}
        # The magnifier of an aim effect shows the picture of its own shot; the banner lasts as long as its video.
        if effect["type"] in ("aim", "banner") or until.get("shot") not in places or order.index(until["shot"]) <= order.index(effect["shot"]):
            continue
        at, times, lead, duration = places[until["shot"]]
        end = min(duration, moment({**until, "t": until.get("t", duration)}, times, lead, duration, duration))
        effect["end"] = round(at + max(0, end), 3)


def panel_size(count):
    return WIDTH, HEIGHT // count


def clip_plan(project, clip, count, times, lead, duration):
    """How a picture of a shot plays: its video moves from "in" once "wait" is over, then stays on "out"."""
    take = project["takes"].get(clip.get("take"))
    if not take:
        return None
    start = float(clip.get("in") or 0)
    end = min(float(clip.get("out") or take["duration"]), take["duration"])
    end = max(end, start + 0.02)
    speed = clip.get("speed")
    speed = max(0.2, min(1.0, (end - start) / duration)) if speed == "fit" else float(speed or 1)
    wait = 0.0
    if clip.get("word") is not None and times:
        said = lead + times[max(0, min(len(times) - 1, int(clip["word"])))][0]
        wait = said - (float(clip.get("at") or start) - start) / speed
        if wait < 0:
            start, wait = min(start - wait * speed, end - 0.02), 0.0
    panel_width, panel_height = panel_size(count)
    zoom = max(1.0, float(clip.get("zoom") or 1))
    width = min(take["width"], take["height"] * panel_width / panel_height) / zoom
    height = width * panel_height / panel_width
    keys = sorted(clip.get("keys") or [[0, 0.5, 0.5]])
    limit = lambda value, size, full: round(max(0.0, min(full - size, value * full - size / 2)), 1)
    corners = [[key[0], limit(key[1], width, take["width"]), limit(key[2], height, take["height"])] for key in keys]
    return {"take": clip["take"], "file": take["file"], "in": round(start, 4), "out": round(end, 4), "speed": round(speed, 4),
            "wait": round(wait, 4), "width": round(width, 1), "height": round(height, 1), "keys": corners,
            "frozen": round(max(0.0, duration - wait - (end - start) / speed) + wait, 3),
            "source": [take["width"], take["height"]], "bright": float(clip.get("bright") or 1)}


def continued(clip, number, shots):
    """A clip that follows the shot before starts where it ends, however long the voice makes that shot."""
    before = shots[-1]["clips"][number:number + 1] if clip.get("follow") and shots else []
    if before and before[0]["take"] == clip.get("take"):
        return {**clip, "in": source_time(before[0], shots[-1]["duration"])}
    return clip


def source_time(clip, at):
    """The moment of the video shown "at" seconds after the start of the shot."""
    return min(clip["out"], clip["in"] + max(0.0, at - clip["wait"]) * clip["speed"])


def corner(clip, time):
    keys = clip["keys"]
    if time <= keys[0][0]:
        return keys[0][1:]
    for (t0, x0, y0), (t1, x1, y1) in zip(keys, keys[1:]):
        if time <= t1:
            share = (time - t0) / max(0.001, t1 - t0)
            return [x0 + (x1 - x0) * share, y0 + (y1 - y0) * share]
    return keys[-1][1:]


def loupe_still(clip, at, x, y, size, zoom):
    """The name of the enlarged picture of a point of the frame, cut in the original video (see montage_render.py)."""
    time = source_time(clip, at)
    left, top = corner(clip, time)
    scale = clip["width"] / WIDTH
    half = size / zoom / 2 * scale
    values = [round(value) for value in (left + x * scale - half, top + y * scale - half, half * 2)]
    return f"{Path(clip['file']).stem}@{round(time * 1000)}@{'@'.join(map(str, values))}.png"


def loupe_film(clip, start, end, x, y, size, zoom):
    """The enlarged pictures of a moving point, in a grid: its name, its shape and when each one shows in the shot."""
    first, last = (source_time(clip, at) for at in (start, end))
    if last - first < 0.02:
        return {"still": loupe_still(clip, start, x, y, size, zoom)}
    begin = max(start, clip["wait"])
    finish = min(end, clip["wait"] + (clip["out"] - clip["in"]) / clip["speed"])
    count = min(LOUPE_PICTURES, math.ceil((finish - begin) * 30) + 1)
    names = [loupe_still(clip, at, x, y, size, zoom).removesuffix(".png") for at in (begin, finish)]
    _, _, left, top, _ = names[1].split("@")
    return {"still": f"{names[0]}@{left}@{top}@{round((last - first) * 1000)}@{count}.jpg",
            "film": {"columns": LOUPE_COLUMNS, "count": count, "start": begin, "end": finish}}


def radar_points(project, effect):
    """The minimap of some throws, in shares of the radar picture."""
    chosen = effect.get("throws")
    throws = [throw for index, throw in enumerate(project["throws"]) if chosen is None or index in chosen]
    if not throws:
        return None
    radar = throws[0]["radar"]
    place = lambda point: [round((point[0] - radar["originX"]) / radar["units"], 5),
                           round((radar["originY"] - point[1]) / radar["units"], 5)]
    return {"image": radar["image"], "throws": [
        {"from": place(throw["position"]), "to": place(throw["impact"]), "color": throw.get("color") or COLORS[index % 3],
         "label": throw.get("label") or "", "kind": throw["kind"]}
        for index, throw in enumerate(throws) if throw["map"] == throws[0]["map"]]}


def plan(project):
    """The whole timeline: the shots, the voice, the captions, the effects and what deserves a look."""
    shots, voices, captions, effects, notes = [], [], [], [], []
    places = {}
    note = lambda shot, text, level="warning": notes.append({"shot": shot["id"], "text": text, "level": level})
    parsed = []
    for shot in project["shots"]:
        words = parse_text(shot["text"])
        parsed.append((words, *word_times(shot, words)))
    at, previous_gap = 0.0, None
    for index, shot in enumerate(project["shots"]):
        words, times, exact = parsed[index]
        voice = shot.get("voice") if words else None
        lead = LEAD if previous_gap is None else max(0.0, min(0.04, previous_gap))
        previous_gap = None
        last = index + 1 == len(project["shots"])
        # A pause set on the last shot replaces its usual end, so that the video can loop.
        extra = max(0.0, float(shot.get("after") or 0))
        if words:
            tail = TAIL if not last else LAST_TAIL if shot.get("after") is None else 0.0
            following = None if last else project["shots"][index + 1].get("voice")
            if voice and following and parsed[index + 1][0] and following["track"] == voice["track"] and exact:
                gap = following["words"][0][0] - voice["words"][-1][1]
                if -0.05 <= gap < SAME_SENTENCE and not extra:
                    previous_gap, tail = max(0.0, gap), max(0.0, gap - 0.04)
            duration = lead + times[-1][1] + tail + extra
        else:
            duration = max(0.1, float(shot.get("seconds") or 2))
        # Whole frames, so that the pictures and the sound never drift apart.
        duration = round(duration * 60) / 60
        if voice:
            start = voice["words"][0][0] - min(lead, 0.05)
            length = min(duration, min(lead, 0.05) + times[-1][1] + (tail if previous_gap is not None else 0.1))
            piece = {"file": voice["track"], "from": round(max(0.0, start), 4), "length": round(length, 4),
                     "at": round(at + lead - min(lead, 0.05), 4)}
            before = voices[-1] if voices else None
            if before and before["file"] == piece["file"] and abs(before["at"] + before["length"] - piece["at"]) < 0.03 \
                    and abs(before["from"] + before["length"] - piece["from"]) < 0.03:
                before["length"] = round(piece["from"] + piece["length"] - before["from"], 4)
            else:
                voices.append(piece)
        count = max(1, min(3, len(shot["clips"])))
        clips = [entry for number, clip in enumerate(shot["clips"])
                 if (entry := clip_plan(project, continued(clip, number, shots), count, times, lead, duration))]
        shots.append({"id": shot["id"], "start": round(at, 4), "duration": round(duration, 4), "lead": round(lead, 4),
                      "clips": clips, "panels": count, "volume": float(shot.get("volume", 0.25)), "exact": exact,
                      "voice": voice["track"] if voice else None,
                      "words": [{**word, "start": round(at + lead + time[0], 3), "end": round(at + lead + time[1], 3)}
                                for word, time in zip(words, times)]})
        groups = {}
        for word in shots[-1]["words"]:
            groups.setdefault(word["caption"], []).append(word)
        for group in groups.values():
            captions.append({"shot": shot["id"], "from": round(group[0]["start"] - 0.04, 3),
                             "to": round(min(group[-1]["end"] + 0.35, at + duration if last else 1e9), 3),
                             "words": [[re.sub(r"[,.;:]+$", "", word["text"]), word["accent"], word["start"]] for word in group]})
        for effect in shot["effects"]:
            start = moment(effect.get("from"), times, lead, duration, 0.1 if effect["type"] != "steps" else 0)
            until = effect.get("to") or {}
            end = min(duration, moment(None if until.get("shot") else until, times, lead, duration, duration))
            entry = {**effect, "shot": shot["id"], "tag": f"{shot['id']} / {effect['name']}",
                     "start": round(at + start, 3), "end": round(at + max(end, start + 0.2), 3)}
            if effect["type"] == "banner":
                length = max(BANNER_SHORTEST, min(BANNER_SECONDS, float(effect.get("seconds") or BANNER_SECONDS)))
                # Its video plays up to the moment it has to close, then jumps to its closing.
                entry.update(x=WIDTH // 2, y=effect.get("y", BANNER_Y), end=round(at + start + length, 3),
                             close=round(BANNER_SECONDS - BANNER_LEAVE, 3))
            elif effect["type"] == "radar":
                entry["radar"] = radar_points(project, effect)
            elif effect["type"] == "steps" and len(effect.get("labels") or []) == len(project["throws"]):
                entry["colors"] = [throw.get("color") for throw in project["throws"]]
            elif effect["type"] == "aim" and clips:
                size, zoom = 360, float(effect.get("zoom") or 2.8)
                entry.update(loupe_film(clips[0], start, max(start, end), effect.get("x", 540), effect.get("y", 960), size, zoom))
                if film := entry.get("film"):
                    film.update(start=round(at + film["start"], 4), end=round(at + film["end"], 4))
            effects.append(entry)
            if end <= start and not until.get("shot") and effect["type"] != "banner":
                note(shot, f"« {effect['name']} » finit avant de commencer")
        if not clips:
            note(shot, "aucune image", "error")
        elif any(is_outdated(project, project["takes"][clip["take"]]) for clip in clips):
            note(shot, "image de l’ancien lancer, à refilmer")
        elif (frozen := max(clip["frozen"] for clip in clips)) > MAX_FROZEN:
            note(shot, f"image figée pendant {frozen:.1f} s".replace(".", ","), "info")
        if words and len(words) / max(0.1, times[-1][1]) > MAX_WORDS_PER_SECOND:
            note(shot, "texte trop rapide")
        if voice and not exact:
            note(shot, "le texte a changé depuis l’enregistrement de la voix")
        elif words and not voice:
            note(shot, "pas encore de voix")
        places[shot["id"]] = at, times, lead, duration
        at += duration
    extend_effects(effects, shots, places)
    # A caption leaves when the next one comes.
    for caption, following in zip(captions, captions[1:]):
        caption["to"] = round(min(caption["to"], following["from"]), 3)
    if captions and captions[0]["from"] < 0.3:
        captions[0]["from"] = 0.0
    if not project["shots"]:
        notes.append({"shot": None, "text": "aucun plan", "level": "error"})
    if at > 60:
        notes.append({"shot": None, "text": "la vidéo dépasse une minute", "level": "info"})
    if any((shot["voice"] or "").startswith("guide") for shot in shots):
        notes.append({"shot": None, "text": "la voix est provisoire", "level": "info"})
    return {"total": round(at, 4), "shots": shots, "voices": voices, "captions": captions, "effects": effects, "notes": notes}


def join_words(words):
    return " and ".join(filter(None, (", ".join(words[:-1]), words[-1]))) if words else ""


def posts(project):
    """The text of each platform, until it is edited in the page. Few hashtags, like the big videos of the game."""
    throws = project["throws"]
    maps = list(dict.fromkeys(throw["map"].split("_")[-1] for throw in throws))
    title = next((plain(shot["text"]).rstrip(" .") for shot in project["shots"] if plain(shot["text"])), project["name"])
    credits = list(dict.fromkeys(", ".join(filter(None, (throw["player"], throw.get("team")))) for throw in throws if throw["player"]))
    body = ["Save this for your next match", "Which spot should I do next? Comment the map"]
    body += ["", "Utility from:", *credits] if credits else []
    if maps:
        body.insert(0, f"{join_words([*dict.fromkeys(throw['label'] for throw in throws if throw['label'])]) or 'Lineup'} on "
                       f"{join_words([name.capitalize() for name in maps])}")
    tags = {"tiktok": "#cs2 #counterstrike", "instagram": " ".join(["#cs2 #counterstrike", *(f"#{name}" for name in maps[:2]), "#smoke"]),
            "youtube": " ".join(["#cs2 #counterstrike2", *(f"#{name}" for name in maps[:2]), "#shorts"])}
    texts = {name: "\n".join([title, "", *body, "", value]) for name, value in tags.items()}
    return {**texts, **{name: text for name, text in (project.get("posts") or {}).items() if text}}


def feedback_text(project):
    """The comments still open, ready to paste in the chat."""
    clock = lambda seconds: f"{int(seconds // 60):02}:{seconds % 60:04.1f}"
    lines = [f"Montage : {project['id']}, version {project['version']}"]
    for number, note in enumerate((note for note in project["feedback"] if note["status"] == "open"), 1):
        when = "général" if note.get("at") is None else clock(note["at"]) + (f" → {clock(note['to'])}" if note.get("to") else "")
        target = f" {note['target']}" if note.get("target") else ""
        lines.append(f"{number}. [{when}]{target} : {note['text']}")
    return "\n".join(lines)
