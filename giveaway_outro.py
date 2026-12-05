"""The giveaway's end card: the prize inspected in game, between titles, played after a compilation's last clip.

The inspect was filmed in CS2 (screen capture, HUD hidden) and lives in .local/giveaway/inspect.mp4. Each platform
version gets the card in its own layout: the game frame shows the weapon (cropped around it, not around the
crosshair), the band and the callout above the frame say what is won, the lines under it say how to enter. It is
rendered like a clip (1080 × 1920, 60 fps, the same codecs), so that it joins the clips without re-encoding them.

Run this file to render a preview of the card for each platform into exports/giveaways/.
"""
import argparse
import math
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from compilation_titles import CENTER, HEIGHT, WIDTH, Script, ass_alpha, ass_color, box, node, out_cubic, prog
from utility_video import ROOT

GIVEAWAY = {
    "video": ROOT / ".local" / "giveaway" / "inspect.mp4",
    # The part of the recording that shows one whole inspect, in seconds, then how long its last frame holds.
    "start": 0.1, "end": 5.8, "hold": 0.7,
    # The voice over (the recorded .mp3), from voice_at seconds into the card; the game drops to game_under while it speaks.
    "voice": ROOT / ".local" / "giveaway" / "voice.mp3", "voice_at": 0.15, "voice_volume": 0.6, "game_under": 0.35,
    # Compilations rendered inside this window end with the card (local time).
    "from": datetime(2026, 11, 30), "until": datetime(2026, 12, 30, 23, 59, 59),
    "band": "CHRISTMAS GIVEAWAY", "callout": "WIN THIS DEAGLE",
    "steps": "FOLLOW · LIKE · COMMENT", "details": "DESERT EAGLE | STARCADE · DRAW DEC 31 · RULES IN BIO",
}
# Where the weapon sits in the recording, as fractions of its width and height, and how much of the recording's
# height the frame shows around it: CS2 holds the weapon on the right, low.
WEAPON = {"x": 0.73, "y": 0.58, "height": 0.86}
ACCENT, WHITE, LIGHT = "#f7df88", "#ffffff", "#d9dbe1"
FLAME, FLAME_CORE = "#ff8a3d", "#ffd23f"
FPS, FADE_SECONDS = 60, 0.25
# The lines under the frame stay clear of TikTok's buttons on the right.
LINE_LIMIT = 900
# Space between the bottom of the game frame and the step tiles.
FRAME_GAP = 36
PREVIEWS = ROOT / "exports" / "giveaways"


def active(now=None):
    """Whether a compilation rendered now ends with the card: inside the giveaway's window, or always with the
    environment variable GIVEAWAY_OUTRO=1 (=0: never)."""
    if not GIVEAWAY["video"].is_file():
        return False
    forced = os.environ.get("GIVEAWAY_OUTRO")
    if forced in ("0", "1"):
        return forced == "1"
    now = now or datetime.now()
    return GIVEAWAY["from"] <= now <= GIVEAWAY["until"]


def probe_size(ffprobe, video):
    out = subprocess.run([str(ffprobe), "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height", "-of", "csv=p=0", str(video)], capture_output=True, text=True)
    width, height = (int(value) for value in out.stdout.strip().split(","))
    return width, height


def weapon_crop(source_w, source_h, frame_w, frame_h):
    """The window of the recording that fills the game frame: the frame's shape, around the weapon."""
    window_h = min(source_h, WEAPON["height"] * source_h)
    window_w = min(source_w, window_h * frame_w / frame_h)
    window_h = window_w * frame_h / frame_w
    x = min(max(WEAPON["x"] * source_w - window_w / 2, 0), source_w - window_w)
    y = min(max(WEAPON["y"] * source_h - window_h / 2, 0), source_h - window_h)
    return f"crop={window_w:.0f}:{window_h:.0f}:{x:.0f}:{y:.0f},scale={frame_w}:{frame_h}:flags=lanczos,setsar=1"


# A flame drawn in 20 × 28 units: its outer shape, and a lighter core.
FLAME_OUTER = [("m", 10, 0), ("b", 12, 6, 20, 10, 20, 18), ("b", 20, 24, 15, 28, 10, 28), ("b", 5, 28, 0, 24, 0, 18),
               ("b", 0, 13, 3, 10, 5, 7), ("b", 5, 11, 7, 13, 9, 13), ("b", 7, 9, 7, 4, 10, 0)]
FLAME_INNER = [("m", 10, 12), ("b", 11, 16, 15, 18, 15, 22), ("b", 15, 25, 13, 27, 10, 27),
               ("b", 7, 27, 5, 25, 5, 22), ("b", 5, 19, 8, 17, 10, 12)]
# The post's look: its dark ground, and the skin's violet and teal in the glow behind the frame.
GROUND, VIOLET, TEAL = (11, 13, 18), (103, 82, 255), (47, 214, 214)
# The step tiles: white, their fill at 8 % and their line at 18 %, as on the post.
TILE_FILL, TILE_LINE = 0.08, 0.18


def shape(points, x, y, scale):
    return " ".join(f"{command} " + " ".join(f"{(x if i % 2 == 0 else y) + value * scale:.1f}"
                                             for i, value in enumerate(values)) for command, *values in points)


def snowflake(x, y, radius, width):
    """Three bars crossing at (x, y), as one drawing."""
    parts = []
    for angle in (90, 30, -30):
        a = math.radians(angle)
        dx, dy = math.cos(a) * radius, -math.sin(a) * radius
        nx, ny = -math.sin(a) * width / 2, -math.cos(a) * width / 2
        corners = [(x - dx + nx, y - dy + ny), (x + dx + nx, y + dy + ny), (x + dx - nx, y + dy - ny),
                   (x - dx - nx, y - dy - ny)]
        parts.append("m {:.1f} {:.1f} ".format(*corners[0])
                     + " ".join("l {:.1f} {:.1f}".format(*corner) for corner in corners[1:]))
    return " ".join(parts)


def rise(start, length=0.35, lift=18):
    """Opacity and downward offset, in time, of an element that fades in while it rises into place."""
    def at(t):
        p = out_cubic(prog(t, start, length))
        return p, lift * (1 - p)
    return at


def card_script(layout, duration):
    """The card's titles, in the post's look: the yellow band between two snowflakes and the big callout above the
    frame; under it, the three steps as numbered tiles, then the prize and the draw date."""
    profile = layout.profile
    script = Script(duration, FPS)

    def place(font, text, size, y, x=CENTER, align="center", spacing=0):
        return layout._at(font, text, size, x, y, align, spacing)

    def shrunk(font, text, size, y, limit, spacing=0):
        spec = place(font, text, size, y, spacing=spacing)
        if (width := layout.width(spec, text)) > limit:
            spec = place(font, text, size * limit / width, y, spacing=spacing)
        return spec

    def line(spec, body, color, start, layer=1):
        motion = rise(start)

        def draw(t):
            opacity, dy = motion(t)
            return node(spec["x"], spec["y"] + dy, body, size=spec["size"], color=color, an=spec["an"],
                        spacing=spec["spacing"], font=spec["font"], opacity=opacity)
        script.add(layer, draw)

    def drawing(commands, color, start, layer=2):
        motion = rise(start)

        def draw(t):
            opacity, dy = motion(t)
            if opacity <= 0.004:
                return None
            return ("{\\an7\\pos(0," + f"{dy:.1f}" + ")\\p1\\bord0\\shad0\\1c" + ass_color(color) + "\\alpha"
                    + ass_alpha(opacity) + "}" + commands)
        script.add(layer, draw)

    def tile(x, y, w, h, start):
        motion = rise(start)

        def draw(t):
            opacity, dy = motion(t)
            if opacity <= 0.004:
                return None
            return box(x, y + dy, w, h, h * 0.26, fill=WHITE, stroke_width=2, opacity=TILE_LINE * opacity,
                       fill_opacity=TILE_FILL / TILE_LINE)
        script.add(0, draw)

    # The band: CHRISTMAS GIVEAWAY in the accent, spaced out, a snowflake on each side.
    band_y = profile["band"]["y"]
    band = shrunk("big", GIVEAWAY["band"], profile["band"]["size"] * 1.05, band_y, 760, 6)
    width = layout.width(band, GIVEAWAY["band"])
    line(band, GIVEAWAY["band"], ACCENT, 0.1)
    flake = band["size"] * 0.36
    for side in (-1, 1):
        drawing(snowflake(CENTER + side * (width / 2 + flake + 22), band_y, flake, max(3.0, flake * 0.16)),
                ACCENT, 0.1)

    # The callout: bigger than a clip's, as the condensed face leaves room for it.
    callout = shrunk("big", GIVEAWAY["callout"], profile["callout"]["size"] * 1.3, profile["callout"]["y"],
                     profile["callout"].get("max", 960))
    line(callout, GIVEAWAY["callout"], WHITE, 0.2)

    # The steps: three tiles in a row under the frame, a yellow number and a white word; the comment's flame stands
    # between quotes, the way it is to be typed.
    words = GIVEAWAY["steps"].split(" · ")
    size, pad_x, inner, gap, tile_h = 50, 30, 14, 16, 86
    row_y = layout.frame_bottom + FRAME_GAP + tile_h / 2

    def measure(size, pad_x, inner):
        tiles = []
        for number, word in enumerate(words, 1):
            label = place("big", str(number), size, row_y, align="left")
            text = place("big", word, size, row_y, align="left")
            w = pad_x + layout.width(label, str(number)) + inner + layout.width(text, word) + pad_x
            flame = None
            if word == "COMMENT":
                quote = layout.width(text, '"')
                flame = {"scale": text["size"] * 0.5 / 28, "quote": quote, "space": text["size"] * 0.06}
                w += inner + 2 * quote + 2 * flame["space"] + 20 * flame["scale"]
            tiles.append({"label": label, "text": text, "w": w, "flame": flame, "word": word, "number": str(number)})
        return tiles

    tiles = measure(size, pad_x, inner)
    total = sum(item["w"] for item in tiles) + gap * (len(tiles) - 1)
    if total > LINE_LIMIT:
        shrink = LINE_LIMIT / total
        size, pad_x, inner, gap, tile_h = (value * shrink for value in (size, pad_x, inner, gap, tile_h))
        row_y = layout.frame_bottom + FRAME_GAP + tile_h / 2
        tiles = measure(size, pad_x, inner)
        total = sum(item["w"] for item in tiles) + gap * (len(tiles) - 1)
    x = CENTER - total / 2
    for index, item in enumerate(tiles):
        start = 0.4 + 0.12 * index
        tile(x + item["w"] / 2, row_y, item["w"], tile_h, start)
        left = x + pad_x
        line({**item["label"], "x": left}, item["number"], ACCENT, start)
        left += layout.width(item["label"], item["number"]) + inner
        line({**item["text"], "x": left}, item["word"], WHITE, start)
        if flame := item["flame"]:
            left += layout.width(item["text"], item["word"]) + inner
            line({**item["text"], "x": left}, '"', WHITE, start)
            left += flame["quote"] + flame["space"]
            scale = flame["scale"]
            flame_y = row_y - 14 * scale
            drawing(shape(FLAME_OUTER, left, flame_y, scale), FLAME, start)
            drawing(shape(FLAME_INNER, left, flame_y, scale), FLAME_CORE, start, layer=3)
            left += 20 * scale + flame["space"]
            line({**item["text"], "x": left}, '"', WHITE, start)
        x += item["w"] + gap

    # The prize and the draw date, the date in the accent.
    head, date, tail = "DESERT EAGLE | STARCADE  ·  DRAW ", "DEC 31", "  ·  RULES IN BIO"
    plain_text = head + date + tail
    details = shrunk("small", plain_text, 34, row_y + tile_h / 2 + 42, LINE_LIMIT, 2)
    body = head + "{\\1c" + ass_color(ACCENT) + "}" + date + "{\\1c" + ass_color(LIGHT) + "}" + tail
    line(details, body, LIGHT, 0.8)
    return script.text()


def backdrop(ffmpeg, work, frame_top, frame_h):
    """The post's ground, as one still: dark, with a violet glow behind the frame that fades through teal."""
    cy = frame_top + frame_h / 2
    distance = f"hypot((X-{CENTER})/760\\,(Y-{cy:.0f})/980)"
    violet = f"0.62*pow(max(0\\,1-{distance})\\,2)"
    teal = f"0.22*exp(-pow(({distance}-0.62)/0.22\\,2))"

    def channel(index):
        ground, glow, ring = GROUND[index], VIOLET[index], TEAL[index]
        return f"{ground}+({glow}-{ground})*{violet}+({ring}-{ground})*{teal}"

    path = work / "backdrop.png"
    result = subprocess.run(
        [str(ffmpeg), "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
         f"color=c=black:s={WIDTH}x{HEIGHT}:d=1,format=rgb24",
         "-vf", f"geq=r='{channel(0)}':g='{channel(1)}':b='{channel(2)}'", "-frames:v", "1", path.name],
        capture_output=True, encoding="utf-8", cwd=work)
    if result.returncode or not path.is_file():
        raise ValueError(f"FFmpeg n’a pas dessiné le fond de la fin giveaway : {result.stderr.strip()[-300:]}")
    return path


def render_outro(ffmpeg, ffprobe, layout, work, voice=None):
    """The card for one platform layout, as a segment in work, with the voice over when there is one (voice, else
    GIVEAWAY["voice"]). Returns (segment, duration)."""
    source = GIVEAWAY["video"]
    played = GIVEAWAY["end"] - GIVEAWAY["start"]
    duration = played + GIVEAWAY["hold"]
    # Absolute: FFmpeg runs from the work folder.
    voice = (Path(voice) if voice else GIVEAWAY["voice"]).resolve()
    frame_w, frame_h = WIDTH, layout.frame_bottom - layout.frame_top
    crop = weapon_crop(*probe_size(ffprobe, source), frame_w, frame_h)
    (work / "giveaway.ass").write_text(card_script(layout, duration), encoding="utf-8")
    fonts = work / "fonts"
    if not fonts.is_dir():
        fonts.mkdir()
        for file in Path(layout.fonts_dir).glob("*.[ot]tf"):
            shutil.copyfile(file, fonts / file.name)
    fade_out = duration - FADE_SECONDS
    backdrop(ffmpeg, work, layout.frame_top, frame_h)
    game = f"[0:a]aresample=48000,aformat=channel_layouts=stereo,apad=whole_dur={duration:.3f}"
    inputs = ["-ss", f"{GIVEAWAY['start']:.3f}", "-t", f"{played:.3f}", "-i", str(source),
              "-loop", "1", "-framerate", str(FPS), "-i", "backdrop.png"]
    graph = [
        f"[1:v]fps={FPS},format=yuv420p[back]",
        # The inspect, then its last frame held while the voice ends.
        f"[0:v]fps={FPS},{crop},tpad=stop_mode=clone:stop_duration={GIVEAWAY['hold']:.3f}[front]",
        f"[back][front]overlay=0:{layout.frame_top}:shortest=1,ass=giveaway.ass:fontsdir=fonts,"
        f"fade=t=in:st=0:d={FADE_SECONDS},fade=t=out:st={fade_out:.3f}:d={FADE_SECONDS},format=yuv420p[v]",
    ]
    if voice.is_file():
        # The game goes down under the voice: a fixed level, as the voice runs through almost the whole card.
        inputs += ["-i", str(voice)]
        at = round(GIVEAWAY["voice_at"] * 1000)
        graph += [f"{game},volume={GIVEAWAY['game_under']}[game]",
                  f"[2:a]aresample=48000,aformat=channel_layouts=stereo,volume={GIVEAWAY['voice_volume']},"
                  f"adelay={at}:all=1[voice]",
                  "[game][voice]amix=inputs=2:duration=first:normalize=0,"
                  f"afade=t=in:st=0:d={FADE_SECONDS},afade=t=out:st={fade_out:.3f}:d={FADE_SECONDS}[a]"]
    else:
        graph.append(f"{game},afade=t=in:st=0:d={FADE_SECONDS},afade=t=out:st={fade_out:.3f}:d={FADE_SECONDS}[a]")
    segment = work / f"giveaway-{layout.name}.mp4"
    result = subprocess.run(
        [str(ffmpeg), "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *inputs,
         "-filter_complex", ";".join(graph), "-map", "[v]", "-map", "[a]",
         "-t", f"{duration:.3f}", "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-r", str(FPS),
         "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", segment.name],
        capture_output=True, encoding="utf-8", cwd=work)
    if result.returncode or not segment.is_file():
        raise ValueError(f"FFmpeg n’a pas livré la fin giveaway {layout.label} : {result.stderr.strip()[-400:]}")
    return segment, duration


def main():
    from compilation_video import ffmpeg_tools
    from platform_layouts import PLATFORMS, platform_layouts

    parser = argparse.ArgumentParser(description="Aperçu de la fin de vidéo giveaway, pour chaque plateforme.")
    parser.add_argument("--platforms", nargs="+", choices=PLATFORMS, default=list(PLATFORMS))
    parser.add_argument("--voice", type=Path, help="une autre voix off que .local/giveaway/voice.mp3, pour la comparer")
    parser.add_argument("--suffix", default="", help="ajouté au nom des aperçus, ex. « prise 2 »")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    if not GIVEAWAY["video"].is_file():
        sys.exit(f"Inspection introuvable : {GIVEAWAY['video']}")
    ffmpeg, ffprobe = ffmpeg_tools()
    PREVIEWS.mkdir(parents=True, exist_ok=True)
    for layout in platform_layouts(ffmpeg, args.platforms):
        work = PREVIEWS / f".outro-{layout.name}"
        work.mkdir(exist_ok=True)
        segment, _ = render_outro(ffmpeg, ffprobe, layout, work, args.voice)
        target = PREVIEWS / f"giveaway outro {layout.label}{' ' + args.suffix if args.suffix else ''}.mp4"
        shutil.move(segment, target)
        shutil.rmtree(work)
        print(f"{layout.label} → {target}")
    print("Fin giveaway " + ("active" if active() else "inactive") + " pour les compilations rendues maintenant "
          f"(du {GIVEAWAY['from']:%d/%m} au {GIVEAWAY['until']:%d/%m}).")


if __name__ == "__main__":
    main()
