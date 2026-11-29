"""Team grenade setups: two players or more of one team throwing HE grenades at the same spot, nearly together, so
that the same enemy takes several of them ("double nade").

A setup is HE grenades of one side in one round, from different players, that explode at most 1.5 s and 8 m from
the first one, and at least one enemy hit by two of them or more. That enemy is the setup's victim: the one killed
first, otherwise the one hit by the most grenades, then the most damaged.

A setup is a combo (kind "combo", mode "team"), recorded in parts, in this order:
- each thrower but the last one: their point of view, from 3 s before their throw to 0.5 s after it;
- the last thrower: their point of view from 3 s before the throw, then the camera follows the grenade until 1 s
  after the last explosion;
- the victim: their point of view from 1 s before the first grenade hits them to 1 s after their death, or 1.5 s
  after the last hit when they survive.
Each grenade of a setup is also a normal throw, indexed, scored and captured on its own like any other.
"""

import math

from enemy_pov import DAMAGE_WEAPONS, DAMAGE_WINDOW_SECONDS, damage_victims, player_names, read_kills
from utility_combos import COMBO_KIND, TEAM_MODE


SETUP_KINDS = ("he",)
SETUP_GAP_SECONDS = 1.5
# 0.0254 m per game unit.
SETUP_SPREAD_UNITS = 8.0 / 0.0254
SETUP_MIN_PLAYERS = 2
SETUP_MIN_HITS = 2
THROWER_LEAD_SECONDS = 3.0
THROWER_TAIL_SECONDS = 0.5
FOLLOW_TAIL_SECONDS = 1.0
VICTIM_LEAD_SECONDS = 1.0
VICTIM_HOLD_SECONDS = 1.5
AFTER_KILL_SECONDS = 1.0
# A kill by the thrower's team this soon after the last hit counts as the setup's, like CS2's own assists.
KILL_FOLLOW_SECONDS = 4
THROW_FIELDS = ("kind", "launch", "impact", "launchTick", "activationTick", "estimated", "startTick", "endTick",
                "lineup", "player", "team", "steamId")


def setup_groups(throws, tick_rate):
    """HE grenades of one side in one round, from different players, exploding close to the first one."""
    grenades = sorted((throw for throw in throws if throw["kind"] in SETUP_KINDS and not throw["estimated"]),
                      key=lambda throw: throw["activationTick"])
    gap = SETUP_GAP_SECONDS * tick_rate
    used, groups = set(), []
    for index, first in enumerate(grenades):
        if id(first) in used:
            continue
        group = [first]
        for other in grenades[index + 1:]:
            if other["activationTick"] - first["activationTick"] > gap:
                break
            if (id(other) in used or other["round"] != first["round"] or other["side"] != first["side"]
                    or any(other["steamId"] == member["steamId"] for member in group)):
                continue
            if math.dist(other["impact"], first["impact"]) <= SETUP_SPREAD_UNITS:
                group.append(other)
        if len(group) >= SETUP_MIN_PLAYERS:
            groups.append(group)
            used.update(id(member) for member in group)
    return groups


def setup_kill(kills, victim, side, first, last, tick_rate):
    """The victim's death by the throwers' team, from the first hit to a few seconds after the last one."""
    follow = round(KILL_FOLLOW_SECONDS * tick_rate)
    return next((kill for kill in kills.get(victim, ()) if first - 2 <= kill["tick"] <= last + follow
                 and kill["killerSide"] == side), None)


def setup_victim(group, damages, kills, names, tick_rate):
    """The enemy hit by the most grenades of the group, the one killed first among them, or None when no enemy took
    two of them."""
    window = round(DAMAGE_WINDOW_SECONDS["he"] * tick_rate)
    hits = {}
    for index, throw in enumerate(group):
        for tick, weapon, victim, damage in damages.get(throw["steamId"], ()):
            if (weapon in DAMAGE_WEAPONS["he"] and damage > 0 and victim != throw["steamId"]
                    and throw["activationTick"] - 2 <= tick <= throw["activationTick"] + window):
                hits.setdefault(victim, []).append((tick, index, damage))
    candidates = []
    for victim, events in hits.items():
        grenades = {index for _, index, _ in events}
        if len(grenades) < SETUP_MIN_HITS:
            continue
        first, last = min(tick for tick, _, _ in events), max(tick for tick, _, _ in events)
        kill = setup_kill(kills, victim, group[0]["side"], first, last, tick_rate)
        candidates.append({
            "steamId": victim, "player": names.get(victim) or victim, "firstHit": first, "lastHit": last,
            "hits": len(grenades), "damage": sum(damage for _, _, damage in events),
            "killTick": kill["tick"] if kill else None, "weapon": kill["weapon"] if kill else None,
        })
    if not candidates:
        return None
    return min(candidates, key=lambda victim: (victim["killTick"] is None, victim["killTick"] or 0, -victim["hits"],
                                               -victim["damage"]))


def detect_setups(folder, demo, throws, tick_rate):
    """The setups of an analysed demo, [(throws in throw order, victim)], from the analyser's CSV files."""
    groups = setup_groups(throws, tick_rate)
    if not groups:
        return []
    damages, kills, names = damage_victims(folder, demo), read_kills(folder, demo), player_names(folder, demo)
    setups = []
    for group in groups:
        if victim := setup_victim(group, damages, kills, names, tick_rate):
            setups.append((sorted(group, key=lambda throw: throw["launchTick"]), victim))
    return sorted(setups, key=lambda setup: setup[0][0]["launchTick"])


def setup_clip(members, victim, tick_rate):
    """The clip of a setup: its throws, its victim and the demo ranges of its parts."""
    floor = 100 + tick_rate
    lead, tail = round(THROWER_LEAD_SECONDS * tick_rate), round(THROWER_TAIL_SECONDS * tick_rate)
    parts = [{"name": "throw", "throw": index, "startTick": max(floor, throw["launchTick"] - lead),
              "endTick": throw["launchTick"] + tail} for index, throw in enumerate(members[:-1])]
    last = members[-1]
    explosion = max(throw["activationTick"] for throw in members)
    parts.append({"name": "follow", "throw": len(members) - 1, "startTick": max(floor, last["launchTick"] - lead),
                  "endTick": explosion + round(FOLLOW_TAIL_SECONDS * tick_rate)})
    if victim["killTick"] is not None:
        victim_end = victim["killTick"] + round(AFTER_KILL_SECONDS * tick_rate)
    else:
        victim_end = victim["lastHit"] + round(VICTIM_HOLD_SECONDS * tick_rate)
    # A throw's clip stops 3 s after its explosion, earlier only where the demo ends.
    limit = max(throw["endTick"] for throw in members)
    if limit < explosion + 3 * tick_rate:
        victim_end = min(victim_end, limit)
    parts.append({"name": "victim", "startTick": victim["firstHit"] - round(VICTIM_LEAD_SECONDS * tick_rate),
                  "endTick": victim_end})
    first = members[0]
    count = len(members)
    clip = {
        "kind": COMBO_KIND, "player": first["player"], "steamId": first["steamId"], "team": first["team"],
        "round": first["round"], "side": first.get("side", ""), "launch": first["launch"],
        "impact": [round(sum(throw["impact"][axis] for throw in members) / count, 2) for axis in range(3)],
        "launchTick": first["launchTick"], "activationTick": explosion,
        "startTick": parts[0]["startTick"], "endTick": max(part["endTick"] for part in parts), "estimated": False,
        # The followed grenade, for the camera; removed from the library like a throw's.
        "flight": last["flight"], "yaw": last["yaw"],
        # Each thrower's keys are timed from the start of their own part (throw_inputs.add_held_keys).
        "throws": [{key: dict(throw[key]) if key == "lineup" else throw[key] for key in THROW_FIELDS if key in throw}
                   | {"startTick": part["startTick"]} for throw, part in zip(members, parts)],
        "combo": {"mode": TEAM_MODE, "parts": parts, "victim": {
            key: victim[key] for key in ("player", "steamId", "hits", "damage", "weapon")} | {
            "killed": victim["killTick"] is not None}},
        "duration": round(sum(part["endTick"] - part["startTick"] for part in parts) / tick_rate, 1),
    }
    if "roundLaunchSeconds" in first:
        clip["roundLaunchSeconds"] = first["roundLaunchSeconds"]
    if "analysisSource" in first:
        clip["analysisSource"] = first["analysisSource"]
    return clip
