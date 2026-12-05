"""The clip library index.

The library used to read every export folder again each time it opened: about a second with 130 demos, and more with
each import. This index keeps what the folders hold in one SQLite file next to them (exports/.library-cache), checks
the folders for changes in a few milliseconds, and reads again only the folders that changed.

The folders stay the only source of truth. The index never writes to them, and deleting the index file only means it
is built again on the next request.
"""

import json
import math
import os
import sqlite3
import threading
import time
from contextlib import suppress
from pathlib import Path

from clip_library import (CLIP_FLAGS, FAVORITE_SUGGESTIONS, SUMMARY_CACHE_FOLDER, clip_effect, export_url,
                          playable_matches, read_catalogue, read_clip_states, read_favorite_suggestions,
                          throw_usage_summaries)
from throw_groups import RADAR_GROUP_RADIUS, THROW_GROUP_SIZE_UNITS, duplicate_links
from throw_index import indexed_maps


INDEX_VERSION = 2
INDEX_NAME = "library.sqlite3"
# The export folders are scanned again at most this often; a change made through the app forces a scan.
CHECK_INTERVAL = 2.0
LIBRARY_TITLE = "Vidéothèque"
# Fields the library pages never read. The server keeps them in the index for its own tools (montages, scores).
BROWSER_SKIPPED = {"video", "exportId", "source", "file", "throwers", "sideOccurrences", "lineup", "duplicates",
                   "analysisSource", "launchTick", "activationTick", "startTick", "endTick", "lastLaunchTick",
                   "roundLaunchSeconds", "calloutOverride", "potentialOpen", *CLIP_FLAGS}
# The Compilations page has no thrower filters, frequencies or heatmap.
PICKS_SKIPPED = frozenset({"throwers", "sideOccurrences", "activationSeconds", "usage"})
THROW_SKIPPED = {"lineup", "launchTick", "activationTick", "startTick", "endTick"}
# Positions are in game units (2.5 cm): 2 decimals keep them to a tenth of a millimetre.
POSITION_DECIMALS = 2
# Times are multiples of 1/64 s, so 3 decimals never move one across a whole second of the heatmap timer.
TIME_DECIMALS = 3
# The potential favorite tiers of gallery/compilation.js (rankPotentials): the best 10 % of the open clips of a map
# are "très probables", the next ones up to 35 % "possibles".
POTENTIAL_TOP_SHARE = 0.10
POTENTIAL_SHARE = 0.35

_indexes = {}
_indexes_lock = threading.Lock()


def library_index(output):
    """The index of one exports folder, shared by every request."""
    output = Path(output).resolve()
    with _indexes_lock:
        if output not in _indexes:
            _indexes[output] = LibraryIndex(output)
        return _indexes[output]


def _stat_key(path):
    try:
        info = os.stat(path)
    except OSError:
        return None
    return [info.st_mtime_ns, info.st_size]


def folder_signature(entry):
    """What changes when an import, a deletion or a clip state touches the folder."""
    folder = entry.path
    # Files are replaced through a temporary file, which also changes the folder's own date.
    return json.dumps([entry.stat(follow_symlinks=False).st_mtime_ns,
                       *(_stat_key(os.path.join(folder, name))
                         for name in ("catalogue.js", ".clip-state.json", "index.html", "clips"))])


def _rounded(values, decimals):
    if isinstance(values, list):
        return [round(value, decimals) if isinstance(value, float) else value for value in values]
    return values


def clip_people(clip):
    """The throwers the team and player filters offer for a clip, as the gallery lists them."""
    throwers = [(item.get("steamId"), item.get("player"), item.get("team")) for item in clip.get("throwers") or ()
                if isinstance(item, dict)]
    if clip.get("player") and not any(player == clip["player"] for _, player, _ in throwers):
        throwers.append((clip.get("steamId"), clip["player"], clip.get("team")))
    return throwers


class LibraryIndex:
    def __init__(self, output):
        self.output = output
        self.path = output / SUMMARY_CACHE_FOLDER / INDEX_NAME
        self.lock = threading.RLock()
        self.connection = None
        self.checked = 0.0
        self.overlay_signature = None
        # The browser payload and the duplicate links of each map, built again only when one of its folders changes.
        self.payloads = {}
        self.links = {}
        self.picks = {}

    # ---------- Storage ----------

    def _connect(self):
        if self.connection is not None:
            return self.connection
        self.path.parent.mkdir(exist_ok=True)
        for attempt in range(2):
            try:
                connection = sqlite3.connect(self.path, check_same_thread=False)
                version = connection.execute("PRAGMA user_version").fetchone()[0]
                if version != INDEX_VERSION:
                    connection.executescript("""
                        DROP TABLE IF EXISTS folders;
                        DROP TABLE IF EXISTS clips;
                        DROP TABLE IF EXISTS radars;
                        DROP TABLE IF EXISTS removed;
                        CREATE TABLE folders (
                            export_id TEXT PRIMARY KEY, signature TEXT NOT NULL, date REAL, title TEXT,
                            base TEXT NOT NULL, people TEXT NOT NULL DEFAULT '[]');
                        CREATE TABLE clips (
                            export_id TEXT NOT NULL, file TEXT NOT NULL, map TEXT NOT NULL,
                            position INTEGER NOT NULL, record TEXT NOT NULL, PRIMARY KEY (export_id, file));
                        CREATE INDEX clips_map ON clips (map);
                        CREATE TABLE radars (
                            export_id TEXT NOT NULL, map TEXT NOT NULL, radar TEXT NOT NULL,
                            PRIMARY KEY (export_id, map));
                        CREATE TABLE removed (export_id TEXT NOT NULL, map TEXT NOT NULL, file TEXT NOT NULL);
                        CREATE INDEX removed_map ON removed (map);
                    """)
                    connection.execute(f"PRAGMA user_version = {INDEX_VERSION}")
                    connection.commit()
                self.connection = connection
                return connection
            except sqlite3.DatabaseError:
                # A damaged index is only a copy: start it again from the folders.
                with suppress(NameError, sqlite3.Error):
                    connection.close()
                if attempt:
                    raise
                with suppress(OSError):
                    self.path.unlink()
        raise sqlite3.DatabaseError("Index de la vidéothèque illisible.")

    def _read_folder(self, name):
        """The clips, radars and throwers of one export folder, as the library showed them."""
        folder = self.output / name
        manifest = folder / "catalogue.js"
        base = export_url(folder)
        empty = (None, None, base, [], [], [], [])
        try:
            if (folder.resolve() != folder or not (folder / "index.html").is_file()
                    or manifest.resolve() != manifest):
                return empty
            data = read_catalogue(manifest)
            if not isinstance(data.get("matches"), list):
                return empty
            date = manifest.stat().st_mtime
            states = read_clip_states(folder)
            try:
                summaries = throw_usage_summaries(folder)
            except OSError:
                summaries = {}
            clips, radars, people = [], [], set()
            # Deleted clips: the throw index must not offer them again as throws to film.
            removed = [(match["map"], clip["file"]) for match in data["matches"]
                       for clip in match.get("removedThrows", ()) if isinstance(clip, dict) and "file" in clip]
            for match in playable_matches(folder, data):
                radar = match.get("radar")
                if radar:
                    radars.append((match["map"], {**radar, "upper": f"{base}/{radar['upper']}",
                                                  "lower": f"{base}/{radar['lower']}" if radar.get("lower") else None}))
                for clip in match["clips"]:
                    video = clip["video"]
                    filename = video.removeprefix("clips/")
                    state = states.get(filename, {})
                    summary = summaries.get(os.path.normcase(filename), {})
                    record = {**clip, **summary, "video": f"{base}/{video}", "file": filename, "exportId": name,
                              "source": match["demo"], "calloutOverride": state.get("calloutOverride"),
                              **{flag: state.get(flag) is True for flag in CLIP_FLAGS}}
                    clips.append((match["map"], filename, record))
                    people.update(clip_people(record))
            return date, data.get("title"), base, clips, radars, sorted(people, key=json.dumps), removed
        except (OSError, AttributeError, KeyError, TypeError, ValueError):
            return empty

    def _overlays(self):
        """Favorite scores and enemy effects live beside the folders: a change there rebuilds every map."""
        return json.dumps([_stat_key(self.output / FAVORITE_SUGGESTIONS),
                           _stat_key(self.output / ".favorite-throw-context")])

    def invalidate(self):
        """The app just changed a folder: the next request scans the folders again."""
        self.checked = 0.0

    def refresh(self, force=False):
        with self.lock:
            if not force and time.monotonic() - self.checked < CHECK_INTERVAL and self.connection is not None:
                return
            connection = self._connect()
            seen = {}
            with os.scandir(self.output) as entries:
                for entry in entries:
                    with suppress(OSError):
                        if entry.is_dir(follow_symlinks=False) and entry.name != SUMMARY_CACHE_FOLDER:
                            seen[entry.name] = folder_signature(entry)
            known = dict(connection.execute("SELECT export_id, signature FROM folders"))
            dirty = set()
            for name in known.keys() - seen.keys():
                dirty.update(row[0] for row in connection.execute(
                    "SELECT DISTINCT map FROM clips WHERE export_id = ?", (name,)))
                for table in ("folders", "clips", "radars", "removed"):
                    connection.execute(f"DELETE FROM {table} WHERE export_id = ?", (name,))
            for name, signature in seen.items():
                if known.get(name) == signature:
                    continue
                date, title, base, clips, radars, people, removed = self._read_folder(name)
                dirty.update(row[0] for row in connection.execute(
                    "SELECT DISTINCT map FROM clips WHERE export_id = ?", (name,)))
                dirty.update(map_name for map_name, _, _ in clips)
                connection.execute("DELETE FROM clips WHERE export_id = ?", (name,))
                connection.execute("DELETE FROM radars WHERE export_id = ?", (name,))
                connection.execute("DELETE FROM removed WHERE export_id = ?", (name,))
                connection.execute("INSERT OR REPLACE INTO folders VALUES (?, ?, ?, ?, ?, ?)",
                                   (name, signature, date, title, base, json.dumps(people)))
                connection.executemany("INSERT OR REPLACE INTO clips VALUES (?, ?, ?, ?, ?)", (
                    (name, filename, map_name, position, json.dumps(record, ensure_ascii=False, separators=(",", ":")))
                    for position, (map_name, filename, record) in enumerate(clips)))
                connection.executemany("INSERT OR REPLACE INTO radars VALUES (?, ?, ?)", (
                    (name, map_name, json.dumps(radar)) for map_name, radar in radars))
                connection.executemany("INSERT INTO removed VALUES (?, ?, ?)", (
                    (name, map_name, filename) for map_name, filename in removed))
                # A commit per folder: a first build of many folders keeps what it already read.
                connection.commit()
            connection.commit()
            overlays = self._overlays()
            if overlays != self.overlay_signature:
                self.overlay_signature = overlays
                self.payloads.clear()
                self.picks.clear()
            for map_name in dirty:
                self.payloads.pop(map_name, None)
                self.picks.pop(map_name, None)
                self.links.pop(map_name, None)
            self.checked = time.monotonic()

    # ---------- Reading ----------

    def _radar(self, map_name):
        row = self.connection.execute(
            "SELECT r.radar FROM radars r JOIN folders f ON f.export_id = r.export_id WHERE r.map = ? "
            "ORDER BY f.date DESC, f.export_id LIMIT 1", (map_name,)).fetchone()
        return json.loads(row[0]) if row else None

    def _map_clips(self, map_name):
        """The clips of one map as the old full catalogue gave them: newest export first, with scores, effects and
        duplicates."""
        from favorite_throw_context import read_cached_context

        suggestions = read_favorite_suggestions(self.output)
        contexts = {}
        clips = []
        for (record,) in self.connection.execute(
                "SELECT c.record FROM clips c JOIN folders f ON f.export_id = c.export_id WHERE c.map = ? "
                "ORDER BY f.date DESC, f.export_id, c.position", (map_name,)):
            clip = json.loads(record)
            demo = clip["source"].casefold()
            if demo not in contexts:
                contexts[demo] = read_cached_context(self.output, demo)[1]
            key = f"{clip['exportId']}/{clip['file']}"
            score = suggestions.get(key)
            if score and not clip.get("potentialDismissed"):
                clip["potentialScore"] = score
            clip.update(clip_effect(contexts[demo].get(key, {})))
            clips.append(clip)
        # Duplicates depend only on the clips' positions and order: they change with the map's folders.
        if map_name not in self.links:
            self.links[map_name] = duplicate_links(clips)
        for index, others in self.links[map_name].items():
            clips[index]["duplicates"] = sorted(f"{clips[other]['exportId']}/{clips[other]['file']}"
                                                for other in others)
        return clips

    def map_radar(self, map_name):
        with self.lock:
            self.refresh()
            return self._radar(map_name)

    def map_clips(self, map_name):
        """The clips of one map, as in catalogue()."""
        with self.lock:
            self.refresh()
            return self._map_clips(map_name)

    def map_names(self):
        with self.lock:
            self.refresh()
            return [row[0] for row in self.connection.execute("SELECT DISTINCT map FROM clips ORDER BY map")]

    def catalogue(self):
        """The whole library, as clip_library.library_catalogue always returned it."""
        with self.lock:
            self.refresh()
            maps = {name: {"map": name, "radar": self._radar(name), "clips": self._map_clips(name)}
                    for name in self.map_names()}
        for map_name in indexed_maps(self.output):
            maps.setdefault(map_name, {"map": map_name, "radar": None, "clips": []})["throwIndex"] = True
        return {"title": LIBRARY_TITLE, "groupRadius": RADAR_GROUP_RADIUS, "groupBoxUnits": THROW_GROUP_SIZE_UNITS,
                "matches": [maps[name] for name in sorted(maps)]}

    def summary(self):
        """What the library page needs before it loads a map: the maps with their counts, the throwers of the
        filters and the maps of each export."""
        with self.lock:
            self.refresh(force=True)
            counts = dict(self.connection.execute("SELECT map, COUNT(*) FROM clips GROUP BY map"))
            maps = {name: {"map": name, "radar": self._radar(name), "count": count, "clips": []}
                    for name, count in counts.items()}
            people = set()
            for (row,) in self.connection.execute("SELECT people FROM folders"):
                people.update(tuple(item) for item in json.loads(row))
            exports = {}
            for export_id, map_name in self.connection.execute(
                    "SELECT DISTINCT export_id, map FROM clips ORDER BY export_id, map"):
                exports.setdefault(export_id, []).append(map_name)
        for map_name in indexed_maps(self.output):
            maps.setdefault(map_name, {"map": map_name, "radar": None, "count": 0, "clips": []})["throwIndex"] = True
        return {"title": LIBRARY_TITLE, "groupRadius": RADAR_GROUP_RADIUS, "groupBoxUnits": THROW_GROUP_SIZE_UNITS,
                "paged": True, "matches": [maps[name] for name in sorted(maps)],
                "people": sorted(people, key=json.dumps), "exports": exports}

    def map_payload(self, map_name):
        """The clips of one map for the library page, in a compact form the page expands again (compilation.js)."""
        with self.lock:
            self.refresh()
            payload = self.payloads.get(map_name)
            if payload is None:
                payload = compact_map(map_name, self._map_clips(map_name))
                self.payloads[map_name] = payload
            return payload

    def compilation_picks(self, extra_ids=()):
        """For the suggestions of the Compilations page: on each map, only the starred and very probable favorite
        clips, with the tier and duplicate group they get on the whole map. extra_ids adds clips a suggestion
        edited in the browser still lists."""
        extra = set(extra_ids)
        maps = {}
        with self.lock:
            self.refresh()
            for map_name in self.map_names():
                cached = self.picks.get(map_name)
                if cached is None or extra - cached[1]:
                    clips = self._map_clips(map_name)
                    annotate_potentials(clips)
                    candidates = {clip_id(clip) for clip in clips if is_candidate(clip)}
                    chosen = [clip for clip in clips if clip_id(clip) in candidates or clip_id(clip) in extra]
                    payload = compact_map(map_name, chosen, skipped=PICKS_SKIPPED)
                    known = {clip_id(clip) for clip in clips}
                    if not extra:
                        self.picks[map_name] = (payload, known)
                    cached = (payload, known)
                maps[map_name] = cached[0]
        return {"maps": maps}

    def galleries(self):
        """The per-demo galleries listed on the import page, newest first."""
        with self.lock:
            self.refresh(force=True)
            rows = self.connection.execute(
                "SELECT f.export_id, f.title, f.date, f.base, c.map, COUNT(*) FROM folders f "
                "JOIN clips c ON c.export_id = f.export_id GROUP BY f.export_id, c.map "
                "ORDER BY f.date DESC, f.export_id, MIN(c.position)").fetchall()
        galleries = {}
        for export_id, title, date, base, map_name, count in rows:
            gallery = galleries.setdefault(export_id, {"title": title, "maps": [], "count": 0,
                                                       "url": f"{base}/index.html", "date": date})
            gallery["maps"].append(map_name)
            gallery["count"] += count
        return list(galleries.values())

    def known_throws(self, map_name):
        """The clips of a map, shown or deleted, as exportId/file: the throw index leaves them out."""
        with self.lock:
            self.refresh()
            return {f"{export_id}/{file}" for export_id, file in self.connection.execute(
                "SELECT export_id, file FROM clips WHERE map = ? UNION SELECT export_id, file FROM removed "
                "WHERE map = ?", (map_name, map_name))}


def clip_id(clip):
    return f"{clip['exportId']}/{clip['file']}"


def annotate_potentials(clips):
    """potentialTier and duplicateGroup, as gallery/compilation.js gives them on a whole map (rankPotentials and
    linkDuplicates), so a page that gets only some of the clips still sees them."""
    by_id = {clip_id(clip): clip for clip in clips}
    twins = {clip_id(clip): [by_id[other] for other in clip.get("duplicates", ()) if other in by_id] for clip in clips}

    def open_for_suggestion(clip):
        return (not clip.get("favorite") and not clip.get("potentialDismissed")
                and not any(other.get("favorite") for other in twins[clip_id(clip)]))

    open_clips = [clip for clip in clips if open_for_suggestion(clip)]
    ranked = sorted((clip for clip in open_clips if (clip.get("potentialScore") or 0) > 0),
                    key=lambda clip: (-clip["potentialScore"], clip_id(clip)))
    top = math.ceil(len(open_clips) * POTENTIAL_TOP_SHARE)
    shown = math.ceil(len(open_clips) * POTENTIAL_SHARE)
    for clip in clips:
        clip["potentialTier"] = 0
    for index, clip in enumerate(ranked[:shown]):
        clip["potentialTier"] = 1 if index < top else 2
    for clip in clips:
        clip["potentialOpen"] = open_for_suggestion(clip)
    # Clips chained by duplicate links share one group: the first of their ids.
    for clip in clips:
        if not twins[clip_id(clip)] or "duplicateGroup" in clip:
            continue
        members, seen = [clip], {clip_id(clip)}
        for member in members:
            for other in twins[clip_id(member)]:
                if clip_id(other) not in seen:
                    seen.add(clip_id(other))
                    members.append(other)
        group = min(clip_id(member) for member in members)
        for member in members:
            member["duplicateGroup"] = group


def is_candidate(clip):
    """Starred, or a very probable favorite: the only clips a compilation suggestion can hold."""
    return bool(clip.get("favorite")) or (clip.get("potentialOpen") and clip.get("potentialTier") == 1)


def compact_map(map_name, clips, skipped=frozenset()):
    """One map's clips without what the page never reads, and with each export and thrower written once.

    The page gets back the same clip objects with hydrateLibraryMap in gallery/compilation.js. The lineup (keys,
    position, angles) only shows for the open clip: the page asks for it then, with /api/library/clip.
    """
    exports, export_index = [], {}
    people, person_index = [], {}
    positions = {f"{clip['exportId']}/{clip['file']}": index for index, clip in enumerate(clips)}

    def person(steam_id, player, team):
        key = (steam_id, player, team)
        if key not in person_index:
            person_index[key] = len(people)
            people.append(list(key))
        return person_index[key]

    items = []
    for clip in clips:
        export_id, filename = clip["exportId"], clip["file"]
        if export_id not in export_index:
            export_index[export_id] = len(exports)
            exports.append([export_id, clip["source"], clip["video"].removesuffix(f"/clips/{filename}")])
        item = {key: value for key, value in clip.items() if key not in BROWSER_SKIPPED and key not in skipped}
        item["file"] = filename
        item["_e"] = export_index[export_id]
        for key in ("launch", "impact"):
            if key in item:
                item[key] = _rounded(item[key], POSITION_DECIMALS)
        for key in ("activationSeconds",):
            if key in item:
                item[key] = _rounded(item[key], TIME_DECIMALS)
        if isinstance(item.get("roundActivationSeconds"), float):
            item["roundActivationSeconds"] = round(item["roundActivationSeconds"], TIME_DECIMALS)
        if isinstance(clip.get("throws"), list):
            item["throws"] = [{key: (_rounded(value, POSITION_DECIMALS) if key in ("launch", "impact") else value)
                               for key, value in throw.items() if key not in THROW_SKIPPED}
                              if isinstance(throw, dict) else throw for throw in clip["throws"]]
        for flag in CLIP_FLAGS:
            if clip.get(flag):
                item[flag] = True
        if clip.get("calloutOverride") is not None:
            item["calloutOverride"] = clip["calloutOverride"]
        if isinstance(clip.get("throwers"), list) and "throwers" not in skipped:
            item["_t"] = [person(thrower.get("steamId"), thrower.get("player"), thrower.get("team"))
                          for thrower in clip["throwers"]]
        if isinstance(clip.get("sideOccurrences"), list) and "sideOccurrences" not in skipped:
            item["_o"] = [[person(*row[:3]), row[3],
                           round(row[4], TIME_DECIMALS) if isinstance(row[4], float) else row[4]]
                          for row in clip["sideOccurrences"]]
        if clip.get("duplicates"):
            item["_d"] = [positions[other] for other in clip["duplicates"] if other in positions]
        has_lineup = clip.get("lineup") is not None or any(
            isinstance(throw, dict) and throw.get("lineup") is not None for throw in clip.get("throws") or ())
        if has_lineup:
            item["_l"] = 1
        items.append(item)
    return {"map": map_name, "exports": exports, "people": people, "clips": items}
