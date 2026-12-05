"""The addresses of the Montage page, called by utility_app.py: /montages/… and /api/montages/…"""
import re
import tempfile
from pathlib import Path
from urllib.parse import parse_qs

import montage_voicestudio
from library_index import library_index
from clip_thumbnails import THUMBNAIL_FOLDER
from explorer_window import show_in_explorer
from montage_capture import callout, film, key_names, set_throw, throw_entry
from montage_project import (BANNER_PREVIEW, StaleProject, create_project, delete_project, feedback_text, list_projects,
                             parse_text, plan, posts, project_file, project_folder, read_project, script, spoken,
                             write_project)
from montage_render import FONT, GSAP, banner_preview, export_montage, still
from montage_voice import guide_voice, import_voice
from throw_index import indexed_maps
from utility_combos import is_combo
from utility_video import find_csdm

ROOT = Path(__file__).resolve().parent
ASSETS = {"index.html", "montages.css", "montages.js", "player.js", "timeline.js", "panels.js", "stage.js", "stage.css"}
FOUND_THROWS = 60
JSON_LIMIT, AUDIO_LIMIT = 4_000_000, 60_000_000


def described(app, project):
    with app.lock:
        job = {key: app.job.get(key) for key in ("id", "controllable", "state", "phase", "messages", "error", "montage", "task", "result")}
        busy = app.busy()
    job["message"] = (job.pop("messages") or [""])[-1]
    return {**content(project), "job": job, "busy": busy}


def content(project):
    return {"project": project, "plan": plan(project), "script": script(project), "feedback": feedback_text(project),
            "posts": posts(project), "keys": [key_names(throw["controls"]) for throw in project["throws"]]}


def library_throws(output, map_name, text):
    """The library throws that match a search, favourites and best scores first."""
    words, found = text.lower().split(), []
    index = library_index(output)
    maps = index.map_names()
    # Only the chosen map is read when there is one.
    for name in ([map_name] if map_name in maps else [] if map_name else maps):
        radar = index.map_radar(name) or {}
        for clip in index.map_clips(name):
            if is_combo(clip) or not clip.get("lineup"):
                continue
            score = (bool(clip.get("favorite")), clip.get("potentialScore") or 0)
            found.append((score, name, radar, clip))
    found.sort(key=lambda item: item[0], reverse=True)
    throws = []
    for (favorite, _), name, radar, clip in found:
        label = callout(output, name, clip, radar, clip.get("calloutOverride"))
        content = f"{name} {clip['kind']} {clip.get('player')} {label} {clip['exportId']}".lower()
        if all(word in content for word in words):
            throws.append({"exportId": clip["exportId"], "file": clip["file"], "map": name, "kind": clip["kind"],
                           "player": clip.get("player"), "label": label, "favorite": favorite, "video": clip["video"],
                           "thumbnail": f"/exports/{clip['exportId']}/{THUMBNAIL_FOLDER}/{Path(clip['file']).stem}.jpg",
                           "source": clip.get("source"), "round": clip.get("round")})
            if len(throws) == FOUND_THROWS:
                break
    # Maps known only from the throw index are offered too, as in the library.
    return {"throws": throws, "maps": sorted({*maps, *indexed_maps(output)})}


def get(handler, app, path, query):
    """Answers a GET, or returns False."""
    values = {key: value[0] for key, value in parse_qs(query).items()}
    if path == "/api/montages":
        handler.json_response({"montages": list_projects(app.output)})
    elif path == "/api/montages/project":
        handler.json_response(described(app, read_project(app.output, values.get("id"))), allow_gzip=True)
    elif path == "/api/montages/status":
        project = read_project(app.output, values.get("id"))
        status = described(app, project)
        handler.json_response({"rev": project["rev"], "job": status["job"], "busy": status["busy"]})
    elif path == "/api/montages/library":
        handler.json_response(library_throws(app.output, values.get("map", ""), values.get("q", "")), allow_gzip=True)
    elif path.startswith("/montages/files/"):
        project_id, _, name = path.removeprefix("/montages/files/").partition("/")
        file = project_file(app.output, project_id, name)
        if name.startswith("stills/") and not file.is_file():
            still(project_folder(app.output, project_id), read_project(app.output, project_id), file.name)
        elif name == f"media/{BANNER_PREVIEW}":
            banner_preview(project_folder(app.output, project_id))
        if not file.is_file():
            return False
        handler.send_file(file)
    elif path.startswith("/montages/"):
        name = path.removeprefix("/montages/")
        file = {GSAP.name: GSAP, FONT.name: FONT}.get(name) or (ROOT / "montages" / name if name in ASSETS else None)
        if file is None or not file.is_file():
            return False
        handler.send_file(file)
    else:
        return False
    return True


def changed(app, project_id, change):
    """Applies a change to the saved project, whatever the page did meanwhile."""
    with app.lock:
        project = read_project(app.output, project_id)
        result = change(project)
        write_project(app.output, project)
    return project, result


def keep_voice(app, project_id, worked):
    """Gives the voice found for each shot to the project as it is now, then deletes the recordings no shot uses any
    more: a new voice replaces the old one."""
    voices = {shot["id"]: shot.get("voice") for shot in worked["shots"] if shot.get("voice")}

    def change(project):
        for shot in project["shots"]:
            voice = voices.get(shot["id"])
            if voice and [spoken(word) for word in voice["said"]] == [spoken(word["text"]) for word in parse_text(shot["text"])]:
                shot["voice"] = voice
    project, _ = changed(app, project_id, change)
    used = {(shot.get("voice") or {}).get("track") for shot in project["shots"]}
    for file in (project_folder(app.output, project_id) / "voice").glob("*.wav"):
        if file.name not in used:
            file.unlink(missing_ok=True)


def start(app, project_id, task, description, work):
    with app.lock:
        if app.busy():
            raise ValueError("Un autre traitement est en cours. Attends qu’il se termine.")
        return app.start_job(work, log_kind="montage", description=description, montage=project_id, task=task,
                             controllable=task == "film")


def start_voice(app, project_id, shots, source, task):
    """source(folder, project, shots, report) reads a voice and returns the shots it does not say."""
    project = read_project(app.output, project_id)
    folder = project_folder(app.output, project_id)

    def work(report):
        worked, missing = source(folder, project, shots, report)
        keep_voice(app, project_id, worked)
        return {"result": {"missing": missing}}
    return start(app, project_id, task, f"Voix · {project['name']}", work)


def studio_voice(folder, project, shots, report):
    """The voice of the shots (all of them by default), read by VoiceStudio."""
    chosen = {**project, "shots": [shot for shot in project["shots"] if not shots or shot["id"] in shots]}
    with tempfile.TemporaryDirectory(prefix="montage-voice-") as directory:
        target = Path(directory) / "voice.wav"
        montage_voicestudio.speak(script(chosen), target, report)
        return import_voice(folder, project, target, shots=shots, report=report)


def post(handler, app, path, data):
    """Answers a POST with JSON, or returns False."""
    output, project_id = app.output, data.get("id")
    if path == "/api/montages/create":
        handler.json_response({"project": create_project(output, data.get("name"), data.get("source"), data.get("template") is True)})
    elif path == "/api/montages/save":
        project = data.get("project")
        if not isinstance(project, dict) or type(project.get("rev")) is not int:
            raise ValueError("Montage invalide.")
        plan(project)
        with app.lock:
            try:
                write_project(output, project, expected=project["rev"])
            except StaleProject:
                handler.json_response({"stale": True, **content(read_project(output, project["id"]))})
                return True
        handler.json_response(described(app, project), allow_gzip=True)
    elif path == "/api/montages/delete":
        with app.lock:
            if app.job["state"] == "running" and app.job.get("montage") == project_id:
                raise ValueError("Attends la fin du traitement de ce montage.")
            delete_project(output, project_id)
        handler.json_response({"deleted": True})
    elif path == "/api/montages/throw":
        entry = throw_entry(output, app.radar_installation(), project_id, data.get("exportId"), data.get("file"))
        project, _ = changed(app, project_id, lambda project: set_throw(project, data.get("index"), entry))
        handler.json_response(described(app, project))
    elif path == "/api/montages/film":
        requests = data.get("requests")
        if not isinstance(requests, list) or not requests:
            raise ValueError("Choisis au moins une vue à filmer.")

        def work(report):
            return {"result": {"takes": film(output, find_csdm(app.csdm), project_id, requests, report)}}
        handler.json_response({"job": start(app, project_id, "film", f"Tournage · {project_id}", work)}, 202)
    elif path == "/api/montages/guide":
        source = lambda folder, project, shots, report: guide_voice(folder, project, shots=shots, report=report)
        handler.json_response({"job": start_voice(app, project_id, data.get("shots"), source, "voice")}, 202)
    elif path == "/api/montages/speak":
        handler.json_response({"job": start_voice(app, project_id, data.get("shots"), studio_voice, "voice")}, 202)
    elif path == "/api/montages/export":
        work = lambda report: {"result": {"file": export_montage(output, project_id, report).name}}
        handler.json_response({"job": start(app, project_id, "export", f"Export · {project_id}", work)}, 202)
    elif path == "/api/montages/open":
        show_in_explorer(project_file(output, project_id, f"export/{data.get('file')}"))
        handler.json_response({"opened": True})
    else:
        return False
    return True


def post_audio(handler, app, query, body):
    """A recording dropped in the page."""
    values = {key: value[0] for key, value in parse_qs(query).items()}
    shots = [shot for shot in values.get("shots", "").split(",") if re.fullmatch(r"plan-\d+", shot)] or None

    def source(folder, project, shots, report):
        with tempfile.TemporaryDirectory(prefix="montage-voice-") as directory:
            file = Path(directory) / "voice.audio"
            file.write_bytes(body)
            return import_voice(folder, project, file, shots=shots, report=report)
    handler.json_response({"job": start_voice(app, values.get("id"), shots, source, "voice")}, 202)
