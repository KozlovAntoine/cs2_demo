"""The follow banner, laid over the platform compilations on the bottom of the game frame.

The account's flash is thrown in spinning and pops in a white flash inside the banner; the banner holds the handle,
a line and a follow button that gets clicked, then closes on its middle. 5 s.

It is drawn once by libass into a transparent video, BANNER, that every compilation lays over its frames: run this
file to draw it again after changing it.
"""
import math
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from functools import lru_cache
from pathlib import Path

from compilation_titles import (BEZIER, DARK, GREY, HEIGHT, WHITE, WIDTH, Script, box, decoded, mix, node, out_cubic,
                                prog, pulse, shape, typed)

BRANDING = Path(__file__).resolve().parent / "docs" / "branding"
LOGO = BRANDING / "flash-logo.svg"
BANNER = BRANDING / "follow-banner.mov"
# The banner's strip: the whole width, and tall enough for the button's ripple; its middle is the banner's.
STRIP_HEIGHT = 200
# One colour for every compilation: the flash's.
ACCENT = "#f7df88"
HANDLE, LINE, BUTTON, BUTTON_DONE = "@mbablyat_cs", "MORE PRO LINEUPS", "FOLLOW", "FOLLOWING"
# In seconds from the banner's start: the flash lands and pops, the button is clicked, the banner closes.
POP, CLICK, LEAVE, DURATION = 0.38, 2.0, 4.7, 5.0
# A CS2 agent's "Follow me" (balkan_epic/request_follow_me_04), a little before the click, quieter than the game.
VOICE = BRANDING / "follow-voice.wav"
VOICE_AT, VOICE_VOLUME = CLICK - 0.4, 0.22
# Line widths of the logo on screen, in pixels: its silhouette, then the lines and holes inside it.
CONTOUR_PX, DETAIL_PX = 5.0, 2.6
# Turns made by the flash on its way in, in degrees.
SPIN = -420
SVG = "{http://www.w3.org/2000/svg}"
TOKENS = re.compile(r"[MLHVCZmlhvcz]|-?(?:\d+\.?\d*|\.\d+)(?:[eE]-?\d+)?")


def path_contours(d):
    """An absolute SVG path as contours: (start point, [("l", x, y) or ("b", x1, y1, x2, y2, x, y)]). A move to
    the point where the previous piece ends carries on the same contour."""
    tokens, index, command = TOKENS.findall(d), 0, None
    contours, current, start = [], None, None

    def number():
        nonlocal index
        index += 1
        return float(tokens[index - 1])

    while index < len(tokens):
        if tokens[index].isalpha():
            command = tokens[index]
            index += 1
        if command == "M":
            point = (number(), number())
            if current is None or math.dist(point, current) > 0.01:
                contours.append((point, []))
            current = start = point
            command = "L"
        elif command in ("L", "H", "V"):
            x = number() if command != "V" else current[0]
            y = number() if command != "H" else current[1]
            contours[-1][1].append(("l", x, y))
            current = (x, y)
        elif command == "C":
            values = [number() for _ in range(6)]
            contours[-1][1].append(("b", *values))
            current = (values[4], values[5])
        elif command in ("Z", "z"):
            if current != start:
                contours[-1][1].append(("l", *start))
            current, command = start, None
        else:
            raise ValueError(f"Commande de tracé non prise en charge dans le logo : {command}")
    return contours


def ellipse_contour(cx, cy, rx, ry, angle):
    """An ellipse as four curves, turned by angle degrees around its centre."""
    k, a = BEZIER, math.radians(angle)

    def turn(x, y):
        return (cx + x * math.cos(a) - y * math.sin(a), cy + x * math.sin(a) + y * math.cos(a))

    quarters = [((rx, k * ry), (k * rx, ry), (0, ry)), ((-k * rx, ry), (-rx, k * ry), (-rx, 0)),
                ((-rx, -k * ry), (-k * rx, -ry), (0, -ry)), ((k * rx, -ry), (rx, -k * ry), (rx, 0))]
    return (turn(rx, 0), [("b", *turn(*one), *turn(*two), *turn(*end)) for one, two, end in quarters])


@lru_cache(maxsize=1)
def logo_parts(path=LOGO):
    """The logo's {"contour", "details"} contours and its (width, height), read from the Figma drawing."""
    root = ET.parse(path).getroot()
    _, _, width, height = (float(value) for value in root.get("viewBox").split())
    parts = {"contour": [], "details": []}
    for element in root.iter():
        tag = element.tag.replace(SVG, "")
        if tag == "path" and element.get("id") in parts:
            parts[element.get("id")] += path_contours(element.get("d"))
        elif tag in ("ellipse", "circle"):
            radius = element.get("r")
            rx, ry = float(element.get("rx", radius)), float(element.get("ry", radius))
            turned = re.search(r"rotate\(\s*(-?[\d.]+)", element.get("transform") or "")
            parts["details"].append(ellipse_contour(float(element.get("cx")), float(element.get("cy")), rx, ry,
                                                    float(turned.group(1)) if turned else 0.0))
    if not parts["contour"]:
        raise ValueError(f"Le logo {path.name} n’a pas de contour.")
    return {name: tuple(contours) for name, contours in parts.items()}, (width, height)


def line_drawing(contours, place):
    """Each contour drawn forward then back along itself: a shape with no inside, so that its border alone draws
    the line, open or closed. place maps a logo point to the screen."""
    commands = []
    for start, pieces in contours:
        forward, back, current = [], [], start
        for piece in pieces:
            if piece[0] == "l":
                forward.append(("l", piece[1], piece[2]))
                back.append(("l", *current))
                current = (piece[1], piece[2])
            else:
                _, x1, y1, x2, y2, x, y = piece
                forward.append(("b", x1, y1, x2, y2, x, y))
                back.append(("b", x2, y2, x1, y1, *current))
                current = (x, y)
        for command, *values in [("m", *start), *forward, *reversed(back)]:
            points = [place(values[i], values[i + 1]) for i in range(0, len(values), 2)]
            commands.append(command + " " + " ".join(f"{x:.1f} {y:.1f}" for x, y in points))
    return " ".join(commands)


def intersect(first, second):
    if first is None or second is None:
        return None
    clip = (max(first[0], second[0]), max(first[1], second[1]), min(first[2], second[2]), min(first[3], second[3]))
    return clip if clip[0] < clip[2] and clip[1] < clip[3] else None


def add_follow(script, spec, start, color, shown):
    """The banner on the script from start, in the layout's follow spec, accented with the clip's colour. shown
    gives the titles' opacity, so that the banner goes off with them."""
    parts, (logo_w, logo_h) = logo_parts()
    left, right, top, bottom = spec["left"], spec["right"], spec["top"], spec["bottom"]
    middle, y = (left + right) / 2, (top + bottom) / 2
    logo = spec["logo"]
    scale = logo["h"] / logo_h

    def window(t):
        """What can be seen of the banner: the whole screen, then a window that closes on its middle."""
        s = t - start
        if s < 0 or s >= DURATION:
            return None
        half = (WIDTH / 2 + 200) * (1 - out_cubic(prog(s, LEAVE, DURATION - LEAVE)))
        return (middle - half, 0, middle + half, HEIGHT) if half > 1 else None

    def logo_layer(name, width):
        def draw(t):
            s, clip = t - start, window(t)
            if clip is None:
                return None
            p = out_cubic(prog(s, 0, POP))
            # It flies in from off the left edge, spinning, then swells a little as it pops.
            x = -logo_w * scale + (logo["x"] + logo_w * scale) * p
            size = scale * (1 + 0.18 * pulse(s, POP, 0.06, 0.0, 0.3))
            angle = math.radians(SPIN * (1 - p))

            def place(px, py):
                dx, dy = (px - logo_w / 2) * size, (py - logo_h / 2) * size
                return (x + dx * math.cos(angle) - dy * math.sin(angle), y + dx * math.sin(angle) + dy * math.cos(angle))
            return shape(line_drawing(parts[name], place), fill=WHITE, stroke=WHITE, stroke_width=round(width / 2, 2),
                         fill_opacity=0.0, opacity=shown(t), clip=clip)
        return draw

    def panel(t):
        clip = window(t)
        if clip is None or t - start < POP:
            return None
        return box(middle, y, right - left, bottom - top, 12, fill=DARK, stroke=color, stroke_width=3,
                   opacity=shown(t), fill_opacity=0.9, clip=clip)

    def burst(t):
        """The pop: the banner turns white, fully for a few frames like a flash going off, then fades in."""
        s, clip = t - start, window(t)
        if clip is None or not POP <= s < POP + 0.5:
            return None
        fade = out_cubic(prog(s, POP + 0.07, 0.43))
        return box(middle, y, right - left, bottom - top, 12, fill=WHITE, fill_opacity=1.0,
                   opacity=(1 - fade) * shown(t), clip=clip)

    handle, line = spec["handle"], spec["line"]

    def handle_text(t):
        clip = window(t)
        if clip is None:
            return None
        return node(handle["x"], handle["y"], decoded(HANDLE, t, start + POP + 0.07, shown(t), color), size=handle["size"],
                    an=handle["an"], font=handle["font"], spacing=handle["spacing"], clip=clip)

    def line_text(t):
        clip = window(t)
        if clip is None:
            return None
        return node(line["x"], line["y"], typed(LINE, t, start + 0.7, shown(t), 0.02, False, 4), size=line["size"],
                    an=line["an"], font=line["font"], spacing=line["spacing"], color=GREY, clip=clip)

    button = spec["button"]
    bx, by, bw, bh = button["x"], button["y"], button["w"], button["h"]

    def pressed(t):
        return pulse(t - start, CLICK, 0.05, 0.04, 0.16)

    def button_clip(t):
        p = out_cubic(prog(t - start, 0.6, 0.25))
        return intersect(window(t), (bx - bw / 2 - 4, 0, bx - bw / 2 - 4 + (bw + 8) * p, HEIGHT)) if p > 0 else None

    def button_box(t):
        clip = button_clip(t)
        if clip is None:
            return None
        squeeze = 1 - 0.07 * pressed(t)
        done = t - start >= CLICK + 0.05
        fill = DARK if done else mix(color, WHITE, pressed(t))
        return box(bx, by, bw * squeeze, bh * squeeze, 10, fill=fill, stroke=color, stroke_width=3, opacity=shown(t),
                   fill_opacity=0.9 if done else 1.0, clip=clip)

    def button_label(t):
        clip = button_clip(t)
        if clip is None:
            return None
        if t - start >= CLICK + 0.05:
            place = button["done"]
            return node(place["x"], place["y"], BUTTON_DONE, size=place["size"], an=5, font=place["font"],
                        spacing=place["spacing"], color=color, opacity=shown(t), clip=clip)
        place = button["label"]
        return node(place["x"], place["y"], typed(BUTTON, t, start + 0.7, shown(t), 0.03, False), size=place["size"],
                    an=5, font=place["font"], spacing=place["spacing"], color=DARK, clip=clip)

    def button_ripple(t):
        s, clip = t - start, window(t)
        if clip is None or not CLICK <= s < CLICK + 0.4:
            return None
        q = out_cubic(prog(s, CLICK, 0.4))
        grow = 50 * q
        return box(bx, by, bw + 2 * grow, bh + 2 * grow, 10 + grow, fill=color, stroke=color,
                   stroke_width=round(4 * (1 - q) + 0.5, 1), fill_opacity=0.0, opacity=0.8 * (1 - q) * shown(t), clip=clip)

    begin = max(0.0, start)
    script.add(6, panel, begin)
    script.add(7, logo_layer("details", DETAIL_PX), begin)
    script.add(7, logo_layer("contour", CONTOUR_PX), begin)
    script.add(7, button_box, begin)
    script.add(8, handle_text, begin)
    script.add(8, line_text, begin)
    script.add(8, button_label, begin)
    script.add(8, button_ripple, begin)
    script.add(9, burst, begin)


def render_banner(ffmpeg, target=BANNER):
    """Draws the banner once into a transparent video (QuickTime Animation, lossless): the strip of the screen it
    covers, from its first frame to its last. Drawn where it sits on TikTok and cropped; every platform lays the same
    strip at its own height."""
    from compilation_video import FPS
    from platform_layouts import FONTS_DIR, PlatformLayout

    spec = PlatformLayout("tiktok", ffmpeg).follow()
    top = round((spec["top"] + spec["bottom"]) / 2 - STRIP_HEIGHT / 2)
    script = Script(DURATION, FPS)
    add_follow(script, spec, 0.0, ACCENT, lambda t: 1.0)
    with tempfile.TemporaryDirectory(prefix="follow-banner-") as directory:
        work = Path(directory)
        (work / "banner.ass").write_text(script.text(), encoding="utf-8")
        (work / "fonts").mkdir()
        for file in FONTS_DIR.glob("*.[ot]tf"):
            shutil.copyfile(file, work / "fonts" / file.name)
        # Drawn over black and over white: a pixel of colour c and opacity a reads c·a on black and c·a + 255·(1 - a)
        # on white, so the difference gives a and the black one then gives c. (The ass filter's own alpha mode
        # squares the opacity of half-transparent pieces.)
        screen = f"s={WIDTH}x{HEIGHT}:r={FPS}:d={DURATION}"
        drawn = f"ass=banner.ass:fontsdir=fonts,crop={WIDTH}:{STRIP_HEIGHT}:0:{top},format=gbrp"
        graph = (f"[0:v]{drawn},split[black][on_black];[1:v]{drawn}[white];"
                 "[white][black]blend=all_mode=difference,negate,split[opacity][alpha_rgb];"
                 "[on_black][opacity]blend=all_mode=divide[colour];[alpha_rgb]extractplanes=g[alpha];"
                 "[colour][alpha]alphamerge,format=argb[banner]")
        subprocess.run([str(ffmpeg), "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
                        "-f", "lavfi", "-i", f"color=c=black:{screen}", "-f", "lavfi", "-i", f"color=c=white:{screen}",
                        "-filter_complex", graph, "-map", "[banner]", "-c:v", "qtrle", "banner.mov"],
                       cwd=work, check=True, capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        Path(target).parent.mkdir(parents=True, exist_ok=True)
        shutil.move(work / "banner.mov", target)
    return Path(target)


def banner_file(ffmpeg):
    """The banner's video, drawn first when it is missing."""
    return BANNER if BANNER.is_file() else render_banner(ffmpeg)


if __name__ == "__main__":
    from compilation_video import ffmpeg_tools

    print(render_banner(ffmpeg_tools()[0]))
