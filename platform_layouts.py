"""Title layouts for TikTok, Instagram Reels and YouTube Shorts, as set in the layout editor artifact.

Values are the editor's: sizes in browser pixels, x on the edge given by the alignment, y in the middle of the
capitals (in the middle of the boxes for the keys). They are turned into libass sizes and positions with the
fonts' measurements, so the video matches the editor to the pixel.
"""
from functools import cached_property
from pathlib import Path

from compilation_titles import CENTER, WIDTH, Layout
from font_metrics import FONTS_DIR, file_caps, libass_caps, text_width

PLATFORMS = {"tiktok": "TikTok", "instagram": "Instagram", "youtube": "YouTube"}
# The editor's fonts: Saira Condensed for the callout and the name, Rajdhani for every other title, both bold.
# libass finds a font by the family its file declares: Saira Condensed's file calls it "Saira Condensed
# Condensed", and asking for "Saira Condensed" silently falls back to Arial.
FONTS = {"big": ("Saira Condensed Condensed", "SairaCondensed-Bold.ttf"), "small": ("Rajdhani", "Rajdhani-Bold.ttf")}
BIG = {"callout", "name"}
# Letter spacing of each title, in pixels, and the editor's default width limits.
SPACING = {"band": 2, "team": 2, "howto": 4, "effect": 2}
LIMITS = {"callout": 960, "name": 920}
ALIGN = {"left": 4, "center": 5, "right": 6}
# CS2's health and weapon bar: the bottom rows of the game, on a game 1180 px tall.
HUD_CROP = 104

# The team line sits 8 px lower than in the editor, so that a name's descenders (the y of yuurih) clear it.
PROFILES = {
    "tiktok": {
        "frame": {"top": 311, "bottom": 1556, "crop": HUD_CROP}, "bar": {"hidden": True},
        "band": {"x": 540, "y": 178, "size": 50, "chevron": False}, "callout": {"x": 540, "y": 252, "size": 92},
        "counter": {"x": 1040, "y": 271, "size": 32, "align": "right"},
        "name": {"x": 35, "y": 1605, "size": 82, "max": 520, "align": "left"},
        "team": {"x": 35, "y": 1663, "size": 32, "align": "left"},
        "badge": {"x": 35, "y": 1605, "size": 34, "max": 540, "h": 52, "align": "left"},
        "effect": {"x": 35, "y": 1663, "size": 28, "align": "left"},
        "howto": {"y": 1587, "size": 24}, "keys": {"x": 905, "y": 1636, "scale": 0.8, "align": "right"},
        "follow": {"y": 1455},
    },
    "instagram": {
        "frame": {"top": 248, "bottom": 1491, "crop": HUD_CROP}, "bar": {"hidden": True},
        "band": {"x": 540, "y": 95, "size": 38, "chevron": False}, "callout": {"x": 540, "y": 185, "size": 104, "max": 726},
        "counter": {"x": 1011, "y": 208, "size": 32, "align": "right"},
        "name": {"x": 79, "y": 1540, "size": 82, "max": 520, "align": "left"},
        "team": {"x": 79, "y": 1598, "size": 32, "align": "left"},
        "badge": {"x": 79, "y": 1540, "size": 34, "max": 540, "h": 52, "align": "left"},
        "effect": {"x": 79, "y": 1598, "size": 28, "align": "left"},
        "howto": {"y": 1522, "size": 24}, "keys": {"x": 905, "y": 1571, "scale": 0.8, "align": "right"},
        "follow": {"y": 1390},
    },
    "youtube": {
        "frame": {"top": 248, "bottom": 1525, "crop": HUD_CROP}, "bar": {"hidden": True},
        "band": {"x": 540, "y": 95, "size": 38, "chevron": False}, "callout": {"x": 540, "y": 185, "size": 104, "max": 710},
        "counter": {"x": 1003, "y": 208, "size": 32, "align": "right"},
        "name": {"x": 80, "y": 1574, "size": 82, "max": 520, "align": "left"},
        "team": {"x": 80, "y": 1632, "size": 32, "align": "left"},
        "badge": {"x": 80, "y": 1574, "size": 34, "max": 520, "h": 52, "align": "left"},
        "effect": {"x": 80, "y": 1632, "size": 28, "align": "left"},
        "howto": {"y": 1556, "size": 24}, "keys": {"x": 860, "y": 1605, "scale": 0.8, "align": "right"},
        "follow": {"y": 1424},
    },
}
# The follow banner, on the bottom of the game frame: its box (y is its middle), the logo's height and middle, the
# handle and the line on the logo's right, and the button on the right. Sizes in browser pixels.
FOLLOW = {"left": 80, "right": 1000, "h": 128, "logo_x": 140, "logo_h": 94, "text_x": 190,
          "handle": {"size": 60, "dy": -17}, "line": {"size": 24, "dy": 31, "spacing": 4},
          "button": {"size": 34, "h": 66, "padding": 24, "inset": 22}}


def fonts_ready(folder=FONTS_DIR):
    missing = [file for _, file in FONTS.values() if not (folder / file).is_file()]
    if missing:
        raise ValueError(f"Polices manquantes dans {folder} : {', '.join(missing)}.")
    return folder


class PlatformLayout(Layout):
    """One platform's layout in libass terms."""
    exact_edges = True

    def __init__(self, platform, ffmpeg, fonts_dir=FONTS_DIR):
        self.name, self.label = platform, PLATFORMS[platform]
        self.profile, self.ffmpeg, self.fonts_dir = PROFILES[platform], str(ffmpeg), Path(fonts_dir)
        fonts_ready(self.fonts_dir)
        frame = self.profile["frame"]
        self.frame_top, self.frame_bottom, self.frame_crop = frame["top"], frame["bottom"], frame.get("crop", 0)
        bar = self.profile.get("bar", {})
        self.bar = None if bar.get("hidden") else (bar.get("x", CENTER), bar.get("y", 66))
        self.chevron = self.profile["band"].get("chevron", True)

    @cached_property
    def metrics(self):
        """Per font role: (libass size for one browser pixel, capitals' lift above the line centre per libass size)."""
        result = {}
        for role, (family, file) in FONTS.items():
            ass_caps, lift = libass_caps(self.ffmpeg, family, self.fonts_dir)
            result[role] = (file_caps(self.fonts_dir / file) / ass_caps, lift)
        return result

    def _font(self, role):
        return "big" if role in BIG else "small"

    def _place(self, role, text, size, x, align):
        """A text whose capitals are centred on the profile's y, at a size given in browser pixels."""
        font = self._font(role)
        scale, lift = self.metrics[font]
        place = {"x": x, "an": ALIGN[align], "size": size * scale, "font": FONTS[font][0], "spacing": SPACING.get(role, 0)}
        limit = self.profile[role].get("max") or LIMITS.get(role)
        if limit and (width := self.width(place, text)) > limit:
            place["size"] *= limit / width
        place["y"] = self.profile[role]["y"] + lift * place["size"]
        return place

    def text(self, role, text, row=None):
        spec = self.profile[role]
        if spec.get("hidden"):
            return None
        if role == "howto":
            # Above the keys, on the edge they are aligned to.
            keys = self.profile["keys"]
            align = keys.get("align", "center")
            left, right = row[0]["x"] - row[0]["w"] / 2, row[-1]["x"] + row[-1]["w"] / 2
            x = {"left": left, "right": right, "center": (left + right) / 2}[align]
            return self._place(role, text, spec["size"], x, align)
        return self._place(role, text, spec["size"], spec["x"], spec.get("align", "center"))

    def width(self, place, text):
        return text_width(self.ffmpeg, place["font"], place["size"], text, place["spacing"], self.fonts_dir)

    def closing(self, place, text):
        width = self.width(place, text)
        center = place["x"] + {4: width / 2, 5: 0, 6: -width / 2}[place["an"]]
        return center, width / 2 + 12

    def badge(self, label):
        spec = self.profile["badge"]
        scale, lift = self.metrics["small"]
        place = {"font": FONTS["small"][0], "size": spec["size"] * scale, "spacing": 0}
        limit = spec.get("max", 960)
        if (width := self.width(place, label)) > limit - 80:
            place["size"] *= (limit - 80) / width
        box = min(limit, round(self.width(place, label)) + 80)
        x = {"left": spec["x"] + box / 2, "center": spec["x"], "right": spec["x"] - box / 2}[spec.get("align", "center")]
        return {**place, "x": x, "y": spec["y"], "w": box, "h": spec.get("h", 84), "text_y": spec["y"] + lift * place["size"]}

    def _at(self, font, text, size, x, y, align="center", spacing=0):
        """A text of the given font role whose capitals are centred on y, at a size in browser pixels."""
        scale, lift = self.metrics[font]
        place = {"x": x, "an": ALIGN[align], "size": size * scale, "font": FONTS[font][0], "spacing": spacing}
        place["y"] = y + lift * place["size"]
        return place

    def banner_top(self):
        """The top of the follow banner's strip (its video, follow_banner.BANNER), or None on a platform without it."""
        from follow_banner import STRIP_HEIGHT

        spec = self.profile.get("follow") or {"hidden": True}
        return None if spec.get("hidden") else round(spec["y"] - STRIP_HEIGHT / 2)

    def follow(self):
        """Where the follow banner's pieces go, as drawn into its video, or None on a platform without it."""
        from follow_banner import BUTTON, BUTTON_DONE, HANDLE, LINE

        spec = self.profile.get("follow") or {"hidden": True}
        if spec.get("hidden"):
            return None
        y, layout = spec["y"], {**FOLLOW, **spec}
        top, bottom = y - layout["h"] / 2, y + layout["h"] / 2
        handle, line, button = layout["handle"], layout["line"], layout["button"]
        label = self._at("small", BUTTON, button["size"], 0, y)
        done = self._at("small", BUTTON_DONE, button["size"], 0, y)
        # Wide enough for both labels, so that the button keeps its size when it is clicked.
        width = max(self.width(label, BUTTON), self.width(done, BUTTON_DONE)) + 2 * button["padding"]
        x = layout["right"] - button["inset"] - width / 2
        # The handle shrinks to stay clear of the button.
        room = x - width / 2 - button["inset"] - layout["text_x"]
        size = handle["size"]
        if (wide := self.width(self._at("big", HANDLE, size, 0, 0), HANDLE)) > room:
            size *= room / wide
        return {"left": layout["left"], "right": layout["right"], "top": top, "bottom": bottom,
                "logo": {"x": layout["logo_x"], "h": layout["logo_h"]},
                "handle": self._at("big", HANDLE, size, layout["text_x"], y + handle["dy"], "left"),
                "line": self._at("small", LINE, line["size"], layout["text_x"] + 2, y + line["dy"], "left",
                                 line.get("spacing", 0)),
                "button": {"x": x, "y": y, "w": width, "h": button["h"], "label": {**label, "x": x},
                           "done": {**done, "x": x}}}

    def keys(self, labels):
        spec = self.profile["keys"]
        scale = spec.get("scale", 1.0)
        font_scale, lift = self.metrics["small"]
        size = 36 * scale * font_scale
        font = FONTS["small"][0]
        items = []
        for label in labels:
            if label is None:
                items.append({"label": None, "w": 59 * scale, "h": 84 * scale})
            else:
                width = self.width({"font": font, "size": size, "spacing": 0}, label)
                items.append({"label": label, "w": width + 52 * scale, "h": 72 * scale})
        gap = 18 * scale
        total = sum(item["w"] for item in items) + gap * (len(items) - 1)
        align = spec.get("align", "center")
        x = {"left": spec["x"], "right": spec["x"] - total, "center": spec["x"] - total / 2}[align]
        for item in items:
            item.update(x=x + item["w"] / 2, y=spec["y"], scale=scale, size=size, font=font,
                        label_y=spec["y"] + lift * size)
            x += item["w"] + gap
        return items


def platform_layouts(ffmpeg, platforms=None, fonts_dir=FONTS_DIR):
    return [PlatformLayout(platform, ffmpeg, fonts_dir) for platform in (platforms or PLATFORMS)]


def frame_filter(layout):
    """FFmpeg filters that fill the layout's game frame: scale the game to cover it, crop the sides and, when asked,
    the bottom rows where CS2 draws its health and weapon bar."""
    height = layout.frame_bottom - layout.frame_top
    scaled = round(height * 1180 / (1180 - layout.frame_crop)) if layout.frame_crop else height
    scaled += scaled % 2
    return (f"scale={WIDTH}:{scaled}:force_original_aspect_ratio=increase:flags=lanczos,"
            f"crop={WIDTH}:{height}:(iw-{WIDTH})/2:0,setsar=1")
