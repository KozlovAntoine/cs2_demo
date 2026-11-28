"""The fixed cameras that show where a combo's utilities land.

One camera that sees every utility arrive is searched around the landings, in the map geometry, at most
SHARED_VIEW_MAX_HEIGHT above the highest one. Without it, each utility gets a camera from above at three quarters,
on the far side, facing the thrower. Every camera faces the trajectories, so the grenades fly towards it. The
landings stay in the middle of the picture, which a vertical 9:16 compilation
keeps.
"""

import math
import sys
from pathlib import Path

try:
    import numpy as np
except ModuleNotFoundError:
    sys.path.append(str(Path(__file__).resolve().parent / ".local" / "throw-parser"))
    import numpy as np


# The shared camera stays at most this high above the highest landing (game units, 300 = 7.6 m). Too high, the
# utilities look tiny: lower it when the angle is too high, raise it when combos fall back to the 3/4 views.
SHARED_VIEW_MAX_HEIGHT = 300.0
SHARED_VIEW_MIN_HEIGHT = 16.0
SHARED_VIEW_DISTANCES = (300, 360, 430, 520, 620, 740, 880, 1040, 1220)
SHARED_VIEW_PITCHES = (8, 12, 16, 20, 25, 30, 36, 44, 52, 60)
# The look-down angle preferred, in degrees: nearly level, facing the grenades as they arrive.
SHARED_VIEW_PITCH = 15
# The 3/4 view of a single utility: above it, on the far side, facing the thrower. Under a roof, the search goes
# down and closer until the camera sees the utility.
SPLIT_VIEW_DISTANCES = (400, 330, 480, 270, 560, 210, 160, 120)
SPLIT_VIEW_PITCHES = (55, 48, 62, 40, 70, 32, 24, 16, 8)
SPLIT_VIEW_BEST = (400, 55)
# Last resort: on the grenade's own path, at least this far back from where it landed.
FLIGHT_VIEW_DISTANCE = 160
AZIMUTH_STEP = 15
FOV = 90
# What stays in a vertical 9:16 compilation, which keeps the middle half of the 16:9 game: the landings must sit
# within these angles of the middle of the picture.
FIT_HORIZONTAL_DEGREES = 26
FIT_VERTICAL_DEGREES = 28
# Points that show each utility: the middle of a smoke cloud and around it, the fire on the floor, the flash or HE
# burst. A utility is seen when half of its points are.
SMOKE_POINTS = ((0, 0, 56), (70, 0, 48), (-70, 0, 48), (0, 70, 48), (0, -70, 48), (0, 0, 110))
FIRE_POINTS = ((0, 0, 20), (55, 0, 16), (-55, 0, 16), (0, 55, 16), (0, -55, 16))
BURST_POINTS = ((0, 0, 8),)
VISIBLE_SHARE = 0.5
# The edges of what each utility fills once it is out: the whole smoke cloud and the whole fire must fit in the
# picture, not only their middle.
SMOKE_EXTENT = ((0, 0, 60), (150, 0, 60), (-150, 0, 60), (0, 150, 60), (0, -150, 60), (0, 0, 150), (0, 0, 0))
FIRE_EXTENT = ((0, 0, 20), (120, 0, 20), (-120, 0, 20), (0, 120, 20), (0, -120, 20), (0, 0, 70))
BURST_EXTENT = ((0, 0, 8),)
# Room around the camera, so it does not stand against a wall.
CAMERA_CLEARANCE = 20
# Nothing close may block the middle of the picture (a crate, a pillar): rays spread over what the 9:16 frame keeps
# must stay clear over the first half of the way to the landings.
FOREGROUND_HORIZONTAL = (-28, -14, 0, 14, 28)
FOREGROUND_VERTICAL = (-8, 0, 8, 16)
FOREGROUND_REACH = 0.5
FOREGROUND_CLEAR_SHARE = 0.85


def target_points(throw):
    offsets = {"smoke": SMOKE_POINTS, "molo": FIRE_POINTS}.get(throw["kind"], BURST_POINTS)
    x, y, z = throw["impact"]
    return np.array([(x + dx, y + dy, z + dz) for dx, dy, dz in offsets], np.float64)


def extent_points(throw):
    offsets = {"smoke": SMOKE_EXTENT, "molo": FIRE_EXTENT}.get(throw["kind"], BURST_EXTENT)
    x, y, z = throw["impact"]
    return np.array([(x + dx, y + dy, z + dz) for dx, dy, dz in offsets], np.float64)


def view_angles(camera, target):
    """CS2 view angles in degrees, pitch positive downwards, from camera towards target."""
    dx, dy, dz = (target[0] - camera[0], target[1] - camera[1], target[2] - camera[2])
    return math.degrees(math.atan2(-dz, math.hypot(dx, dy))), math.degrees(math.atan2(dy, dx))


def angles_from_axis(camera, aim, points):
    """Horizontal and vertical angles, in degrees, of each point seen from the camera looking at aim."""
    forward = np.asarray(aim, np.float64) - camera
    forward /= np.linalg.norm(forward)
    right = np.cross(forward, (0, 0, 1))
    right /= np.linalg.norm(right) or 1
    up = np.cross(right, forward)
    vectors = np.asarray(points, np.float64) - camera
    depth = vectors @ forward
    return np.degrees(np.arctan2(vectors @ right, depth)), np.degrees(np.arctan2(vectors @ up, depth)), depth


def camera_is_free(geometry, position):
    offsets = np.array([(0, 0, 0), (CAMERA_CLEARANCE, 0, 0), (-CAMERA_CLEARANCE, 0, 0), (0, CAMERA_CLEARANCE, 0),
                        (0, -CAMERA_CLEARANCE, 0), (0, 0, CAMERA_CLEARANCE), (0, 0, -CAMERA_CLEARANCE)], np.float64)
    if geometry.solid(position + offsets).any():
        return False
    # Above the map, not out in the void around it.
    return geometry.floor_below(position) is not None


def foreground_clear(geometry, camera, aim):
    """True when the near half of the view, over the part a 9:16 frame keeps, is open."""
    forward = np.asarray(aim, np.float64) - camera
    reach = np.linalg.norm(forward) * FOREGROUND_REACH
    forward /= np.linalg.norm(forward)
    right = np.cross(forward, (0, 0, 1))
    right /= np.linalg.norm(right) or 1
    up = np.cross(right, forward)
    ends = []
    for horizontal in FOREGROUND_HORIZONTAL:
        for vertical in FOREGROUND_VERTICAL:
            direction = (forward + right * math.tan(math.radians(horizontal)) + up * math.tan(math.radians(vertical)))
            ends.append(camera + direction / np.linalg.norm(direction) * reach)
    ends = np.array(ends)
    clear = geometry.clear(np.repeat(camera[None, :], len(ends), axis=0), ends, margin_start=CAMERA_CLEARANCE,
                           margin_end=0)
    return clear.mean() >= FOREGROUND_CLEAR_SHARE


def visible_shares(geometry, camera, groups):
    """For each group of target points, the share seen from the camera."""
    points = np.concatenate(groups)
    clear = geometry.clear(np.repeat(camera[None, :], len(points), axis=0), points, margin_start=CAMERA_CLEARANCE,
                           margin_end=20)
    shares, start = [], 0
    for group in groups:
        shares.append(float(clear[start:start + len(group)].mean()))
        start += len(group)
    return shares


def candidates(center, base_azimuth, distances, pitches):
    """Camera positions around center: (degrees away from base_azimuth, distance, pitch, position)."""
    for distance in distances:
        for pitch in pitches:
            for step in range(0, 181, AZIMUTH_STEP):
                for sign in ((1,) if step in (0, 180) else (1, -1)):
                    azimuth = math.radians(base_azimuth + sign * step)
                    flat = distance * math.cos(math.radians(pitch))
                    yield step, distance, pitch, center + np.array([
                        flat * math.cos(azimuth), flat * math.sin(azimuth), distance * math.sin(math.radians(pitch))])


def facing_side(launch, center):
    """The direction from the landings away from the thrower, in degrees: a camera there faces the trajectories and
    sees the grenades come towards it."""
    return math.degrees(math.atan2(center[1] - launch[1], center[0] - launch[0]))


def rounded(values):
    return [round(float(value), 1) for value in values]


def shared_view(members, geometry):
    """One camera that sees every utility arrive, or None. The lowest and closest one wins, facing the thrower when
    possible."""
    groups = [target_points(throw) for throw in members]
    mains = np.array([group[0] for group in groups])
    extents = np.concatenate([extent_points(throw) for throw in members])
    # Aimed at the middle of everything the utilities fill.
    center = (extents.min(axis=0) + extents.max(axis=0)) / 2
    highest = mains[:, 2].max()
    base = facing_side(members[0]["launch"], center)
    ranked = []
    for step, distance, pitch, camera in candidates(center, base, SHARED_VIEW_DISTANCES, SHARED_VIEW_PITCHES):
        height = camera[2] - highest
        if not SHARED_VIEW_MIN_HEIGHT <= height <= SHARED_VIEW_MAX_HEIGHT:
            continue
        horizontal, vertical, depth = angles_from_axis(camera, center, extents)
        if (depth <= 0).any() or (abs(horizontal) > FIT_HORIZONTAL_DEGREES).any() \
                or (abs(vertical) > FIT_VERTICAL_DEGREES).any():
            continue
        # Close, low, facing the thrower, and a little from above so the utilities do not hide each other.
        ranked.append((distance / 1000 + height / 1200 + step / 180 * 0.8 + abs(pitch - SHARED_VIEW_PITCH) / 80,
                       camera, height))
    ranked.sort(key=lambda entry: entry[0])
    # The best placed camera that is in the open and sees every utility.
    best = next((entry for entry in ranked if camera_is_free(geometry, entry[1])
                 and min(visible_shares(geometry, entry[1], groups)) >= VISIBLE_SHARE
                 and foreground_clear(geometry, entry[1], center)), None)
    if best is None:
        return None
    _, camera, height = best
    return {"position": rounded(camera), "aim": rounded(center), "height": round(float(height), 1)}


def flight_view(throw, group, geometry):
    """A camera on the grenade's path, just before it lands: the grenade went through there, so the camera is in
    the open and sees the landing."""
    flight = throw.get("flight") or []
    center = group[0]
    for sample in reversed(flight):
        point = np.array(sample[1:4], np.float64)
        if np.linalg.norm(point - center) < FLIGHT_VIEW_DISTANCE:
            continue
        for lift in (32, 16, 0):
            camera = point + (0, 0, lift)
            if camera_is_free(geometry, camera) and visible_shares(geometry, camera, [group])[0] >= VISIBLE_SHARE:
                return camera
    return None


def split_view(throw, launch, geometry):
    """A camera above one utility at three quarters, facing the thrower. Under a roof it comes down
    until it sees the utility, then it falls back to the grenade's path. Without geometry, the camera takes the
    usual distance and angle."""
    group = target_points(throw)
    center = group[0]
    base = facing_side(launch, center)
    chosen = None
    if geometry is not None:
        best_distance, best_pitch = SPLIT_VIEW_BEST
        ranked = sorted(((step / 180 + abs(distance - best_distance) / 800 + abs(pitch - best_pitch) / 60, camera)
                         for step, distance, pitch, camera in
                         candidates(center, base, SPLIT_VIEW_DISTANCES, SPLIT_VIEW_PITCHES)), key=lambda entry: entry[0])
        chosen = next((camera for _, camera in ranked if camera_is_free(geometry, camera)
                       and visible_shares(geometry, camera, [group])[0] >= VISIBLE_SHARE), None)
        if chosen is None:
            chosen = flight_view(throw, group, geometry)
    if chosen is None:
        distance, pitch = SPLIT_VIEW_BEST
        flat = distance * math.cos(math.radians(pitch))
        chosen = center + np.array([flat * math.cos(math.radians(base)), flat * math.sin(math.radians(base)),
                                    distance * math.sin(math.radians(pitch))])
    return {"position": rounded(chosen), "aim": rounded(center), "height": round(float(chosen[2] - center[2]), 1)}


def camera_entry(view, start, end, throws):
    pitch, yaw = view_angles(view["position"], view["aim"])
    return {**view, "pitch": round(pitch, 2), "yaw": round(yaw, 2), "fov": FOV, "startTick": start, "endTick": end,
            "throws": throws}


def plan_cameras(members, geometry, start, limit, lead, tail):
    """("shared", [one camera]) or ("split", [one camera per utility, in detonation order]), each camera from lead
    ticks before its first detonation to tail ticks after its last one."""
    ordered = sorted(range(len(members)), key=lambda index: members[index]["activationTick"])
    shared = shared_view(members, geometry) if geometry is not None else None
    if shared:
        return "shared", [camera_entry(shared, max(start, members[ordered[0]]["activationTick"] - lead),
                                       min(limit, members[ordered[-1]]["activationTick"] + tail), ordered)]
    return "split", [camera_entry(split_view(members[index], members[0]["launch"], geometry),
                                  max(start, members[index]["activationTick"] - lead),
                                  min(limit, members[index]["activationTick"] + tail), [index]) for index in ordered]
