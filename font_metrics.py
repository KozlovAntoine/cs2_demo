"""How libass draws a font, measured once per font and text by rendering it with FFmpeg.

Titles are placed by the middle of their capitals, so that texts of different sizes line up by eye, and sized in
the browser's pixels of the layout editor. libass sizes a font by its whole line box and centres lines (\\an4 to
\\an6) on it; both differ from the browser by an amount that depends on the font, so they are measured here.
"""
import json
import struct
import subprocess
import tempfile
from pathlib import Path

SAMPLE_SIZE, SAMPLE_Y, CANVAS = 400, 600, (1600, 1200)
# Widths are measured smaller, on a wider canvas: a long title at the capitals' size ran off a 1600 px canvas and
# measured short, which made the enemy badge narrower than its text.
WIDTH_SIZE, WIDTH_CANVAS = 80, (4000, 400)
CACHE = Path(__file__).resolve().parent / ".local" / "font-metrics.json"
FONTS_DIR = Path(__file__).resolve().parent / "fonts"
_cache = None


def _load():
    global _cache
    if _cache is None:
        try:
            _cache = json.loads(CACHE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _cache = {}
    return _cache


def _store(key, value):
    cache = _load()
    cache[key] = value
    CACHE.parent.mkdir(exist_ok=True)
    CACHE.write_text(json.dumps(cache, indent=2, ensure_ascii=False), encoding="utf-8")
    return value


def _render(ffmpeg, font, text, size, spacing, fonts_dir, canvas=CANVAS, y=SAMPLE_Y):
    """The rows and columns that hold the text's pixels, drawn white on black, centred at (width / 2, y)."""
    width, height = canvas
    escaped = text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")
    script = ("[Script Info]\nScriptType: v4.00+\nPlayResX: {w}\nPlayResY: {h}\nScaledBorderAndShadow: yes\n\n"
              "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
              "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
              "MarginL, MarginR, MarginV, Encoding\n"
              "Style: Base,{font},{size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,0,0,5,0,0,0,1\n\n"
              "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
              "Dialogue: 0,0:00:00.00,0:00:01.00,Base,,0,0,0,,{{\\an5\\pos({x},{y})\\fsp{spacing}\\b700}}{text}\n").format(
        w=width, h=height, font=font, size=size, x=width // 2, y=y, spacing=spacing, text=escaped)
    with tempfile.TemporaryDirectory(prefix="font-metrics-") as directory:
        work = Path(directory)
        (work / "sample.ass").write_text(script, encoding="utf-8")
        option = ""
        if fonts_dir and Path(fonts_dir).is_dir():
            # Copied next to the script: a drive colon would need escaping inside the filter graph.
            local = work / "fonts"
            local.mkdir()
            for file in Path(fonts_dir).glob("*.[ot]tf"):
                (local / file.name).write_bytes(file.read_bytes())
            option = ":fontsdir=fonts"
        pixels = subprocess.run([str(ffmpeg), "-v", "error", "-f", "lavfi", "-i", f"color=c=black:s={width}x{height}:d=1",
                                 "-vf", f"ass=sample.ass{option},format=gray", "-frames:v", "1", "-f", "rawvideo", "-"],
                                cwd=work, capture_output=True, check=True).stdout
    rows = [y for y in range(height) if max(pixels[y * width:(y + 1) * width]) > 128]
    columns = [x for x in range(width) if any(pixels[y * width + x] > 128 for y in rows)]
    if not rows:
        raise ValueError(f"La police {font} n’a rien dessiné.")
    if columns[0] == 0 or columns[-1] == width - 1:
        raise ValueError(f"« {text} » dépasse le canevas de mesure.")
    return rows[0], rows[-1] + 1, columns[0], columns[-1] + 1


def libass_caps(ffmpeg, font, fonts_dir=FONTS_DIR):
    """(capital height, how far the capitals' middle sits above the line centre), in libass font sizes."""
    key = f"caps|{font}"
    if key not in _load():
        top, bottom, _, _ = _render(ffmpeg, font, "H", SAMPLE_SIZE, 0, fonts_dir)
        _store(key, [(bottom - top) / SAMPLE_SIZE, (SAMPLE_Y - (top + bottom) / 2) / SAMPLE_SIZE])
    return tuple(_load()[key])


def text_width(ffmpeg, font, size, text, spacing=0, fonts_dir=FONTS_DIR):
    """Ink width of a text at a libass size, in pixels: what a box around it has to hold."""
    if not text.strip():
        return 0.0
    key = f"width2|{font}|{text}|{spacing}"
    if key not in _load():
        _, _, left, right = _render(ffmpeg, font, text, WIDTH_SIZE, spacing * WIDTH_SIZE / max(size, 1), fonts_dir,
                                    WIDTH_CANVAS, WIDTH_CANVAS[1] // 2)
        _store(key, (right - left) / WIDTH_SIZE)
    return _load()[key] * size


def file_caps(path):
    """Capital height over the em of a TrueType or OpenType file, from its OS/2 table: what a browser uses."""
    data = Path(path).read_bytes()
    tables = {data[12 + 16 * i:16 + 16 * i].decode("latin-1"): struct.unpack(">II", data[20 + 16 * i:28 + 16 * i])
              for i in range(struct.unpack(">H", data[4:6])[0])}
    head, _ = tables["head"]
    units = struct.unpack(">H", data[head + 18:head + 20])[0]
    os2, _ = tables["OS/2"]
    if struct.unpack(">H", data[os2:os2 + 2])[0] < 2:
        raise ValueError(f"{Path(path).name} ne donne pas la hauteur de ses capitales.")
    return struct.unpack(">h", data[os2 + 88:os2 + 90])[0] / units
