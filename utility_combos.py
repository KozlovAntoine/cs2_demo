"""Utility combos: one player throwing at least two smokes, with or without other utilities, from the same spot,
one after the other.

A combo is recorded in parts, in this order:
- the thrower's point of view, from 3 s before the first throw to just after the last one;
- the landings: one fixed camera that sees every utility arrive, facing the trajectories, from 2 s before the
  first detonation to 2 s after the last one; when no such camera exists in the map geometry, one fixed camera from
  above at three quarters per utility, each from 2 s before its detonation to 2 s after it (combo_cameras.py).
The cameras never follow the grenades in flight. Each utility of a combo is also a normal throw: it is indexed,
scored and captured as a clip of its own like any other throw.

Older imports also captured team setups, HE grenades of several teammates landing together on an enemy, as combos of
mode "team". They are no longer looked for, and the library hides them.
"""

import math


COMBO_KIND = "combo"
TEAM_MODE = "team"
# Two throws belong to the same combo when the second one leaves at most this long after the first one, and the
# thrower stays within less than 2 m of where the combo started (height included), at each throw and in between.
# 0.0254 m per game unit.
COMBO_GAP_SECONDS = 5.0
COMBO_SPOT_UNITS = 2.0 / 0.0254
COMBO_MIN_THROWS = 2
# A combo holds at least this many smokes; flashes, molotovs and HE grenades thrown from the same spot join them.
COMBO_MIN_SMOKES = 2
# The thrower's position is read every this many ticks between two throws.
PATH_SAMPLE_TICKS = 4
POV_LEAD_SECONDS = 3.0
POV_TAIL_SECONDS = 0.5
VIEW_LEAD_SECONDS = 2.0
VIEW_TAIL_SECONDS = 2.0
# A combo found again in a demo starts on the same throw, give or take a few ticks.
LAUNCH_TOLERANCE = 8
THROW_FIELDS = ("kind", "launch", "impact", "launchTick", "activationTick", "estimated", "startTick", "endTick",
                "lineup")


def combo_spot(first, second):
    return math.dist(first["launch"], second["launch"]) < COMBO_SPOT_UNITS


def stayed(current, throw, path):
    """True when the thrower did not leave the spot between the combo's first throw and this one. path gives the
    positions of a player between two ticks, or None when they are unknown."""
    if path is None:
        return True
    positions = path(throw["steamId"], current[0]["launchTick"], throw["launchTick"])
    return positions is None or all(math.dist(position, current[0]["launch"]) < COMBO_SPOT_UNITS
                                    for position in positions)


def is_combo_set(members):
    return len(members) >= COMBO_MIN_THROWS and sum(throw["kind"] == "smoke" for throw in members) >= COMBO_MIN_SMOKES


def detect_combos(throws, tick_rate, path=None):
    """Lists of throws, in order, that one player threw in a row from the same spot during one round. path(steam id,
    first tick, last tick) returns the player's positions in between (see utility_video.combo_paths)."""
    by_player = {}
    for throw in throws:
        by_player.setdefault((throw["steamId"], throw["round"]), []).append(throw)
    combos = []
    gap = COMBO_GAP_SECONDS * tick_rate
    for series in by_player.values():
        series.sort(key=lambda throw: throw["launchTick"])
        current = []
        for throw in series:
            if current and throw["launchTick"] - current[-1]["launchTick"] <= gap and all(
                    combo_spot(throw, other) for other in current) and stayed(current, throw, path):
                current.append(throw)
                continue
            if is_combo_set(current):
                combos.append(current)
            current = [throw]
        if is_combo_set(current):
            combos.append(current)
    return sorted(combos, key=lambda members: members[0]["launchTick"])


def combo_clip(members, tick_rate, geometry):
    """The clip of a combo: its throws, its cameras and the demo ranges of its parts. geometry is the map's
    MapGeometry, or None to place the 3/4 views without checking what they see."""
    from combo_cameras import plan_cameras

    first, last = members[0], members[-1]
    start = max(100 + tick_rate, first["launchTick"] - round(POV_LEAD_SECONDS * tick_rate))
    limit = max(throw["endTick"] for throw in members)
    pov_end = min(limit, last["launchTick"] + round(POV_TAIL_SECONDS * tick_rate))
    mode, cameras = plan_cameras(members, geometry, start, limit, round(VIEW_LEAD_SECONDS * tick_rate),
                                 round(VIEW_TAIL_SECONDS * tick_rate))
    parts = [{"name": "pov", "startTick": start, "endTick": pov_end}]
    parts += [{"name": "view", "startTick": camera["startTick"], "endTick": camera["endTick"], "camera": number}
              for number, camera in enumerate(cameras)]
    count = len(members)
    impact = [round(sum(throw["impact"][axis] for throw in members) / count, 2) for axis in range(3)]
    clip = {
        "kind": COMBO_KIND, "player": first["player"], "steamId": first["steamId"], "team": first["team"],
        "round": first["round"], "side": first.get("side", ""), "launch": first["launch"], "impact": impact,
        "launchTick": first["launchTick"], "lastLaunchTick": last["launchTick"],
        "activationTick": max(throw["activationTick"] for throw in members),
        "startTick": start, "endTick": max(part["endTick"] for part in parts),
        "estimated": any(throw["estimated"] for throw in members), "yaw": first["yaw"],
        # The keys of every throw, lit in the compilation titles while the thrower holds them.
        "lineup": {"controls": combined_controls(members)},
        "throws": [{key: throw[key] for key in THROW_FIELDS if key in throw} for throw in members],
        "combo": {"mode": mode, "cameras": cameras, "parts": parts},
        "duration": round(sum(part["endTick"] - part["startTick"] for part in parts) / tick_rate, 1),
    }
    if "roundLaunchSeconds" in first:
        clip["roundLaunchSeconds"] = first["roundLaunchSeconds"]
    # Demos whose source CS Demo Manager does not recognise are analysed as tournament demos: the capture needs it.
    if "analysisSource" in first:
        clip["analysisSource"] = first["analysisSource"]
    return clip


def combined_controls(members):
    """The keys used for any of the throws: directions, walk, crouch, jump, and the click of the first throw."""
    controls = [(throw.get("lineup") or {}).get("controls") or {} for throw in members]
    combined = {}
    directions = [key for key in ("W", "Q", "S", "D") if any(key in (item.get("directions") or ()) for item in controls)]
    if directions:
        combined["directions"] = directions
    for flag in ("walk", "crouch", "jump"):
        if any(item.get(flag) for item in controls):
            combined[flag] = True
    if mouse := next((item["mouse"] for item in controls if item.get("mouse")), None):
        combined["mouse"] = mouse
    return combined


def same_combo(members, combo):
    first = members[0]
    return (combo.get("round") == first["round"] and combo.get("player") == first["player"]
            and abs(combo.get("launchTick", -10_000) - first["launchTick"]) <= LAUNCH_TOLERANCE)


def is_combo(clip):
    return clip.get("kind") == COMBO_KIND and isinstance((clip.get("combo") or {}).get("parts"), list)


def is_team_setup(clip):
    """A combo of several players' grenades: its throws, then its victim's view, instead of landing cameras."""
    return is_combo(clip) and clip["combo"].get("mode") == TEAM_MODE


def team_part_index(clip, throw=None):
    """The position of a setup's part among its recorded parts: the part of the thrower of a throw (its index in
    the setup's throws), or the victim's when throw is None."""
    return next(index for index, part in enumerate(clip["combo"]["parts"])
                if (part["name"] == "victim" if throw is None else part.get("throw") == throw))


def combo_parts(clip):
    """The demo ranges recorded for a combo: the thrower's view, then each landing camera."""
    return [(part["startTick"], part["endTick"]) for part in clip["combo"]["parts"]]


def part_offsets(clip, tick_rate=64):
    """Where each part starts in the combo's video, in seconds, and how long it lasts."""
    offsets, at = [], 0.0
    for part in clip["combo"]["parts"]:
        length = (part["endTick"] - part["startTick"]) / tick_rate
        offsets.append((at, length))
        at += length
    return offsets
