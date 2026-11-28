"""CS2 map collision geometry, read from the game's own files, and line-of-sight tests on it.

Each map's VPK holds `maps/<map>/world_physics.vmdl_c`, a Source 2 resource whose PHYS block is a binary KeyValues3
(version 5) document compressed with Zstandard. 7-Zip decompresses the Zstandard frames. The convex hulls and the
triangle meshes of the solid world are turned into a grid of filled voxels, saved in `exports/.map-geometry/`. A
segment is blocked when one of the points sampled along it falls in a filled voxel.
"""

import math
import os
import re
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    import numpy as np
except ModuleNotFoundError:
    sys.path.append(str(Path(__file__).resolve().parent / ".local" / "throw-parser"))
    import numpy as np


GEOMETRY_FOLDER = ".map-geometry"
# Bump when the voxel grid changes: cached grids of another version are rebuilt.
GEOMETRY_VERSION = 1
VOXEL_SIZE = 12.0
# Collision groups and interactions that the camera sees through: player and grenade clips, triggers, sky, windows.
SEE_THROUGH = re.compile(r"clip|trigger|sky|window|water", re.I)
CS2_APP_FOLDER = Path("steamapps") / "common" / "Counter-Strike Global Offensive" / "game" / "csgo" / "maps"
KV3_V5 = 0x4B563305
# Types without data: null, true, false, 64-bit 0 and 1, double 0 and 1, and the 32-bit 0 and 1 of newer files.
CONSTANTS = {1: None, 13: True, 14: False, 15: 0, 16: 1, 17: 0.0, 18: 1.0, 26: 0, 27: 1}


def steam_libraries():
    """Steam library folders, from the Steam install in the registry and its libraryfolders.vdf."""
    roots = []
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            roots.append(Path(winreg.QueryValueEx(key, "SteamPath")[0]))
    except (ImportError, OSError):
        pass
    for variable in ("ProgramFiles(x86)", "ProgramFiles"):
        if folder := os.environ.get(variable):
            roots.append(Path(folder) / "Steam")
    libraries = []
    for root in roots:
        libraries.append(root)
        try:
            text = (root / "steamapps" / "libraryfolders.vdf").read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        libraries.extend(Path(path.replace("\\\\", "\\")) for path in re.findall(r'"path"\s+"([^"]+)"', text))
    return list(dict.fromkeys(libraries))


def map_vpk(map_name):
    for library in steam_libraries():
        vpk = library / CS2_APP_FOLDER / f"{map_name}.vpk"
        if vpk.is_file():
            return vpk
    return None


def read_vpk_file(vpk, wanted):
    """One file of a single-file VPK (version 1 or 2), whose data follows the directory tree."""
    with open(vpk, "rb") as source:
        signature, version, tree_size = struct.unpack("<III", source.read(12))
        if signature != 0x55AA1234 or version not in (1, 2):
            raise ValueError(f"VPK illisible · {vpk.name}")
        header = 28 if version == 2 else 12
        source.seek(header)
        tree = source.read(tree_size)
        position = 0

        def text():
            nonlocal position
            end = tree.index(b"\0", position)
            value = tree[position:end].decode("utf-8", errors="replace")
            position = end + 1
            return value

        while extension := text():
            while folder := text():
                while name := text():
                    _, preload, archive, offset, length, _ = struct.unpack_from("<IHHIIH", tree, position)
                    position += 18 + preload
                    if f"{folder}/{name}.{extension}" == wanted:
                        if archive != 0x7FFF:
                            raise ValueError(f"{wanted} est rangé dans une archive séparée.")
                        source.seek(header + tree_size + offset)
                        return source.read(length)
    raise ValueError(f"{wanted} absent de {vpk.name}")


def resource_block(data, name):
    _, _, _, block_offset, count = struct.unpack_from("<IHHII", data)
    position = 8 + block_offset
    for _ in range(count):
        block, offset, size = data[position:position + 4].decode("ascii", "replace"), *struct.unpack_from(
            "<II", data, position + 4)
        if block == name:
            start = position + 4 + offset
            return data[start:start + size]
        position += 12
    raise ValueError(f"Bloc {name} absent de la ressource.")


def zstd_decompress(frames, folder):
    """Each Zstandard frame decompressed by 7-Zip, which the archive import already needs."""
    from utility_video import seven_zip_command

    command = seven_zip_command()
    results = []
    for number, frame in enumerate(frames):
        source = Path(folder) / f"frame-{number}.zst"
        source.write_bytes(frame)
        result = subprocess.run([command, "e", "-so", "-y", source], capture_output=True, timeout=120,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if not result.stdout:
            raise ValueError("7-Zip n’a pas décompressé la géométrie de la carte.")
        results.append(result.stdout)
    return results


def align(value, size):
    return (value + size - 1) // size * size


class KV3Reader:
    """Binary KeyValues3, version 5: a first buffer with the string table and the values of auxiliary arrays, a
    second one with the object sizes, the values, the types and the blob sizes, then the blobs."""

    def __init__(self, block, folder):
        if struct.unpack_from("<I", block)[0] != KV3_V5:
            raise ValueError("Format KV3 non pris en charge.")
        fields = struct.unpack_from("<25I", block, 20)
        method = fields[0]
        bytes0, ints0, doubles0, types = fields[2], fields[3], fields[4], fields[5]
        compressed_total, blob_count = fields[8], fields[9]
        shorts0 = fields[11]
        size0, packed0, size1, packed1 = fields[13:17]
        bytes1, shorts1, ints1, doubles1 = fields[17:21]
        objects = fields[22]
        if method != 2:
            raise ValueError("Compression KV3 non prise en charge.")
        data = block[120:]
        packed_blobs = compressed_total - packed0 - packed1
        frames = [data[:packed0], data[packed0:packed0 + packed1]]
        if blob_count:
            frames.append(data[packed0 + packed1:packed0 + packed1 + packed_blobs])
        buffers = zstd_decompress(frames, folder)
        first, second = buffers[0], buffers[1]
        if len(first) != size0 or len(second) != size1:
            raise ValueError("Géométrie de la carte incomplète.")
        self.blobs = buffers[2] if blob_count else b""

        # First buffer: strings, then shorts, ints (the first one counts the strings) and doubles.
        offset = align(bytes0, 4)
        self.aux_shorts = struct.unpack_from(f"<{shorts0}h", first, offset)
        offset = align(offset + 2 * shorts0, 4)
        aux_ints = struct.unpack_from(f"<{ints0}i", first, offset)
        offset = align(offset + 4 * ints0, 8)
        self.aux_doubles = first[offset:offset + 8 * doubles0]
        count = aux_ints[0] if aux_ints else 0
        self.strings, position = [], 0
        for _ in range(count):
            end = first.index(b"\0", position)
            self.strings.append(first[position:end].decode("utf-8", errors="replace"))
            position = end + 1
        self.aux_bytes = first[position:bytes0]
        self.aux_ints = aux_ints[1:]
        self.aux_cursor = {"bytes": 0, "shorts": 0, "ints": 0, "doubles": 0}

        # Second buffer.
        self.sizes = struct.unpack_from(f"<{objects}I", second, 0)
        offset = 4 * objects
        self.bytes = second[offset:offset + bytes1]
        offset = align(offset + bytes1, 4)
        self.shorts = second[offset:offset + 2 * shorts1]
        offset = align(offset + 2 * shorts1, 4)
        self.ints = second[offset:offset + 4 * ints1]
        offset = align(offset + 4 * ints1, 8)
        self.doubles = second[offset:offset + 8 * doubles1]
        offset += 8 * doubles1
        self.types = second[offset:offset + types]
        offset += types
        self.blob_sizes = struct.unpack_from(f"<{blob_count}I", second, offset)
        self.cursor = {"sizes": 0, "bytes": 0, "shorts": 0, "ints": 0, "doubles": 0, "types": 0, "blobs": 0,
                       "blob": 0}

    def take(self, name, fmt, size, buffer):
        position = self.cursor[name]
        self.cursor[name] = position + size
        return struct.unpack_from(fmt, buffer, position)[0]

    def aux(self, kind):
        position = self.aux_cursor[kind]
        self.aux_cursor[kind] = position + 1
        if kind == "bytes":
            return self.aux_bytes[position]
        if kind == "shorts":
            return self.aux_shorts[position]
        if kind == "ints":
            return self.aux_ints[position]
        return struct.unpack_from("<d", self.aux_doubles, 8 * position)[0]

    def byte(self):
        return self.take("bytes", "<B", 1, self.bytes)

    def int(self, fmt="<i"):
        return self.take("ints", fmt, 4, self.ints)

    def kind(self):
        value = self.types[self.cursor["types"]]
        self.cursor["types"] += 1
        if value & 0x80:
            value &= 0x7F
            self.cursor["types"] += 1
        return value

    def string(self, index):
        return self.strings[index] if 0 <= index < len(self.strings) else ""

    def value(self, kind, auxiliary=False):
        if kind in CONSTANTS:
            return CONSTANTS[kind]
        if auxiliary:
            if kind in (2, 23):
                return self.aux("bytes")
            if kind in (20, 21):
                return self.aux("shorts")
            if kind in (11, 12, 19):
                return self.aux("ints")
            if kind in (3, 4, 5):
                return self.aux("doubles")
            raise ValueError(f"Type KV3 auxiliaire inconnu · {kind}")
        if kind == 2:
            return bool(self.byte())
        if kind == 23:
            return self.byte()
        if kind in (3, 4, 5):
            return self.take("doubles", {3: "<q", 4: "<Q", 5: "<d"}[kind], 8, self.doubles)
        if kind == 6:
            return self.string(self.int())
        if kind == 7:
            size = self.blob_sizes[self.cursor["blob"]]
            self.cursor["blob"] += 1
            start = self.cursor["blobs"]
            self.cursor["blobs"] = start + size
            return self.blobs[start:start + size]
        if kind == 8:
            return [self.value(self.kind()) for _ in range(self.int())]
        if kind == 9:
            count = self.sizes[self.cursor["sizes"]]
            self.cursor["sizes"] += 1
            result = {}
            for _ in range(count):
                key = self.string(self.int())
                result[key] = self.value(self.kind())
            return result
        if kind in (10, 24, 25):
            count = self.int() if kind == 10 else self.byte()
            subtype = self.kind()
            return [self.value(subtype, auxiliary=kind == 25) for _ in range(count)]
        if kind in (11, 12):
            return self.int("<i" if kind == 11 else "<I")
        if kind == 19:
            return self.take("ints", "<f", 4, self.ints)
        if kind in (20, 21):
            return self.take("shorts", "<h" if kind == 20 else "<H", 2, self.shorts)
        raise ValueError(f"Type KV3 inconnu · {kind}")

    def document(self):
        return self.value(self.kind())


def hull_triangles(hull):
    """Fan triangles of each face of a convex hull, from its half-edges."""
    positions = hull.get("m_VertexPositions") or b""
    if not positions:
        positions = hull.get("m_Vertices") or b""
    edges, faces = hull.get("m_Edges") or b"", hull.get("m_Faces") or b""
    if not positions or not edges or not faces or len(positions) % 12:
        return np.empty((0, 3, 3), np.float32)
    points = np.frombuffer(positions, np.float32).reshape(-1, 3)
    half = np.frombuffer(edges, np.uint8).reshape(-1, 4)
    triangles = []
    for start in faces:
        loop, edge = [], start
        for _ in range(len(half)):
            loop.append(half[edge, 2])
            edge = half[edge, 0]
            if edge == start:
                break
        for second, third in zip(loop[1:-1], loop[2:]):
            triangles.append((loop[0], second, third))
    if not triangles:
        return np.empty((0, 3, 3), np.float32)
    indices = np.array(triangles, np.int64)
    indices = indices[(indices < len(points)).all(axis=1)]
    return points[indices]


def mesh_triangles(mesh):
    vertices, triangles = mesh.get("m_Vertices") or b"", mesh.get("m_Triangles") or b""
    if not vertices or not triangles or len(vertices) % 12 or len(triangles) % 12:
        return np.empty((0, 3, 3), np.float32)
    points = np.frombuffer(vertices, np.float32).reshape(-1, 3)
    indices = np.frombuffer(triangles, np.int32).reshape(-1, 3)
    indices = indices[((indices >= 0) & (indices < len(points))).all(axis=1)]
    return points[indices]


def solid_attributes(document):
    """Indices of the collision attributes that block the view."""
    solid = set()
    for index, attribute in enumerate(document.get("m_collisionAttributes") or []):
        names = [attribute.get("m_CollisionGroupString") or "", *(attribute.get("m_InteractAsStrings") or [])]
        if not any(SEE_THROUGH.search(name) for name in names if isinstance(name, str)):
            solid.add(index)
    return solid


def world_triangles(map_name, folder):
    """Every triangle of the map's solid world, as an (N, 3, 3) float32 array in game units."""
    vpk = map_vpk(map_name)
    if vpk is None:
        raise ValueError(f"Carte {map_name} introuvable dans CS2.")
    resource = read_vpk_file(vpk, f"maps/{map_name}/world_physics.vmdl_c")
    document = KV3Reader(resource_block(resource, "PHYS"), folder).document()
    solid = solid_attributes(document)
    pieces = []
    for part in document.get("m_parts") or []:
        shape = part.get("m_rnShape") or {}
        for hull in shape.get("m_hulls") or []:
            if hull.get("m_nCollisionAttributeIndex", 0) in solid:
                pieces.append(hull_triangles(hull.get("m_Hull") or {}))
        for mesh in shape.get("m_meshes") or []:
            if mesh.get("m_nCollisionAttributeIndex", 0) in solid:
                pieces.append(mesh_triangles(mesh.get("m_Mesh") or {}))
    pieces = [piece for piece in pieces if len(piece)]
    if not pieces:
        raise ValueError(f"Aucune géométrie lue pour {map_name}.")
    return np.concatenate(pieces).astype(np.float32)


def voxelize(triangles, size=VOXEL_SIZE):
    """Marks every voxel that a triangle crosses, from points spread over each triangle closer than half a voxel."""
    low = triangles.reshape(-1, 3).min(axis=0) - 2 * size
    high = triangles.reshape(-1, 3).max(axis=0) + 2 * size
    shape = np.ceil((high - low) / size).astype(np.int64) + 1
    grid = np.zeros(shape, dtype=bool)
    a, b, c = triangles[:, 0].astype(np.float64), triangles[:, 1].astype(np.float64), triangles[:, 2].astype(np.float64)
    longest = np.max([np.linalg.norm(b - a, axis=1), np.linalg.norm(c - b, axis=1), np.linalg.norm(a - c, axis=1)],
                     axis=0)
    steps = np.maximum(1, np.ceil(longest / (size * 0.5))).astype(np.int64)
    for count in np.unique(steps):
        chosen = np.nonzero(steps == count)[0]
        u, v = np.meshgrid(np.arange(count + 1), np.arange(count + 1), indexing="ij")
        keep = u + v <= count
        u, v = u[keep] / count, v[keep] / count
        # Points of these triangles in batches, so a few huge triangles do not fill the memory.
        batch = max(1, 2_000_000 // len(u))
        for first in range(0, len(chosen), batch):
            group = chosen[first:first + batch]
            points = (a[group, None, :] + (b[group] - a[group])[:, None, :] * u[None, :, None]
                      + (c[group] - a[group])[:, None, :] * v[None, :, None]).reshape(-1, 3)
            cells = np.floor((points - low) / size).astype(np.int64)
            grid[cells[:, 0], cells[:, 1], cells[:, 2]] = True
    return grid, low


class MapGeometry:
    def __init__(self, grid, origin, size=VOXEL_SIZE):
        self.grid, self.origin, self.size = grid, np.asarray(origin, np.float64), size
        self.shape = np.array(grid.shape)

    def solid(self, points):
        cells = np.floor((np.asarray(points, np.float64) - self.origin) / self.size).astype(np.int64)
        inside = ((cells >= 0) & (cells < self.shape)).all(axis=-1)
        result = np.zeros(cells.shape[:-1], dtype=bool)
        chosen = cells[inside]
        result[inside] = self.grid[chosen[..., 0], chosen[..., 1], chosen[..., 2]]
        return result

    def clear(self, starts, ends, margin_start=0.0, margin_end=24.0):
        """For each segment, True when nothing solid lies between its ends (each end's margin is ignored: a camera
        target sits next to the floor or a wall)."""
        starts, ends = np.atleast_2d(np.asarray(starts, np.float64)), np.atleast_2d(np.asarray(ends, np.float64))
        vectors = ends - starts
        lengths = np.linalg.norm(vectors, axis=1)
        step = self.size * 0.5
        count = int(np.ceil(lengths.max() / step)) + 1 if len(lengths) else 1
        fractions = np.linspace(0, 1, count)
        distances = fractions[None, :] * lengths[:, None]
        points = starts[:, None, :] + vectors[:, None, :] * fractions[None, :, None]
        checked = (distances >= margin_start) & (distances <= lengths[:, None] - margin_end)
        return ~(self.solid(points) & checked).any(axis=1)

    def floor_below(self, point, depth=4000.0):
        """The height of the first solid voxel under a point, or None."""
        x, y, z = point
        heights = np.arange(z, z - depth, -self.size * 0.5)
        hits = self.solid(np.stack([np.full_like(heights, x), np.full_like(heights, y), heights], axis=1))
        return float(heights[np.argmax(hits)]) if hits.any() else None

    def ceiling_above(self, point, height=4000.0):
        x, y, z = point
        heights = np.arange(z, z + height, self.size * 0.5)
        hits = self.solid(np.stack([np.full_like(heights, x), np.full_like(heights, y), heights], axis=1))
        return float(heights[np.argmax(hits)]) if hits.any() else None


_loaded = {}


def load_geometry(map_name, output):
    """The map's voxel grid, read from the cache in exports/.map-geometry or built from the game's files. None when
    the map or its geometry cannot be read: the combo views then stay above each utility."""
    if map_name in _loaded:
        return _loaded[map_name]
    geometry = None
    try:
        vpk = map_vpk(map_name)
        if vpk is not None:
            info = vpk.stat()
            folder = Path(output) / GEOMETRY_FOLDER
            cache = folder / f"{map_name}-v{GEOMETRY_VERSION}-{info.st_size}-{int(info.st_mtime)}.npz"
            if cache.is_file():
                data = np.load(cache)
                grid = np.unpackbits(data["bits"])[:int(np.prod(data["shape"]))].reshape(data["shape"]).astype(bool)
                geometry = MapGeometry(grid, data["origin"], float(data["size"]))
            else:
                folder.mkdir(parents=True, exist_ok=True)
                with tempfile.TemporaryDirectory(prefix=".geometry-", dir=folder) as temp:
                    triangles = world_triangles(map_name, temp)
                grid, origin = voxelize(triangles)
                for old in folder.glob(f"{map_name}-v*.npz"):
                    old.unlink(missing_ok=True)
                temporary = cache.with_name(f".{cache.stem}.tmp.npz")
                np.savez_compressed(temporary, bits=np.packbits(grid), shape=np.array(grid.shape), origin=origin,
                                    size=np.array(VOXEL_SIZE))
                temporary.replace(cache)
                geometry = MapGeometry(grid, origin)
    except (OSError, ValueError, KeyError, IndexError, TypeError, struct.error, subprocess.SubprocessError) as error:
        from job_log import current_job_log
        if logger := current_job_log():
            logger.warning("Géométrie indisponible pour %s · %s", map_name, error, exc_info=True)
        geometry = None
    _loaded[map_name] = geometry
    return geometry


def look_angles(source, target):
    """CS2 view angles (pitch down positive, yaw) from source towards target, in degrees."""
    dx, dy, dz = (target[0] - source[0]), (target[1] - source[1]), (target[2] - source[2])
    return math.degrees(math.atan2(-dz, math.hypot(dx, dy))), math.degrees(math.atan2(dy, dx))
