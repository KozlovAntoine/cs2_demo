import contextvars
import json
import re
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from enemy_pov import clip_povs
from follow_banner import BANNER, DURATION as BANNER_SECONDS, VOICE, VOICE_AT, VOICE_VOLUME, banner_file
from compilation_titles import FRAME_HEIGHT, FRAME_TOP, HEIGHT, WIDTH, titles
from job_control import job_checkpoint
from utility_video import run


FPS = 60
# CS2 demos record 64 ticks a second; clip videos start on the clip's startTick.
TICK_RATE = 64
FADE_SECONDS = 0.25
MAX_CLIPS = 30
# When the follow banner comes in the platform versions, in seconds from the start of the video.
BANNER_AT = 3.0
# Instagram's caption limit, the shortest of the three platforms.
DESCRIPTION_MAX = 2200
META_VERSION = 1
COMPILATION_FOLDER = "compilations"
KIND_LABELS = {"smoke": "SMOKE", "flash": "FLASH", "he": "HE", "molo": "MOLOTOV", "combo": "COMBO"}
PLURAL_LABELS = {"smoke": "SMOKES", "flash": "FLASHES", "he": "HE GRENADES", "molo": "MOLOTOVS"}
KIND_COLORS = {"smoke": "#8dd3f3", "flash": "#f7df88", "molo": "#fa9c77", "he": "#ed91af", "combo": "#8fe3bd"}
SIDE_COLORS = {"t": "#f29423", "ct": "#378ef0"}
NEUTRAL_COLOR = "#9aa3ae"
# Each key with the buttons of throw_inputs.HELD_BUTTONS that must all be held for it to light up.
MOUSE_KEYS = {"left": ("LEFT CLICK", ("attack",)), "right": ("RIGHT CLICK", ("attack2",)),
              "middle": ("LEFT + RIGHT CLICK", ("attack", "attack2"))}


def ffmpeg_tools():
    folder = Path.home() / ".csdm" / "ffmpeg" / "bin"
    ffmpeg = folder / "ffmpeg.exe" if (folder / "ffmpeg.exe").is_file() else shutil.which("ffmpeg")
    ffprobe = folder / "ffprobe.exe" if (folder / "ffprobe.exe").is_file() else shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        raise ValueError("FFmpeg est nécessaire pour la compilation. Installe-le depuis CS Demo Manager.")
    return Path(ffmpeg), Path(ffprobe)


def probe(ffprobe, video):
    result = subprocess.run([ffprobe, "-v", "error", "-show_entries", "format=duration:stream=codec_type",
                             "-of", "json", video], capture_output=True, encoding="utf-8", errors="replace",
                            timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    data = json.loads(result.stdout or "{}")
    duration = float(data.get("format", {}).get("duration") or 0)
    audio = any(stream.get("codec_type") == "audio" for stream in data.get("streams", ()))
    if duration <= 0:
        raise ValueError(f"Vidéo illisible · {Path(video).name}")
    return duration, audio


def map_label(name):
    return re.sub(r"^(de|cs|ar)_", "", name).replace("_", " ").upper()


def overlap(first, second):
    """The moments covered by both lists of [from, to] spans."""
    spans, i, j = [], 0, 0
    while i < len(first) and j < len(second):
        start, end = max(first[i][0], second[j][0]), min(first[i][1], second[j][1])
        if start < end:
            spans.append([start, end])
        if first[i][1] < second[j][1]:
            i += 1
        else:
            j += 1
    return spans


def controls_keys(clip):
    """The throw's keys, each with the spans in seconds where the thrower holds it, or None for older clips."""
    lineup = clip.get("lineup") or {}
    controls = lineup.get("controls") or {}
    keys = [(key, (key,)) for key in controls.get("directions", ()) if key in ("W", "Q", "S", "D")]
    for flag, label in (("walk", "WALK"), ("crouch", "CROUCH"), ("jump", "JUMP")):
        if controls.get(flag):
            keys.append((label, (flag,)))
    mode = controls.get("mouse")
    if mouse := MOUSE_KEYS.get(mode):
        keys.append(mouse)
    held = lineup.get("held")
    result = []
    for label, buttons in keys:
        spans = None
        if isinstance(held, dict):
            spans = held.get(buttons[0]) or []
            for button in buttons[1:]:
                spans = overlap(spans, held.get(button) or [])
        # The click is drawn as a mouse with the held button lit, the other keys as labelled boxes.
        result.append({"label": label, "held": spans, **({"mouse": mode} if mouse and label == mouse[0] else {})})
    return result


def title_card(item, index, total, duration):
    """What one clip's titles say, and when the throw, the detonation and the camera switch happen in its video."""
    clip = item["clip"]
    kind, side = clip["kind"], clip.get("side", "")

    def moment(key):
        tick, start = clip.get(key), clip.get("startTick")
        if not all(isinstance(value, (int, float)) for value in (tick, start)):
            return None
        seconds = (tick - start) / TICK_RATE
        return seconds if 0 <= seconds < duration else None

    # A team setup's parts all read "GRENADES".
    band = clip.get("band") or KIND_LABELS[kind]
    if kind == "combo" and clip.get("throws"):
        kinds = [throw.get("kind") for throw in clip["throws"]]
        if len(set(kinds)) == 1 and kinds[0] in PLURAL_LABELS:
            # Throws of one kind: "SMOKES".
            band = PLURAL_LABELS[kinds[0]]
        else:
            # "COMBO · SMOKE + SMOKE + FLASH"
            band = f"{band} · {' + '.join(KIND_LABELS.get(kind, '') for kind in kinds)}"
    card = {
        "duration": duration, "color": KIND_COLORS[kind], "band": f"{map_label(item['map'])} · {band}",
        "title": item["title"].upper(), "counter": f"{index:02d}/{total:02d}" if total > 1 else None,
        "player": clip.get("player", ""),
        "team": " · ".join(part for part in ((clip.get("team") or "").upper(), side.upper()) if part),
        "team_color": SIDE_COLORS.get(side, NEUTRAL_COLOR), "keys": controls_keys(clip),
        "launch": moment("launchTick"), "pop": moment("activationTick"), "povs": [],
    }
    # Every release shown in this video: a combo's throws one after another, or the single throw.
    launches = []
    for throw in clip.get("throws") or []:
        tick, start = throw.get("launchTick"), clip.get("startTick")
        if isinstance(tick, (int, float)) and isinstance(start, (int, float)) and 0 <= (tick - start) / TICK_RATE < duration:
            launches.append((tick - start) / TICK_RATE)
    card["launches"] = sorted(launches) or ([card["launch"]] if card["launch"] is not None else [])
    if clip.get("freeze") is False:
        # A combo's landing camera does not show the thrower: nothing to stop on.
        card["launches"], card["launch"] = [], None
    for pov in clip_povs(clip):
        # A team setup's victim view is an enemy POV from its first frame.
        if not isinstance(pov.get("offset"), (int, float)) or not 0 <= pov["offset"] < duration:
            continue
        value = pov.get("value") or 0
        effect = {"blind": f"BLINDED {value:.1f}S", "damage": f"-{value} HP", "inside": "IN THE SMOKE",
                  "watching": "WATCHING THE SMOKE"}.get(
            pov.get("effect"))
        if pov.get("killed"):
            effect = f"{effect} · KILLED" if effect else "KILLED"
        card["povs"].append({"at": pov["offset"], "label": f"ENEMY POV · {pov.get('player', '')}".upper(),
                             "effect": effect})
    card["povs"].sort(key=lambda pov: pov["at"])
    # Each badge stays until the next camera switch.
    for current, following in zip(card["povs"], card["povs"][1:] + [None]):
        current["until"] = following["at"] if following else None
    card["pov"] = card["povs"][0] if card["povs"] else None
    return card


# The freeze before the throw, as measured on a competitor's video: the game stops on one frame, zoomed twice
# around the crosshair, for about 0.65 s, then resumes where it stopped.
FREEZE = {"lead": 0.1, "hold": 0.65, "zoom": 2.0}
# A jump throw is frozen before the jump, while the crosshair is still on the lineup. Read from demos, the jump
# comes about 0.12 s before the release; without the recorded press it is taken this long before it.
JUMP_LEAD_SECONDS = 0.15


def freeze_moments(card, freeze):
    """When to stop the game, once per throw in the clip: just before the release, or just before the jump on a
    jump throw. In clip seconds, without the freezes, sorted."""
    jump = next((key for key in card["keys"] if key.get("label") == "JUMP"), None)
    moments = []
    for launch in card.get("launches") or ([card["launch"]] if card.get("launch") is not None else []):
        moment = launch
        if jump is not None:
            # The last press before this release (a jump throw jumps a few frames before letting go).
            presses = [start for start, _ in jump.get("held") or [] if launch - 1.0 <= start <= launch]
            moment = min(moment, max(presses) if presses else launch - JUMP_LEAD_SECONDS)
        moment = max(0.0, moment - freeze["lead"])
        # Two throws too close together share one freeze.
        if not moments or moment - moments[-1] > 0.2:
            moments.append(moment)
    return moments


def freeze_moment(card, freeze):
    """The first freeze of the clip, or None."""
    moments = freeze_moments(card, freeze)
    return moments[0] if moments else None


def freeze_card(card, at, hold):
    """The titles' moments after the freeze come hold seconds later; the clip gets that much longer."""
    def later(value):
        return value + hold if isinstance(value, (int, float)) and value >= at else value

    card = {**card, "duration": card["duration"] + hold, "launch": later(card.get("launch")), "pop": later(card.get("pop"))}
    card["keys"] = [{**key, "held": [[later(start), later(end)] for start, end in key["held"]] if key.get("held") else key.get("held")}
                    for key in card["keys"]]
    card["povs"] = [{**pov, "at": later(pov["at"]), "until": later(pov.get("until"))} for pov in card.get("povs") or []]
    card["pov"] = card["povs"][0] if card["povs"] else None
    return card


def render_segment(ffmpeg, ffprobe, item, index, total, work, layout=None, freeze=None, banner=None):
    """One clip with its titles. A platform layout moves the titles and the game frame, and brings its fonts,
    copied into the work folder as fonts/. freeze ({"lead", "hold", "zoom"}) stops the game just before the throw,
    zoomed on the crosshair. banner (video, start, top) lays the follow banner over the clip from start seconds into
    it (before its start when negative), top pixels from the top. Returns the segment and its duration."""
    clip_file = Path(item["file"]).resolve()
    duration, audio = probe(ffprobe, clip_file)
    trim = []
    if item.get("trim"):
        # Only part of the video: a POV, or one part of a combo's library video.
        start, length = item["trim"]
        duration = max(0.1, min(length, duration - start))
        trim = ["-ss", f"{start:.3f}", "-t", f"{duration:.3f}"]
    card = title_card(item, index, total, duration)
    moments = freeze_moments(card, freeze) if freeze else []
    for order, at in enumerate(moments):
        # Each freeze pushes the next ones by its length.
        card = freeze_card(card, at + order * freeze["hold"], freeze["hold"])
    # Named relative to the work folder: a drive colon would need escaping inside the filter graph.
    script = f"titles-{index:02d}.ass"
    (work / script).write_text(titles(card, FPS, layout), encoding="utf-8")
    frame_top, front = FRAME_TOP, (f"scale={WIDTH}:{FRAME_HEIGHT}:force_original_aspect_ratio=increase:flags=lanczos,"
                                   f"crop={WIDTH}:{FRAME_HEIGHT},setsar=1")
    fonts = ""
    if layout is not None and getattr(layout, "fonts_dir", None):
        from platform_layouts import frame_filter
        frame_top, front = layout.frame_top, frame_filter(layout)
        folder = work / "fonts"
        if not folder.is_dir():
            folder.mkdir()
            for file in Path(layout.fonts_dir).glob("*.[ot]tf"):
                shutil.copyfile(file, folder / file.name)
        fonts = ":fontsdir=fonts"
    inputs = [*trim, "-i", clip_file]
    if not audio:
        inputs += ["-f", "lavfi", "-t", f"{duration:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
    hold = freeze["hold"] if moments else 0.0
    total_duration = duration + hold * len(moments)
    fade_out = max(0, total_duration - FADE_SECONDS)
    source = f"[0:v]fps={FPS}"
    audio_in = f"[{'0' if audio else '1'}:a]aresample=48000,aformat=channel_layouts=stereo"
    graph = []
    if moments:
        # One frame repeated per freeze: the blurred background and the game stop together, and nothing is
        # skipped. Each loop counts the frames the previous ones added.
        repeats = round(hold * FPS)
        firsts = [round(at * FPS) + order * repeats for order, at in enumerate(moments)]
        source += "".join(f",loop=loop={repeats}:size=1:start={first}" for first in firsts) + f",setpts=N/{FPS}/TB"
        frame_height = (layout.frame_bottom - layout.frame_top) if layout is not None and getattr(layout, "fonts_dir", None) \
            else FRAME_HEIGHT
        crop = getattr(layout, "frame_crop", 0) if layout is not None else 0
        # The crosshair is the middle of the game, which is scaled to cover the frame and cropped from its top.
        scaled = frame_height * 1180 / (1180 - crop) if crop else frame_height
        zoom = freeze["zoom"]
        window_w, window_h = WIDTH / zoom, frame_height / zoom
        x = min(max(WIDTH / 2 - window_w / 2, 0), WIDTH - window_w)
        y = min(max(scaled / 2 - window_h / 2, 0), frame_height - window_h)
        zoomed = (f"crop={window_w:.2f}:{window_h:.2f}:{x:.2f}:{y:.2f},scale={WIDTH}:{frame_height}:flags=lanczos,"
                  "setsar=1")
        # Pieces in the output's time: played, frozen and zoomed, played, and so on.
        cuts = [0.0]
        for first in firsts:
            cuts += [first / FPS, (first + repeats + 1) / FPS]
        count = len(cuts)
        pieces = []
        for number in range(count):
            begin = cuts[number]
            end = cuts[number + 1] if number + 1 < count else None
            limits = f"start={begin:.4f}" + (f":end={end:.4f}" if end is not None else "")
            pieces.append(f"[f{number}]trim={limits},setpts=PTS-STARTPTS{',' + zoomed if number % 2 else ''}[p{number}]")
        # In RGB the zoomed pieces keep an odd height (TikTok's frame is 1245 px), so the pieces fit.
        front += (f",format=rgb24,split={count}" + "".join(f"[f{number}]" for number in range(count)) + ";"
                  + ";".join(pieces) + ";" + "".join(f"[p{number}]" for number in range(count))
                  + f"concat=n={count}:v=1:a=0")
        # Silence while the game is stopped, the sound of the clip between the freezes.
        bounds = [0.0, *moments]
        graph.append(f"{audio_in},asplit={len(bounds)}" + "".join(f"[a{number}]" for number in range(len(bounds))))
        joined = []
        for number, begin in enumerate(bounds):
            end = bounds[number + 1] if number + 1 < len(bounds) else None
            limits = f"start={begin:.4f}" + (f":end={end:.4f}" if end is not None else "")
            graph.append(f"[a{number}]atrim={limits},asetpts=PTS-STARTPTS[s{number}]")
            joined.append(f"[s{number}]")
            if end is not None:
                graph.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={hold:.4f}[q{number}]")
                joined.append(f"[q{number}]")
        graph.append("".join(joined) + f"concat=n={len(joined)}:v=0:a=1[audio]")
        audio_in = "[audio]anull"
    graph += [
        f"{source},split=2[bg][fg]",
        # Blur a small copy for speed, then scale it to fill the vertical frame.
        f"[bg]scale=270:480:force_original_aspect_ratio=increase,crop=270:480,gblur=sigma=12,"
        f"eq=brightness=-0.22:saturation=0.75,scale={WIDTH}:{HEIGHT}[back]",
        # Fill the frame's height and crop the sides of the game.
        f"[fg]{front}[front]",
        f"[back][front]overlay=0:{frame_top},ass={script}{fonts},fade=t=in:st=0:d={FADE_SECONDS},"
        f"fade=t=out:st={fade_out:.3f}:d={FADE_SECONDS}[titled]",
        f"{audio_in},afade=t=in:st=0:d={FADE_SECONDS},afade=t=out:st={fade_out:.3f}:d={FADE_SECONDS}[a]",
    ]
    if banner is not None and -BANNER_SECONDS < banner[1] < total_duration:
        # Laid over the fades, so that it carries on unbroken when it spans the cut to the next clip.
        video, start, top = banner
        shift = f"setpts=PTS-STARTPTS+{start:.4f}/TB" if start >= 0 else f"trim=start={-start:.4f},setpts=PTS-STARTPTS"
        graph += [f"[{inputs.count('-i')}:v]{shift}[banner]",
                  f"[titled][banner]overlay=0:{top}:eof_action=pass,format=yuv420p[v]"]
        inputs += ["-i", video]
    else:
        graph.append("[titled]format=yuv420p[v]")
    segment = work / f"segment-{index:02d}.mp4"
    run([ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *inputs,
         "-filter_complex", ";".join(graph), "-map", "[v]", "-map", "[a]", "-t", f"{total_duration:.3f}",
         "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-r", str(FPS), "-c:a", "aac", "-b:a", "192k",
         "-movflags", "+faststart", segment.name], capture_output=True, encoding="utf-8", cwd=work)
    if not segment.is_file() or not segment.stat().st_size:
        raise ValueError(f"FFmpeg n’a pas livré le segment {index}.")
    return segment, total_duration


# The platform versions of a compilation, in its folder: "<compilation> TikTok.mp4" and so on.
VERSION_LABELS = {"tiktok": "TikTok", "instagram": "Instagram", "youtube": "YouTube"}


def compilation_base(video):
    """The compilation a video belongs to, as the path of its default video (which may not exist): its history
    entry and post text are named after it."""
    video = Path(video)
    for label in VERSION_LABELS.values():
        if video.stem == f"{video.parent.name} {label}":
            return video.with_name(f"{video.parent.name}.mp4")
    return video


def version_path(base, platform):
    return base.with_name(f"{base.stem} {VERSION_LABELS[platform]}.mp4")


def compilation_versions(base):
    """{platform: path} of the versions that exist next to a compilation."""
    return {platform: path for platform in VERSION_LABELS if (path := version_path(base, platform)).is_file()}


def write_meta(video, meta):
    """The compilation's history entry, in its folder: clips, post text, platform links."""
    target = compilation_base(video).with_suffix(".json")
    temporary = target.with_name(f".{target.name}.tmp")
    temporary.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(target)


def compilation_name(items):
    maps = sorted({map_label(item["map"]).title() for item in items})
    kinds = sorted({KIND_LABELS[item["clip"]["kind"]].title() for item in items})
    kinds_label = " ".join(kinds) if len(kinds) <= 2 else "Mix"
    label = f"{' '.join(maps)} {kinds_label}" if len(maps) <= 2 else kinds_label
    label = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", label).strip(" .")[:60] or "Compilation"
    return f"Compilation {label} {len(items)} clips {datetime.now().strftime('%Y-%m-%d %H-%M')}.mp4"


def compilation_target(folder, name):
    """Each compilation gets its own folder, named like its video: video, post text and history entry."""
    stem = Path(name).stem
    candidate, number = stem, 2
    while (folder / candidate).exists():
        candidate, number = f"{stem} ({number})", number + 1
    (folder / candidate).mkdir()
    return folder / candidate / f"{candidate}.mp4"


def compilation_items(output, meta, report=None):
    """The segments of a compilation from its history entry, with their 1080p captures when they exist."""
    from compilation_items import history_segments, render_items

    items = render_items(output, history_segments(output, meta), report)
    if not items:
        raise ValueError("Cette compilation ne liste aucun clip.")
    return items


def render_platform_versions(output, video, report, platforms=None, installation=None, on_capture=None):
    """One video per platform next to a compilation's video, named after it with the platform:
    "<compilation> TikTok.mp4". With a CS Demo Manager installation, clips whose 1080p capture is missing or
    outdated are captured again first. Returns the new files."""
    from platform_layouts import platform_layouts

    ffmpeg, ffprobe = ffmpeg_tools()
    base = compilation_base(video)
    meta = json.loads(base.with_suffix(".json").read_text(encoding="utf-8"))
    if installation is not None:
        from compilation_capture import prepare_hq_clips
        from compilation_items import history_segments, hq_references
        prepare_hq_clips(output, installation, hq_references(history_segments(output, meta)), report, on_capture)
    items = compilation_items(output, meta, report)
    from clip_details import fill_details
    fill_details(output, items, report)
    return assemble_versions(output, ffmpeg, ffprobe, items, report, base, platform_layouts(ffmpeg, platforms))


def assemble_versions(output, ffmpeg, ffprobe, items, report, base, layouts):
    """Renders the platform versions at the same time, one FFmpeg run per version: about a quarter faster than one
    after the other (84 s against 64 s for three versions of two clips). Each version runs in a copy of the job's
    context, so that pausing, stopping and the job log reach it. Returns the videos in the order of layouts."""

    # Drawn once, before the versions start side by side.
    banner_file(ffmpeg)

    def version(layout):
        target = version_path(base, layout.name)
        assemble(output, ffmpeg, ffprobe, items, report, target, layout)
        report(layout.label, f"{target.name} prête.")
        return target

    with ThreadPoolExecutor(max(1, len(layouts))) as pool:
        futures = [pool.submit(contextvars.copy_context().run, version, layout) for layout in layouts]
        # Every version finishes or stops before the first error is raised.
        errors = [future.exception() for future in futures]
    if error := next((error for error in errors if error is not None), None):
        raise error
    return [future.result() for future in futures]


def assemble(output, ffmpeg, ffprobe, items, report, target, layout=None):
    """Renders every clip with its titles, joins them and moves the video to target. The platform versions stop the
    game on the lineup just before each throw (FREEZE); the default video does not."""
    label = layout.label if layout else "Compilation"
    freeze = FREEZE if layout is not None else None
    with tempfile.TemporaryDirectory(prefix=".compilation-", dir=output) as directory:
        work = Path(directory)
        import giveaway_outro
        # During the giveaway the end card asks for the follow: the follow banner and its voice are left out.
        giveaway = layout is not None and getattr(layout, "fonts_dir", None) and giveaway_outro.active()
        top = layout.banner_top() if layout is not None and hasattr(layout, "banner_top") and not giveaway else None
        segments, elapsed = [], 0.0
        for index, item in enumerate(items, 1):
            job_checkpoint()
            report(label, f"Clip {index}/{len(items)} · {item['clip'].get('player', '')} · {item['title']}")
            # The follow banner, BANNER_AT seconds into the video, over whichever clips it spans.
            banner = (BANNER, BANNER_AT - elapsed, top) if top is not None and BANNER.is_file() else None
            segment, duration = render_segment(ffmpeg, ffprobe, item, index, len(items), work, layout, freeze, banner)
            segments.append(segment)
            elapsed += duration
        if giveaway:
            # The giveaway's end card, after the last clip, in the platform's layout.
            job_checkpoint()
            report(label, "Fin giveaway…")
            segment, duration = giveaway_outro.render_outro(ffmpeg, ffprobe, layout, work)
            segments.append(segment)
            elapsed += duration
        report(label, "Assemblage des clips…")
        playlist = work / "segments.txt"
        playlist.write_text("".join(f"file '{segment.name}'\n" for segment in segments), encoding="utf-8")
        result = work / "compilation.mp4"
        # The banner's "Follow me", mixed once over the joined audio: it may run across a cut.
        voice_at = BANNER_AT + VOICE_AT
        if top is not None and BANNER.is_file() and VOICE.is_file() and voice_at < elapsed:
            audio = ["-i", str(VOICE), "-filter_complex",
                     f"[1:a]aresample=48000,aformat=channel_layouts=stereo,volume={VOICE_VOLUME},"
                     f"adelay={round(voice_at * 1000)}:all=1[voice];"
                     "[0:a][voice]amix=inputs=2:duration=first:normalize=0[a]",
                     "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k"]
        else:
            audio = ["-c", "copy"]
        run([ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0",
             "-i", playlist.name, *audio, "-movflags", "+faststart", result.name],
            capture_output=True, encoding="utf-8", cwd=work)
        if not result.is_file() or not result.stat().st_size:
            raise ValueError(f"FFmpeg n’a pas assemblé la vidéo {label}.")
        shutil.move(result, target)
    return target


def segment_history(item):
    """The part of the clip a compilation item shows, so that the platform versions can render it again."""
    segment = item.get("segment") or {}
    part = segment.get("part", "clip")
    return {"part": part, **({"throw": segment["throw"]} if part == "throw" else {})}


def generate_compilation(output, items, report, description="", platforms=tuple(VERSION_LABELS)):
    """A new compilation in its own folder: one video per platform layout, or the default video when platforms is
    empty. Returns the first video made."""
    if not 1 <= len(items) <= MAX_CLIPS:
        raise ValueError(f"Choisis entre 1 et {MAX_CLIPS} clips.")
    ffmpeg, ffprobe = ffmpeg_tools()
    folder = output / COMPILATION_FOLDER
    folder.mkdir(exist_ok=True)
    base = compilation_target(folder, compilation_name(items))
    try:
        if platforms:
            from clip_details import fill_details
            from platform_layouts import platform_layouts
            # Older clips lack the team, the side and the held keys the platform titles and the freeze use.
            fill_details(output, items, report)
            videos = assemble_versions(output, ffmpeg, ffprobe, items, report, base, platform_layouts(ffmpeg, platforms))
        else:
            videos = [assemble(output, ffmpeg, ffprobe, items, report, base)]
    except BaseException:
        # A stopped or failed compilation leaves no half-filled folder behind.
        if not any(base.parent.iterdir()):
            base.parent.rmdir()
        raise
    target = videos[0]
    if description:
        # Same name as the video, ready to paste on TikTok, Instagram or YouTube.
        base.with_suffix(".txt").write_text(description.strip() + "\n", encoding="utf-8")
    try:
        duration = round(probe(ffprobe, target)[0], 2)
    except (ValueError, OSError, subprocess.SubprocessError, json.JSONDecodeError):
        duration = None
    write_meta(target, {
        "version": META_VERSION, "createdAt": datetime.now().astimezone().isoformat(timespec="seconds"),
        "duration": duration, "clipCount": len(items), "description": description.strip(), "links": {},
        "clips": [{**item.get("reference", {}), **segment_history(item), "title": item["title"], "map": item["map"],
                   "kind": item["clip"].get("kind"), "player": item["clip"].get("player"),
                   "team": item["clip"].get("team"), "povs": len(clip_povs(item["clip"]))} for item in items],
    })
    report("Compilation terminée", target.name)
    return target
