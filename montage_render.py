"""The pictures of a montage: its takes and their preview copies, the loupe stills, and the exported video.

The export has two steps: FFmpeg cuts the takes and mixes the voice (build/media/base.mp4), then HyperFrames lays the
stage over it, drawn by the same montages/stage.js as the preview. HyperFrames and GSAP live in .local/hyperframes:
npm install --prefix .local/hyperframes hyperframes gsap
"""
import json
import math
import os
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from compilation_video import ffmpeg_tools
from follow_banner import DURATION as BANNER_SECONDS, STRIP_HEIGHT as BANNER_HEIGHT, banner_file
from montage_project import (BANNER_PREVIEW, HEIGHT, LOUPE_COLUMNS, WIDTH, corner, panel_size, plan, project_folder, read_project, save_version, slug, source_time,
                             write_project)
from utility_video import run

ROOT = Path(__file__).resolve().parent
HYPERFRAMES = ROOT / ".local" / "hyperframes" / "node_modules"
GSAP = HYPERFRAMES / "gsap" / "dist" / "gsap.min.js"
FONT = ROOT / "fonts" / "SairaCondensed-Bold.ttf"
STAGE_FILES = ("stage.js", "stage.css")
STILL = re.compile(r"([\w-]+)@(\d+)@(-?\d+)@(-?\d+)@(\d+)@?(\d+)?\.png")
FILM = re.compile(r"([\w-]+)@(\d+)@(-?\d+)@(-?\d+)@(\d+)@(-?\d+)@(-?\d+)@(\d+)@(\d+)\.jpg")
LOOK = "eq=contrast=1.06:saturation=1.15"
GAME_SOUND = "aresample=48000,aformat=channel_layouts=stereo,alimiter=limit=0.5:level=0"


def video_info(file):
    result = run([ffmpeg_tools()[1], "-v", "error", "-select_streams", "v:0", "-show_entries",
                  "stream=width,height:format=duration", "-of", "json", file], capture_output=True, encoding="utf-8")
    data = json.loads(result.stdout)
    if not data.get("streams"):
        raise ValueError(f"Vidéo illisible · {Path(file).name}")
    return data["streams"][0]["width"], data["streams"][0]["height"], float(data["format"]["duration"])


def add_media(folder, name, video, *, move=False):
    """Adds a video to the files of the montage, with a light copy that the page can jump into at once."""
    for kind in ("takes", "proxy"):
        (folder / kind).mkdir(parents=True, exist_ok=True)
    target = folder / "takes" / f"{name}.mp4"
    number = 1
    while target.exists():
        number += 1
        target = folder / "takes" / f"{name}-v{number}.mp4"
    width, height, duration = video_info(video)
    run([ffmpeg_tools()[0], "-v", "error", "-y", "-i", video, "-vf", "scale=-2:1080", "-r", "60", "-c:v", "libx264", "-preset",
         "veryfast", "-crf", "21", "-g", "12", "-bf", "0", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
         folder / "proxy" / target.name], capture_output=True)
    if move:
        shutil.move(video, target)
    else:
        shutil.copyfile(video, target)
    return {"file": target.name, "width": width, "height": height, "duration": round(duration, 3)}


def add_take(folder, project, name, video, *, move=False, **details):
    """Adds a video to the montage under a name."""
    project["takes"][name] = {**add_media(folder, name, video, move=move), **details}
    return project["takes"][name]


def still(folder, project, name):
    """An enlarged square of a take, as named by montage_project.loupe_still, or a grid of them (loupe_film). Made once."""
    file = folder / "stills" / name
    match = STILL.fullmatch(name) or FILM.fullmatch(name)
    take = match and next((take for take in project["takes"].values() if Path(take["file"]).stem == match[1]), None)
    if file.is_file() or not take:
        return file
    time, x, y, size = (int(match[index]) for index in (2, 3, 4, 5))
    size = max(8, min(size, take["width"], take["height"]))
    x, y = max(0, min(take["width"] - size, x)), max(0, min(take["height"] - size, y))
    file.parent.mkdir(exist_ok=True)
    if name.endswith(".jpg"):
        right, bottom, span, count = (int(match[index]) for index in (6, 7, 8, 9))
        span /= 1000
        moved = lambda start, end: f"'{start}+({end - start})*min(1,t/{span})'"
        rows = math.ceil(count / LOUPE_COLUMNS)
        ready = file.with_name(f"{uuid4().hex}.jpg")
        run([ffmpeg_tools()[0], "-v", "error", "-y", "-ss", f"{time / 1000:.3f}", "-i", folder / "takes" / take["file"], "-frames:v", "1",
             "-vf", f"setpts=PTS-STARTPTS,crop={size}:{size}:{moved(x, right)}:{moved(y, bottom)},fps={(count - 1) / span:.5f},"
             f"trim=end_frame={count},scale=360:360:flags=lanczos,{LOOK},tpad=stop_mode=clone:stop={count},"
             f"tile={LOUPE_COLUMNS}x{rows}", "-q:v", "2", ready], capture_output=True)
        ready.replace(file)
        return file
    run([ffmpeg_tools()[0], "-v", "error", "-y", "-ss", f"{max(0, min(time / 1000, take['duration'] - 0.05)):.3f}", "-i",
         folder / "takes" / take["file"], "-frames:v", "1", "-vf", f"crop={size}:{size}:{x}:{y},scale=720:720:flags=lanczos,{LOOK}",
         file], capture_output=True)
    return file


def banner_preview(folder):
    """The follow banner as the page plays it: a WebM that keeps its transparency. Made once per montage."""
    file = folder / "media" / BANNER_PREVIEW
    if not file.is_file():
        file.parent.mkdir(parents=True, exist_ok=True)
        ready = file.with_name(f"{uuid4().hex}.webm")
        run([ffmpeg_tools()[0], "-v", "error", "-y", "-i", banner_file(ffmpeg_tools()[0]), "-an", "-c:v", "libvpx-vp9",
             "-pix_fmt", "yuva420p", "-b:v", "0", "-crf", "30", "-auto-alt-ref", "0", ready], capture_output=True)
        ready.replace(file)
    return file


def keyed(keys, axis, offset):
    """The FFmpeg expression of a corner of the frame, moving from key to key. The video starts at offset."""
    if len(keys) == 1:
        return str(keys[0][axis])
    expression = str(keys[-1][axis])
    for (t0, *first), (t1, *second) in reversed(list(zip(keys, keys[1:]))):
        a, b = first[axis - 1], second[axis - 1]
        length = max(0.001, t1 - t0)
        expression = f"if(lt(t,{t1 - offset:.3f}),{a}+({b - a:.2f})*(t-({t0 - offset:.3f}))/{length:.3f},{expression})"
    return f"if(lt(t,{keys[0][0] - offset:.3f}),{keys[0][axis]},{expression})"


def base_video(folder, timeline, target):
    """The takes cut to the timeline, with the game quiet under the voice."""
    ffmpeg = ffmpeg_tools()[0]
    graph, inputs, count = [], [], 0
    for index, shot in enumerate(timeline["shots"]):
        frames = round(shot["duration"] * 60)
        seconds = frames / 60
        if not shot["clips"]:
            graph.append(f"color=c=0x0b1017:s={WIDTH}x{HEIGHT}:r=60:d={seconds:.4f},setsar=1[v{index}]")
            graph.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={seconds:.4f}[a{index}]")
            continue
        panel_width, panel_height = panel_size(len(shot["clips"]))
        for number, clip in enumerate(shot["clips"]):
            inputs += ["-ss", f"{clip['in']:.4f}", "-t", f"{clip['out'] - clip['in']:.4f}", "-i", folder / "takes" / clip["file"]]
            x, y = (keyed(clip["keys"], axis, clip["in"]) for axis in (1, 2))
            wait = round(clip["wait"] * 60)
            bright = f",eq=gamma={clip['bright']}" if clip["bright"] != 1 else ""
            graph.append(f"[{count + number}:v]setpts=PTS-STARTPTS,crop={clip['width']}:{clip['height']}:'{x}':'{y}',"
                         f"scale={panel_width}:{panel_height}:flags=lanczos,setsar=1,setpts=PTS/{clip['speed']},fps=60"
                         f"{bright},unsharp=3:3:0.3,tpad=start_mode=clone:start={wait}:stop_mode=clone:stop_duration={seconds + 1:.2f},"
                         f"trim=end_frame={frames},setpts=PTS-STARTPTS[p{index}x{number}]")
        panels = "".join(f"[p{index}x{number}]" for number in range(len(shot["clips"])))
        graph.append(f"{panels}vstack={len(shot['clips'])}[v{index}]" if len(shot["clips"]) > 1 else f"{panels}null[v{index}]")
        clip = shot["clips"][0]
        length = clip["out"] - clip["in"]
        volume = shot["volume"] if clip["speed"] > 0.95 else 0
        graph.append(f"[{count}:a]{GAME_SOUND},volume={volume},afade=t=in:d=0.1,afade=t=out:st={max(0, length - 0.2):.3f}:d=0.2,"
                     f"adelay={round(clip['wait'] * 1000)}:all=1,apad,atrim=duration={seconds:.4f},asetpts=PTS-STARTPTS[a{index}]")
        count += len(shot["clips"])
    total = len(timeline["shots"])
    graph.append("".join(f"[v{index}][a{index}]" for index in range(total)) + f"concat=n={total}:v=1:a=1[joined][game]")
    # The follow banners, over the graded picture, as in the compilations; their voice is left out.
    banners = [effect for effect in timeline["effects"] if effect["type"] == "banner" and effect["start"] < timeline["total"]]
    graph.append(f"[joined]{LOOK}[b0]")
    for index, banner in enumerate(banners):
        opened, close = banner["end"] - banner["start"] - banner["close"], banner["close"]
        graph.append(f"[{count + len(timeline['voices']) + index}:v]split[open{index}][shut{index}]")
        graph.append(f"[open{index}]trim=end={opened:.4f},setpts=PTS-STARTPTS[opening{index}]")
        graph.append(f"[shut{index}]trim=start={BANNER_SECONDS - close:.4f},setpts=PTS-STARTPTS[closing{index}]")
        graph.append(f"[opening{index}][closing{index}]concat=n=2:v=1:a=0,setpts=PTS-STARTPTS+{banner['start']:.4f}/TB[banner{index}]")
        graph.append(f"[b{index}][banner{index}]overlay=0:{round(banner['y'] - BANNER_HEIGHT / 2)}:eof_action=pass[b{index + 1}]")
    graph.append(f"[b{len(banners)}]format=yuv420p[v]")
    for index, voice in enumerate(timeline["voices"]):
        inputs += ["-ss", f"{voice['from']:.4f}", "-t", f"{voice['length']:.4f}", "-i", folder / "voice" / voice["file"]]
        graph.append(f"[{count + index}:a]aresample=48000,aformat=channel_layouts=stereo,afade=t=in:d=0.015,"
                     f"afade=t=out:st={max(0, voice['length'] - 0.05):.3f}:d=0.05,adelay={round(voice['at'] * 1000)}:all=1[w{index}]")
    spoken = len(timeline["voices"])
    for banner in banners:
        inputs += ["-i", banner_file(ffmpeg)]
    graph.append("[game]" + "".join(f"[w{index}]" for index in range(spoken))
                 + f"amix=inputs={spoken + 1}:duration=first:normalize=0,alimiter=limit=0.85:level=0[a]")
    script = target.with_suffix(".txt")
    script.write_text(";\n".join(graph), encoding="utf-8")
    run([ffmpeg, "-v", "error", "-y", *inputs, "-filter_complex", ";".join(graph), "-map", "[v]", "-map", "[a]", "-t",
         f"{timeline['total']:.4f}", "-c:v", "libx264", "-preset", "fast", "-crf", "14", "-g", "30", "-c:a", "aac", "-b:a", "192k",
         target], capture_output=True)


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>{title}</title>
<script src="media/gsap.min.js"></script><script src="media/data.js"></script><script src="media/stage.js"></script>
<link rel="stylesheet" href="media/stage.css">
<style>*{{box-sizing:border-box;margin:0}}body{{background:#000}}#root{{position:relative;width:1080px;height:1920px;overflow:hidden;background:#000}}
#base{{position:absolute;inset:0;width:1080px;height:1920px}}</style></head><body>
<div id="root" data-composition-id="root" data-start="0" data-duration="{total}" data-width="1080" data-height="1920" data-fps="60">
 <video id="base" src="media/base.mp4" data-start="0" data-duration="{total}" data-track-index="0" data-has-audio="true" playsinline></video>
 <div id="stage" class="stage"></div>
</div>
<script>
window.__timelines = window.__timelines || {{}};
window.__timelines.root = montageStage(document.getElementById("stage"), window.MONTAGE, (kind, file) => "media/" + file);
</script></body></html>
"""


def hyperframes_command():
    node = next((ROOT / ".local").glob("node-v*-win-x64/node.exe"), None) or shutil.which("node")
    program = HYPERFRAMES / "hyperframes" / "bin" / "hyperframes.mjs"
    if not node or not program.is_file() or not GSAP.is_file():
        raise ValueError("HyperFrames n’est pas installé. Lance « npm install --prefix .local/hyperframes hyperframes gsap » dans "
                         "le dossier du site.")
    return [node, program]


def export_montage(output, project_id, report):
    """Renders the montage into its export folder, and keeps the project as this version."""
    command = hyperframes_command()
    project = read_project(output, project_id)
    timeline = plan(project)
    if errors := [note for note in timeline["notes"] if note["level"] == "error"]:
        raise ValueError(f"{errors[0]['shot'] or 'Montage'} : {errors[0]['text']}.")
    folder = project_folder(output, project_id)
    build, media = folder / "build", folder / "build" / "media"
    shutil.rmtree(build, ignore_errors=True)
    media.mkdir(parents=True)
    report("Montage", "Découpe des plans et mixage de la voix…")
    base_video(folder, timeline, media / "base.mp4")
    for effect in timeline["effects"]:
        if effect.get("still"):
            shutil.copyfile(still(folder, project, effect["still"]), media / effect["still"])
        if effect.get("radar"):
            shutil.copyfile(folder / "media" / effect["radar"]["image"], media / effect["radar"]["image"])
    for file in (GSAP, FONT, *(ROOT / "montages" / name for name in STAGE_FILES)):
        shutil.copyfile(file, media / file.name)
    (media / "data.js").write_text("window.MONTAGE = " + json.dumps(timeline, ensure_ascii=True) + ";\n", encoding="ascii")
    (build / "index.html").write_text(PAGE.format(title=slug(project["name"]), total=f"{timeline['total']:.4f}"), encoding="utf-8")
    target = folder / "export" / f"{project_id}-v{project['version']}.mp4"
    target.parent.mkdir(exist_ok=True)
    report("Montage", "Dessin des textes et des effets (environ 2 minutes)…")
    environment = {**os.environ, "HYPERFRAMES_NO_TELEMETRY": "1",
                   "PATH": os.pathsep.join([str(ffmpeg_tools()[0].parent), str(Path(command[0]).parent), os.environ["PATH"]])}
    try:
        run([*command, "render", "-q", "delivery", "-f", "60", "--max-bitrate", "20M", "-o", target], cwd=build, env=environment,
            capture_output=True, encoding="utf-8", errors="replace")
    except subprocess.CalledProcessError as error:
        lines = [line for line in (error.stderr or error.stdout or "").splitlines() if line.strip()]
        raise ValueError("Le rendu a échoué. " + " ".join(lines[-2:])[:400]) from error
    shutil.rmtree(build, ignore_errors=True)
    # The project may have been edited during the render: the version is added to its current state.
    project = read_project(output, project_id)
    project["exports"].insert(0, {"file": target.name, "version": project["version"], "seconds": round(timeline["total"], 1),
                                  "date": datetime.now().astimezone().isoformat(timespec="minutes")})
    write_project(output, save_version(output, project))
    return target


def frame_at(output, project_id, time, target):
    """A picture of the montage without its texts and effects, in its 1080 × 1920 frame: to place an effect on it."""
    project = read_project(output, project_id)
    shots = plan(project)["shots"]
    shot = next((shot for shot in shots if time < shot["start"] + shot["duration"]), shots[-1])
    if not shot["clips"]:
        raise ValueError(f"{shot['id']} : aucune image.")
    panel_width, panel_height = panel_size(len(shot["clips"]))
    inputs, graph = [], []
    for index, clip in enumerate(shot["clips"]):
        moment = source_time(clip, time - shot["start"])
        x, y = corner(clip, moment)
        inputs += ["-ss", f"{max(0, moment - 0.02):.3f}", "-i", project_folder(output, project_id) / "takes" / clip["file"]]
        graph.append(f"[{index}:v]crop={clip['width']}:{clip['height']}:{x}:{y},scale={panel_width}:{panel_height},setsar=1[p{index}]")
    panels = "".join(f"[p{index}]" for index in range(len(graph)))
    graph.append(f"{panels}vstack={len(graph)}[v]" if len(graph) > 1 else f"{panels}null[v]")
    run([ffmpeg_tools()[0], "-v", "error", "-y", *inputs, "-filter_complex", ";".join(graph), "-map", "[v]", "-frames:v", "1", target],
        capture_output=True)
