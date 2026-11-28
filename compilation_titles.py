"""Animated HUD titles for compilation clips, drawn by FFmpeg's libass as ASS subtitles.

Each element is a function of time, sampled at every frame. Frames that render the same text share one subtitle
event, so a still title costs one line and an animation can follow any curve.
"""
import random

WIDTH, HEIGHT = 1080, 1920
# The game fills more of the frame than its 16:9 width allows: it is cropped on the sides, and the bands shrink.
FRAME_HEIGHT = 1180
# The bottom band holds more lines than the top one.
FRAME_TOP = round((HEIGHT - FRAME_HEIGHT) * 0.42)
FRAME_BOTTOM = FRAME_TOP + FRAME_HEIGHT
CENTER = WIDTH // 2

FONT = "Consolas"
# Advance of every Consolas glyph, in em. A monospace font keeps typed and decoding lines from moving.
ADVANCE = 0.55
WHITE, DARK, GREY, RED, VEIL, EFFECT = "#ffffff", "#10161c", "#9aa3ae", "#b3261e", "#0c1013", "#ff8a7a"
GLYPHS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789#%/<>"
# A key stays lit at least this long, and two holds closer than the gap read as one.
KEY_MIN_SECONDS, KEY_GAP_SECONDS = 0.3, 0.1
HIDDEN = "{\\alpha&HFF&}"

# Titles hang off the game frame's edges, so they follow it whatever the band height.
HEAD_Y = FRAME_TOP - 90
BAND_Y = HEAD_Y - 100
BAR_Y = BAND_Y - 55
COUNTER_X, COUNTER_Y = WIDTH - 60, min(106, BAR_Y)
NAME_Y, TEAM_Y, HOWTO_Y = FRAME_BOTTOM + 75, FRAME_BOTTOM + 135, FRAME_BOTTOM + 195
KEYS_TOP, BADGE_Y, EFFECT_Y = FRAME_BOTTOM + 222, FRAME_BOTTOM + 78, FRAME_BOTTOM + 152


# Timing curves

def clamp(x, low=0.0, high=1.0):
    return max(low, min(high, x))


def prog(t, start, duration):
    return clamp((t - start) / duration)


def out_cubic(p):
    return 1 - (1 - p) ** 3


def out_expo(p):
    return 1.0 if p >= 1 else 1 - 2 ** (-10 * p)


def pulse(t, at, rise, hold, fall):
    """0 → 1 just before a moment, held, then back to 0. A missing moment never pulses."""
    if at is None or t < at - rise:
        return 0.0
    if t < at:
        return out_cubic(prog(t, at - rise, rise))
    if t < at + hold:
        return 1.0
    return 1 - out_cubic(prog(t, at + hold, fall))


# ASS drawing

def rgb(value):
    return tuple(int(value[i:i + 2], 16) for i in (1, 3, 5))


def mix(a, b, p):
    return "#" + "".join(f"{round(x + (y - x) * clamp(p)):02x}" for x, y in zip(rgb(a), rgb(b)))


def ass_color(value):
    r, g, b = rgb(value)
    return f"&H{b:02X}{g:02X}{r:02X}&"


def ass_alpha(opacity):
    return f"&H{round((1 - clamp(opacity)) * 255):02X}&"


def stamp(seconds):
    cs = max(0, int(seconds * 100 + 0.5))
    hours, cs = divmod(cs, 360000)
    minutes, cs = divmod(cs, 6000)
    secs, cs = divmod(cs, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{cs:02d}"


def plain(text):
    """Player names and callouts must not open override blocks or escapes."""
    return str(text).replace("\\", "＼").replace("{", "(").replace("}", ")")


def fit(text, largest, width):
    return max(28, min(largest, int(width / max(1, len(text) * ADVANCE))))


def rounded_rect(w, h, r):
    w, h, r = round(w), round(h), round(min(r, w / 2, h / 2))
    k = round(r * 0.4477)
    return (f"m {r} 0 l {w - r} 0 b {w - k} 0 {w} {k} {w} {r} l {w} {h - r} b {w} {h - k} {w - k} {h} {w - r} {h} "
            f"l {r} {h} b {k} {h} 0 {h - k} 0 {h - r} l 0 {r} b 0 {k} {k} 0 {r} 0")


def node(x, y, body, *, size=40, color=WHITE, opacity=1.0, an=5, spacing=0.0, clip=None, extra="", font=FONT):
    if body is None or opacity <= 0.004:
        return None
    size = round(size, 1) if isinstance(size, float) else size
    tags = (f"\\an{an}\\pos({x:.1f},{y:.1f})\\fn{font}\\fs{size}\\b700\\1c{ass_color(color)}"
            f"\\alpha{ass_alpha(opacity)}")
    if spacing:
        tags += f"\\fsp{spacing:.1f}"
    if clip:
        tags += "\\clip({:.0f},{:.0f},{:.0f},{:.0f})".format(*clip)
    return "{" + tags + extra + "}" + body


def box(x, y, w, h, r, *, fill, stroke=None, stroke_width=0, opacity=1.0, fill_opacity=0.92, clip=None):
    extra = (f"\\p1\\bord{stroke_width}\\shad0\\3c{ass_color(stroke or fill)}"
             f"\\1a{ass_alpha(opacity * fill_opacity)}\\3a{ass_alpha(opacity)}")
    return node(x, y, rounded_rect(w, h, r), color=fill, opacity=opacity, clip=clip, extra=extra)


def typed(text, t, start, opacity, rate=0.03, cursor=True, align=5):
    """A typewriter line. Every glyph is always there, untyped ones transparent, so the layout never moves.

    A centred line (align 5) keeps a hidden slot on each side so that the cursor never shifts it. A line aligned
    left (4) starts on its first letter; a line aligned right (6) ends on its last one and has no cursor.
    """
    if t < start:
        return None
    text = plain(text)
    shown = "{\\alpha" + ass_alpha(opacity) + "}"
    if align == 6:
        count = min(len(text), int((t - start) / rate))
        return shown + text[:count] + (HIDDEN + text[count:] if count < len(text) else "")
    count = min(len(text), int((t - start) / rate))
    done = start + len(text) * rate
    blink = cursor and (count < len(text) or (t < done + 0.75 and int((t - done) / 0.2) % 2 == 0))
    # Slots: a hidden lead glyph, the typed text, the cursor, the untyped rest and a trailing slot for the cursor.
    after = text[count + 1:] + "█" if count < len(text) else ""
    lead = "" if align == 4 else HIDDEN + "█"
    return lead + shown + text[:count] + (shown if blink else HIDDEN) + "█" + HIDDEN + after


def decoded(text, t, start, opacity, scrambled_color, step=0.045, settle=0.28):
    """Each letter flickers through random glyphs, then locks on its final value."""
    if t < start:
        return None
    text = plain(text)
    # Long callouts decode faster, so that every title is readable within about a second.
    step = min(step, 0.9 / max(1, len(text)))
    shown = "\\alpha" + ass_alpha(opacity)
    frame = int(t * 30)
    parts = []
    for index, char in enumerate(text):
        begin = start + step * index
        if char == " ":
            parts.append(" ")
        elif t < begin:
            parts.append(HIDDEN + char)
        elif t < begin + settle:
            glyph = random.Random(index * 7919 + frame).choice(GLYPHS)
            parts.append("{" + shown + "\\1c" + ass_color(scrambled_color) + "}" + glyph)
        else:
            parts.append("{" + shown + "\\1c" + ass_color(WHITE) + "}" + char)
    return "".join(parts)


class Script:
    def __init__(self, duration, fps):
        self.fps = fps
        self.frames = int(round(duration * fps))
        self.lines = []

    def add(self, layer, draw, start=0.0):
        """Sample draw(t) at every frame from start; frames that render the same text share one event."""
        current, since = None, 0
        for frame in range(max(0, int(start * self.fps)), self.frames + 1):
            text = draw(frame / self.fps) if frame < self.frames else None
            if text != current:
                if current is not None:
                    # Boundaries sit between two frames, so centisecond rounding never moves a change by a frame.
                    self.lines.append(f"Dialogue: {layer},{stamp((since - 0.5) / self.fps)},"
                                      f"{stamp((frame - 0.5) / self.fps)},Base,,0,0,0,,{current}")
                current, since = text, frame

    def text(self):
        return (f"[Script Info]\nScriptType: v4.00+\nPlayResX: {WIDTH}\nPlayResY: {HEIGHT}\nWrapStyle: 2\n"
                "ScaledBorderAndShadow: yes\n\n[V4+ Styles]\n"
                "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
                "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
                "MarginL, MarginR, MarginV, Encoding\n"
                f"Style: Base,{FONT},40,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,0,0,5,"
                "0,0,0,1\n\n[Events]\n"
                "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
                + "\n".join(self.lines) + "\n")


# The mouse that replaces the click labels: the "Blocs" design, three solid pieces split by a gap.
# Each button is exactly the part of the round top above the split, so it fills its whole zone when held.
MOUSE_HEIGHT = 84
MOUSE_WIDTH = round(MOUSE_HEIGHT * 0.7)
MOUSE_SPLIT, MOUSE_GAP, MOUSE_TINT = 0.42, 5, 0.26
CLICK_COLOR = "#ff9330"
# Pressing squeezes the mouse a little towards the hand; the click sends a ring out of the button.
MOUSE_SQUEEZE, RIPPLE_SECONDS = 0.04, 0.4
BEZIER = 0.5523


def capsule(x, y, w, h, top, bottom):
    """A box with a round top of radius top and bottom corners of radius bottom, as drawing points."""
    k = BEZIER
    return [("m", x, y + top), ("b", x, y + top - top * k, x + top - top * k, y, x + top, y), ("l", x + w - top, y),
            ("b", x + w - top + top * k, y, x + w, y + top - top * k, x + w, y + top), ("l", x + w, y + h - bottom),
            ("b", x + w, y + h - bottom + bottom * k, x + w - bottom + bottom * k, y + h, x + w - bottom, y + h),
            ("l", x + bottom, y + h),
            ("b", x + bottom - bottom * k, y + h, x, y + h - bottom + bottom * k, x, y + h - bottom),
            ("l", x, y + top)]


def mouse_parts(w=MOUSE_WIDTH, h=MOUSE_HEIGHT):
    """The mouse's pieces as drawing points, origin at its top-left: palm, left and right buttons, wheel."""
    split, gap, k, top = h * MOUSE_SPLIT, MOUSE_GAP, BEZIER, w / 2
    bottom, right = split - gap / 2, (w - gap) / 2
    left = [("m", 0, bottom), ("l", 0, top), ("b", 0, top - top * k, top - top * k, 0, top, 0), ("l", right, 0),
            ("l", right, bottom)]
    mirrored = [(command, *[w - value if index % 2 == 0 else value for index, value in enumerate(values)])
                for command, *values in left]
    return {"palm": capsule(0, split + gap / 2, w, h - split - gap / 2, 0, w * 0.42), "left": left,
            "right": mirrored, "wheel": capsule(w / 2 - 3, h * 0.1, 6, h * 0.2, 3, 3)}


def drawing(points, x, y, scale=1.0, origin=(0.0, 0.0)):
    """Drawing commands in screen pixels: the points scaled around origin, then moved to (x, y)."""
    ox, oy = origin
    return " ".join(f"{command} " + " ".join(
        f"{x + ox + (value - ox) * scale:.1f}" if index % 2 == 0 else f"{y + oy + (value - oy) * scale:.1f}"
        for index, value in enumerate(values)) for command, *values in points)


def shape(body, *, fill, opacity=1.0, clip=None, stroke=None, stroke_width=0, fill_opacity=1.0):
    """A drawing in screen pixels: positioned at the origin, so that every piece lines up whatever its size."""
    extra = (f"\\p1\\bord{stroke_width}\\shad0\\3c{ass_color(stroke or fill)}"
             f"\\1a{ass_alpha(opacity * fill_opacity)}\\3a{ass_alpha(opacity)}")
    return node(0, 0, body, color=fill, opacity=opacity, an=7, clip=clip, extra=extra)


def key_layout(keys, size=36, padding=26, height=72, gap=18):
    """Centred key boxes, wrapped on two rows when they are too wide: (key, x, y, width, height).

    A key given as None is the mouse, as wide as its drawing.
    """
    widths = [MOUSE_WIDTH if key is None else round(len(key) * size * ADVANCE) + 2 * padding for key in keys]
    rows, row, row_width = [], [], 0
    for key, width in zip(keys, widths):
        if row and row_width + gap + width > WIDTH - 120:
            rows.append(row)
            row, row_width = [], 0
        row.append((key, width))
        row_width += width + (gap if len(row) > 1 else 0)
    if row:
        rows.append(row)
    placed = []
    for index, row in enumerate(rows):
        x = (WIDTH - sum(width for _, width in row) - gap * (len(row) - 1)) / 2
        y = KEYS_TOP + index * (height + 16) + height / 2
        for key, width in row:
            placed.append((key, x + width / 2, y, width, height))
            x += width + gap
    return placed


def add_mouse(script, mode, x, y, start, lit, color, shown, spans, scale=1.0):
    """The mouse centred on (x, y): its held button lights up in orange, and each press sends out a ring.

    mode is "left", "right" or "middle" (both buttons); lit gives how lit the held buttons are over time;
    scale sizes it with the key row it belongs to.
    """
    mouse_w, mouse_h = MOUSE_WIDTH * scale, MOUSE_HEIGHT * scale
    parts = mouse_parts(mouse_w, mouse_h)
    left, top = x - mouse_w / 2, y - mouse_h / 2
    origin = (mouse_w / 2, mouse_h)
    sides = ("left", "right") if mode == "middle" else (mode,)
    base = mix(DARK, color, MOUSE_TINT)
    presses = sorted(begin for begin, _ in spans)

    def wipe(t):
        """The mouse comes in like the keys, uncovered from the left."""
        p = out_cubic(prog(t, start, 0.25))
        return (left - 4, 0, left - 4 + (mouse_w + 8) * p, HEIGHT) if p > 0 else None

    def squeeze(t):
        return 1 - MOUSE_SQUEEZE * lit(t)

    def piece(name, fill_at):
        def draw(t):
            clip = wipe(t)
            if clip is None:
                return None
            return shape(drawing(parts[name], left, top, squeeze(t), origin), fill=fill_at(t), opacity=shown(t),
                         clip=clip)
        return draw

    script.add(3, piece("palm", lambda t: base))
    for side in ("left", "right"):
        held = side in sides
        script.add(3, piece(side, lambda t, held=held: mix(base, CLICK_COLOR, lit(t)) if held else base))
    script.add(4, piece("wheel", lambda t: color))

    def ripple(side):
        cx = left + mouse_w * (0.27 if side == "left" else 0.73)
        cy = top + mouse_h * 0.22

        def draw(t):
            since = min((t - (begin - 0.04) for begin in presses if begin - 0.04 <= t), default=None)
            if since is None or since > RIPPLE_SECONDS or wipe(t) is None:
                return None
            p = out_cubic(since / RIPPLE_SECONDS)
            radius = mouse_w * (0.25 + 0.6 * p)
            ring = capsule(cx - radius, cy - radius, 2 * radius, 2 * radius, radius, radius)
            return shape(drawing(ring, 0, 0), fill=CLICK_COLOR, stroke=CLICK_COLOR,
                         stroke_width=round(3 * (1 - p) + 0.5, 1), opacity=0.8 * (1 - p) * shown(t), fill_opacity=0.0)
        return draw

    for side in sides:
        script.add(5, ripple(side))


class Layout:
    """Where the titles go, in libass's own sizes and positions. This default is the layout compilations have always
    had: centred lines in Consolas, the game from FRAME_TOP to FRAME_BOTTOM. Platform layouts override it."""
    name = "default"
    frame_top, frame_bottom, frame_crop = FRAME_TOP, FRAME_BOTTOM, 0
    bar = (CENTER, BAR_Y)
    chevron = True
    # Whether typed lines align on their edge (platform layouts) or keep the centred slots of the default layout.
    exact_edges = False
    # (x, y, alignment, size, letter spacing), the line centred on y.
    TEXTS = {"band": (CENTER, BAND_Y, 5, 38, 2), "callout": (CENTER, HEAD_Y, 5, 104, 0),
             "counter": (COUNTER_X, COUNTER_Y, 6, 36, 0), "name": (CENTER, NAME_Y, 5, 72, 0),
             "team": (CENTER, TEAM_Y, 5, 32, 2), "howto": (CENTER, HOWTO_Y, 5, 28, 4),
             "effect": (CENTER, EFFECT_Y, 5, 32, 2)}
    LIMITS = {"callout": WIDTH - 120, "name": WIDTH - 160}

    def text(self, role, text, row=None):
        """{x, y, an, size, font, spacing} for one text title, or None when the layout hides it."""
        x, y, an, size, spacing = self.TEXTS[role]
        if role in self.LIMITS:
            size = fit(text, size, self.LIMITS[role])
        return {"x": x, "y": y, "an": an, "size": size, "font": FONT, "spacing": spacing}

    def width(self, place, text):
        return len(plain(text)) * place["size"] * ADVANCE + place["spacing"] * max(0, len(text) - 1)

    def closing(self, place, text):
        """Centre and half-width of the window that closes on a thrower line before the camera switch."""
        return CENTER, 280

    def badge(self, label):
        size = fit(label, 42, WIDTH - 220)
        width = min(WIDTH - 120, round(len(label) * size * ADVANCE) + 80)
        return {"x": CENTER, "y": BADGE_Y, "w": width, "h": 84, "size": size, "font": FONT, "text_y": BADGE_Y}

    def keys(self, labels):
        """Each key's box, centred: {label (None for the mouse), x, y, w, h, scale, size, font, label_y}."""
        return [{"label": label, "x": x, "y": y, "w": w, "h": h, "scale": 1.0, "size": 36, "font": FONT, "label_y": y}
                for label, x, y, w, h in key_layout(labels)]


def titles(card, fps, layout=None):
    """The ASS script of one clip's titles.

    card: duration, color, band, title, counter, player, team, team_color, keys (each with its label and the [from, to]
    spans in seconds where it is held, or None when they were not recorded), and the moments in seconds of the
    throw (launch), the detonation (pop) and the camera switches (povs, each with its label, effect and the moment the
    next one takes over), each possibly None. pov is the first switch. layout places the titles (the default one
    when None).
    """
    layout = layout or Layout()
    script = Script(card["duration"], fps)
    color, keys, pov = card["color"], card["keys"], card.get("pov")
    launch, pop = card.get("launch"), card.get("pop")
    pov_at = pov["at"] if pov else None
    leave = card["duration"] - 0.45
    frame_top, frame_bottom = layout.frame_top, layout.frame_bottom

    def shown(t):
        """Full until the end, then a short flicker that switches the titles off."""
        if t < leave:
            return 1.0
        return (1.0 if int((t - leave) / 0.05) % 2 == 0 else 0.25) if t < leave + 0.3 else 0.0

    def closing(t, full):
        """Half-width of the clip that closes on the thrower lines just before the camera switches, or None."""
        if pov_at is None or t < pov_at - 0.2:
            return None
        return full * (1 - out_cubic(prog(t, pov_at - 0.2, 0.14)))

    def text_node(place, body, **style):
        return node(place["x"], place["y"], body, size=place["size"], an=place["an"], spacing=place["spacing"],
                    font=place["font"], **style)

    def edge(place):
        """The alignment typed lines follow: their own edge on a platform layout, centred slots otherwise."""
        return place["an"] if layout.exact_edges else 5

    for y, height in ((0, frame_top), (frame_bottom, HEIGHT - frame_bottom)):
        # A dark veil keeps the text readable when a flash whitens the blurred background.
        veil = (f"{{\\an7\\pos(0,{y})\\p1\\bord0\\shad0\\1c{ass_color(VEIL)}\\alpha{ass_alpha(0.55)}}}"
                f"m 0 0 l {WIDTH} 0 {WIDTH} {height} 0 {height}")
        script.add(0, lambda t, veil=veil: veil)

    def corner(t, right, bottom):
        """An L bracket in a corner of the game frame. Its points span [0, arm] so its box starts at its origin."""
        p = out_cubic(prog(t, 0.05, 0.45))
        if p <= 0 or shown(t) <= 0:
            return None
        arm, inset, thick = round(18 + 30 * p), 22, 4
        points = [(0, 0), (arm, 0), (arm, thick), (thick, thick), (thick, arm), (0, arm)]
        points = [(arm - x if right else x, arm - y if bottom else y) for x, y in points]
        path = f"m {points[0][0]} {points[0][1]} l " + " ".join(f"{x} {y}" for x, y in points[1:])
        x = WIDTH - inset - arm if right else inset
        y = frame_bottom - inset - arm if bottom else frame_top + inset
        return (f"{{\\an7\\pos({x},{y})\\p1\\bord0\\shad0\\1c{ass_color(color)}"
                f"\\alpha{ass_alpha(0.9 * p * shown(t))}}}{path}")

    for right in (False, True):
        for bottom in (False, True):
            script.add(1, lambda t, right=right, bottom=bottom: corner(t, right, bottom))

    if layout.bar:
        bar_x, bar_y = layout.bar

        def bar(t):
            p = out_cubic(prog(t, 0.1, 0.35))
            flash = pulse(t, pop, 0.02, 0.1, 0.4)
            return box(bar_x, bar_y, 200, 6, 1, fill=mix(color, WHITE, flash), fill_opacity=1, opacity=shown(t),
                       clip=(bar_x - 102, 0, bar_x - 102 + 204 * p, HEIGHT)) if p > 0 else None
        script.add(1, bar)

    title = card["title"]
    band = f"> {card['band']}" if layout.chevron else card["band"]
    if place := layout.text("band", band):
        script.add(2, lambda t: text_node(place, typed(band, t, 0.15, shown(t), align=edge(place)), color=color))
    if callout := layout.text("callout", title):
        script.add(2, lambda t: text_node(callout, decoded(title, t, 0.35, shown(t), color)))
    if card.get("counter") and (counter := layout.text("counter", card["counter"])):
        script.add(2, lambda t: text_node(counter, typed(card["counter"], t, 0.4, 0.8 * shown(t), 0.05, False, edge(counter))))

    def thrower_line(role, text, start, rate, line_color, cursor):
        place = layout.text(role, text)
        if place is None:
            return None
        center, full = layout.closing(place, text)

        def draw(t):
            half = closing(t, full)
            if half is not None and half <= 1:
                return None
            return text_node(place, typed(text, t, start, shown(t), rate, cursor, edge(place)), color=line_color,
                             clip=None if half is None else (center - half, 0, center + half, HEIGHT))
        return draw

    for role, text, start, rate, line_color, cursor in (("name", card.get("player"), 0.5, 0.04, WHITE, True),
                                                       ("team", card.get("team"), 0.7, 0.03, card.get("team_color"), False)):
        if text and (draw := thrower_line(role, text, start, rate, line_color, cursor)):
            script.add(2, draw)

    def heat(spans):
        """How lit a key is over time: while the thrower holds it, or once at the release when it was not recorded."""
        if not spans:
            spans = [[launch - 0.05, launch + 0.45]] if launch is not None else []
        # A tap such as a jump stays readable, and a key let go for an instant stays lit.
        merged = []
        for start, end in sorted(spans):
            end = max(end, start + KEY_MIN_SECONDS)
            if merged and start - merged[-1][1] < KEY_GAP_SECONDS:
                merged[-1][1] = max(merged[-1][1], end)
            else:
                merged.append([start, end])

        def level(t):
            value = 0.0
            for start, end in merged:
                if start - 0.04 <= t < end:
                    value = max(value, out_cubic(prog(t, start - 0.04, 0.04)))
                elif end <= t < end + 0.15:
                    value = max(value, 1 - prog(t, end, 0.15))
            return value
        return level

    row = layout.keys([None if key.get("mouse") else key["label"] for key in keys]) if keys else []
    if keys and (howto := layout.text("howto", "HOW TO THROW", row)):
        script.add(2, lambda t: text_node(howto, typed("HOW TO THROW", t, 0.8, shown(t), 0.025, False, edge(howto)), color=GREY))

    for order, (key, place) in enumerate(zip(keys, row)):
        start, lit = 1.05 + 0.12 * order, heat(key["held"])
        x, y, w, h = place["x"], place["y"], place["w"], place["h"]
        if key.get("mouse"):
            add_mouse(script, key["mouse"], x, y, start, lit, color, shown, key["held"] or (
                [[launch - 0.05, launch + 0.45]] if launch is not None else []), place["scale"])
            continue

        def keycap(t, x=x, y=y, w=w, h=h, start=start, lit=lit, radius=6 * place["scale"]):
            p = out_cubic(prog(t, start, 0.25))
            return box(x, y, w, h, radius, fill=mix(DARK, color, lit(t)), stroke=color, stroke_width=3, opacity=shown(t),
                       clip=(x - w / 2 - 4, 0, x - w / 2 - 4 + (w + 8) * p, HEIGHT)) if p > 0 else None

        def keylabel(t, label=key["label"], place=place, start=start, lit=lit):
            # The label switches at once so that it stays readable while the box fades.
            return node(place["x"], place["label_y"], typed(label, t, start + 0.15, shown(t), 0.03, False),
                        size=place["size"], font=place["font"], color=DARK if lit(t) >= 0.5 else WHITE)
        script.add(3, keycap)
        script.add(4, keylabel)

    for current in card.get("povs") or ([pov] if pov else []):
        at, until, label = current["at"], current.get("until"), current["label"]
        badge_place = layout.badge(label)

        def present(t, until=until):
            """The badge of one enemy, until the camera moves to the next."""
            return shown(t) if until is None or t < until else 0.0

        def badge(t, at=at, place=badge_place, present=present):
            half = (place["w"] / 2 + 4) * out_expo(prog(t, at, 0.22))
            return box(place["x"], place["y"], place["w"], place["h"], 8, fill=RED, opacity=present(t),
                       clip=(place["x"] - half, 0, place["x"] + half, HEIGHT)) if half > 1 and present(t) > 0 else None

        def name(t, at=at, label=label, place=badge_place, present=present):
            return node(place["x"], place["text_y"], decoded(label, t, at + 0.08, present(t), "#ffd2cc", 0.02, 0.18),
                        size=place["size"], font=place["font"]) if present(t) > 0 else None
        script.add(3, badge, at)
        script.add(4, name, at)
        if current.get("effect") and (effect_place := layout.text("effect", current["effect"])):
            def effect(t, at=at, text=current["effect"], place=effect_place, present=present):
                return text_node(place, typed(text, t, at + 0.35, present(t), 0.03, False, edge(place)), color=EFFECT) \
                    if present(t) > 0 else None
            script.add(4, effect, at)
    return script.text()
