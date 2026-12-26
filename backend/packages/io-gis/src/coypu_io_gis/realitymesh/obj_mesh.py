"""The reader of a mesh in an `.obj` file with its `.mtl` libraries and pictures (T-319).

The file is read in blocks, and the lines of a kind together, so that millions of them take seconds. It takes
the vertices, the picture coordinates, the faces (a polygon as a fan of triangles) and the materials' names;
normals, groups and colours of single vertices are passed over. A library and every picture must lie in the
mesh's own folder.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from coypu_io_gis.realitymesh.raw import (
    GREY,
    MAX_MATERIALS,
    MAX_PICTURES,
    Look,
    Picture,
    RawMesh,
    check_file,
    check_triangles,
    check_vertices,
    checked_uvs,
    refuse,
)
from coypu_kernel.messages import MessageError

BLOCK_BYTES = 16 * 1024 * 1024
HEAD_BYTES = 1024 * 1024  # the libraries are named here: a check of a linked file reads no more
MAX_LINE_BYTES = 1024 * 1024
MAX_LIBRARY_BYTES = 16 * 1024 * 1024
MAX_LIBRARIES = 100
PICTURE_SUFFIXES = (".jpg", ".jpeg", ".png")
_SPACE = (32, 9)
_VERTEX, _UV, _FACE, _OTHER, _SKIP = 0, 1, 2, 3, 4
_INDENTED = re.compile(rb"(?m)^[ \t]+")
_OPTION_VALUES = {
    "-blendu": 1, "-blendv": 1, "-boost": 1, "-mm": 2, "-o": 3, "-s": 3, "-t": 3, "-texres": 1,
    "-clamp": 1, "-bm": 1, "-imfchan": 1, "-type": 1, "-cc": 1,
}  # fmt: skip


def beside(folder: Path, written: str, name: str) -> Path:
    """The file of the mesh's folder that a line names. A path to any other folder is refused, whatever is
    there: the mesh of somebody else must not read this computer's files."""
    text = written.strip().replace("\\", "/")
    while text.startswith("./"):
        text = text[2:]
    if not text or "/" in text or ":" in text or text in (".", "..") or not text.isprintable():
        raise refuse("realitymesh.path_outside", name, path=written.strip()[:200])
    return folder / text


def _text(data: bytes) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _keyed(line: str) -> tuple[str, str]:
    """The keyword of a line and what follows it, parted by any blank."""
    words = line.split(None, 1)
    return (words[0] if words else ""), (words[1].strip() if len(words) > 1 else "")


def libraries_of(path: Path) -> list[Path]:
    """The `.mtl` files the head of the mesh names."""
    with path.open("rb") as handle:
        head = handle.read(HEAD_BYTES)
    found: list[Path] = []
    for line in re.findall(rb"(?m)^[ \t]*mtllib[ \t]+([^\r\n]+)", head):
        library = beside(path.parent, _text(line), path.name)
        if library not in found:
            found.append(library)
    if len(found) > MAX_LIBRARIES:
        raise refuse("realitymesh.too_many_materials", path.name, limit=MAX_MATERIALS)
    return found


@dataclass
class Library:
    """The materials of the `.mtl` files of a mesh: each one's picture, by its number, or its colour."""

    looks: dict[str, Look]
    pictures: list[Picture]


def _picture_name(value: str) -> str:
    """The file a `map_Kd` line names, after its options."""
    words = value.split()
    at = 0
    while at < len(words) and words[at].lower() in _OPTION_VALUES:
        option = words[at].lower()
        at += 1
        for _ in range(_OPTION_VALUES[option]):
            numeric = at < len(words) and re.fullmatch(r"[+-]?[\d.]+([eE][+-]?\d+)?", words[at])
            if numeric or (option in ("-blendu", "-blendv", "-clamp", "-cc", "-imfchan", "-type")):
                at += 1
    return value.split(None, at)[at] if at < len(words) else ""


def read_library(path: Path, files: list[Path]) -> Library:
    """The materials of the libraries `files` of the mesh at `path`."""
    looks: dict[str, Look] = {}
    pictures: list[Picture] = []
    numbers: dict[str, int] = {}
    for file in files:
        try:
            if file.stat().st_size > MAX_LIBRARY_BYTES:
                raise refuse("realitymesh.library_too_large", path.name, file=file.name)
            lines = _text(file.read_bytes()).splitlines()
        except OSError:
            raise refuse("realitymesh.no_library", path.name, file=file.name) from None
        current: str | None = None
        for line in lines:
            keyword, value = _keyed(line)
            keyword = keyword.lower()
            if keyword == "newmtl":
                current = value
                if len(looks) >= MAX_MATERIALS:
                    raise refuse("realitymesh.too_many_materials", path.name, limit=MAX_MATERIALS)
                looks[current] = Look(None)
            elif current is None:
                continue
            elif keyword == "kd":
                looks[current] = Look(looks[current].picture, _colour(value, path.name))
            elif keyword == "map_kd":
                picture = beside(path.parent, _picture_name(value), path.name)
                if picture.suffix.lower() not in PICTURE_SUFFIXES:
                    raise refuse("realitymesh.picture_type", path.name, picture=picture.name)
                number = numbers.setdefault(picture.name.lower(), len(pictures))
                if number == len(pictures):
                    pictures.append(Picture(picture.name, picture))
                    if len(pictures) > MAX_PICTURES:
                        raise refuse("realitymesh.too_many_pictures", path.name, limit=MAX_PICTURES)
                looks[current] = Look(number, looks[current].colour)
    return Library(looks, pictures)


def _colour(value: str, name: str) -> tuple[int, int, int]:
    try:
        parts = [float(word) for word in value.split()[:3]]
    except ValueError:
        return GREY  # a spectral file or an xyz colour: no picture is lost by it
    if len(parts) != 3 or not all(0.0 <= part <= 1.0 for part in parts):
        return GREY
    return tuple(round(255 * part) for part in parts)  # type: ignore[return-value]


def companions_of(path: Path) -> tuple[Path, ...]:
    """The libraries and the pictures of the mesh at `path`, each once."""
    files = libraries_of(path)
    library = read_library(path, files)
    found = [*files, *(picture.path for picture in library.pictures)]
    for file in found:
        if not file.is_file():
            raise refuse("realitymesh.no_picture", path.name, picture=file.name)
    return tuple(found)


# --- the lines ----------------------------------------------------------------------------------------------


def _kinds(data: np.ndarray, starts: np.ndarray) -> np.ndarray:
    first = data[starts]
    second = data[np.minimum(starts + 1, len(data) - 1)]
    spaced = np.isin(second, _SPACE)
    kinds = np.full(len(starts), _SKIP, dtype=np.int8)
    kinds[(first == ord("v")) & spaced] = _VERTEX
    kinds[(first == ord("v")) & (second == ord("t"))] = _UV
    kinds[(first == ord("f")) & spaced] = _FACE
    kinds[((first == ord("u")) & (second == ord("s"))) | ((first == ord("m")) & (second == ord("t")))] = (
        _OTHER
    )
    return kinds


def _joined(block: bytes, starts: np.ndarray, ends: np.ndarray, wanted: np.ndarray) -> bytes:
    """The wanted lines of a block, a run of neighbours at a time."""
    edges = np.flatnonzero(np.diff(np.concatenate(([False], wanted, [False])).astype(np.int8)))
    firsts, lasts = starts[edges[::2]], ends[edges[1::2] - 1]
    return b"".join(block[a:b] for a, b in zip(firsts.tolist(), lasts.tolist(), strict=True))


def _words_per_line(text: bytes) -> np.ndarray:
    data = np.frombuffer(text, dtype=np.uint8)
    blank = data <= 32
    begins = ~blank
    begins[1:] &= blank[:-1]
    total = np.cumsum(begins, dtype=np.int64)
    return np.diff(np.concatenate(([0], total[np.flatnonzero(data == 10)])))


def _numbers(text: bytes, dtype: type, count: int) -> np.ndarray | None:
    """The `count` numbers of `text`, or None when it holds anything else."""
    try:
        values = np.fromstring(text, dtype=dtype, sep=" ")
    except (ValueError, OverflowError):
        return None
    return values if len(values) == count else None


class _Lines:
    """The arrays of the lines read so far."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.positions: list[np.ndarray] = []
        self.uvs: list[np.ndarray] = []
        self.triangles: list[np.ndarray] = []
        self.uv_triangles: list[np.ndarray] = []
        self.materials: list[np.ndarray] = []
        self.names: dict[str, int] = {"": 0}  # the materials in the order they are used
        self.vertices = self.uv_count = self.count = 0
        self.current = 0
        self.line = 0  # the lines and the bytes before the block
        self.at = 0

    def bad_line(self, kind: int, wanted: np.ndarray, which: int) -> MessageError:
        """The refusal of the line that is number `which` of its kind in this block."""
        lines = np.flatnonzero(wanted)
        line = self.line + (int(lines[min(which, len(lines) - 1)]) if len(lines) else 0) + 1
        key = "realitymesh.bad_face" if kind == _FACE else "realitymesh.bad_numbers"
        return refuse(key, self.name, line=line)

    def rows(self, block: bytes, starts, ends, wanted: np.ndarray, kind: int, width: int) -> np.ndarray:
        """The first `width` numbers of each wanted line."""
        text = _joined(block, starts, ends, wanted).replace(b"vt" if kind == _UV else b"v", b"")
        words = _words_per_line(text)
        if len(words) and int(words.min()) < width:
            raise self.bad_line(kind, wanted, int(np.argmin(words >= width)))
        values = _numbers(text, np.float64, int(words.sum()))
        if values is None:
            raise self.bad_line(kind, wanted, _first_unread(text))
        firsts = np.cumsum(words) - words
        same = len(words) and bool((words == words[0]).all())
        found = (
            values.reshape(-1, int(words[0]))[:, :width]
            if same
            else values[firsts[:, None] + np.arange(width)]
        )
        finite = np.isfinite(found).all(axis=1)
        if not bool(finite.all()):
            raise self.bad_line(kind, wanted, int(np.argmin(finite)))
        return found

    def take(self, block: bytes) -> None:
        """Reads one block of whole lines."""
        if b"\n " in block or b"\n\t" in block or block[:1] in (b" ", b"\t"):
            block = _INDENTED.sub(b"", block)
        data = np.frombuffer(block, dtype=np.uint8)
        breaks = np.flatnonzero(data == 10)
        starts = np.concatenate(([0], breaks[:-1] + 1))
        ends = breaks + 1
        kinds = _kinds(data, starts)
        at_vertex = kinds == _VERTEX
        if at_vertex.any():
            found = self.rows(block, starts, ends, at_vertex, _VERTEX, 3)
            self.positions.append(found)
        at_uv = kinds == _UV
        if at_uv.any():
            uvs = self.rows(block, starts, ends, at_uv, _UV, 2)
            self.uvs.append(checked_uvs(np.column_stack([uvs[:, 0], 1.0 - uvs[:, 1]]), self.name))
        used_at, used = self._materials(block, starts, ends, kinds)
        at_face = kinds == _FACE
        if at_face.any():
            before = np.cumsum(at_vertex)[at_face] + self.vertices, np.cumsum(at_uv)[at_face] + self.uv_count
            lines = np.flatnonzero(at_face)
            slot = np.searchsorted(used_at, lines)
            material = np.concatenate(([self.current], used))[slot].astype(np.int16)
            self._faces(_joined(block, starts, ends, at_face), before, material, at_face)
        self.vertices += int(at_vertex.sum())
        self.uv_count += int(at_uv.sum())
        if len(used):
            self.current = int(used[-1])
        self.line += len(starts)
        self.at += len(block)
        check_vertices(max(self.vertices, self.uv_count), self.name)
        check_triangles(self.count, self.name)

    def _materials(self, block, starts, ends, kinds) -> tuple[np.ndarray, np.ndarray]:
        """The lines that change the material, and the material each changes to."""
        lines: list[int] = []
        used: list[int] = []
        for line in np.flatnonzero(kinds == _OTHER).tolist():
            keyword, value = _keyed(_text(block[starts[line] : ends[line]]))
            if keyword == "usemtl":
                number = self.names.setdefault(value, len(self.names))
                if number > MAX_MATERIALS:
                    raise refuse("realitymesh.too_many_materials", self.name, limit=MAX_MATERIALS)
                lines.append(line)
                used.append(number)
            elif keyword == "mtllib" and self.at + int(starts[line]) > HEAD_BYTES:
                raise refuse("realitymesh.late_library", self.name, line=self.line + line + 1)
        return np.array(lines, dtype=np.int64), np.array(used, dtype=np.int64)

    def _faces(self, text: bytes, before: tuple, material: np.ndarray, wanted: np.ndarray) -> None:
        words = _words_per_line(text) - 1  # without the "f"
        data = np.frombuffer(text, dtype=np.uint8)
        breaks = np.flatnonzero(data == 10)
        slashed = data == ord("/")
        slashes = np.diff(np.concatenate(([0], np.cumsum(slashed, dtype=np.int64)[breaks])))
        double = slashed.copy()
        double[1:] &= slashed[:-1]
        double[:1] = False
        doubles = np.diff(np.concatenate(([0], np.cumsum(double, dtype=np.int64)[breaks])))
        forms = np.select(
            [words < 3, slashes == 0, slashes == words, (slashes == 2 * words) & (doubles == words),
             (slashes == 2 * words) & (doubles == 0)],
            [0, 1, 2, 3, 4],
            default=0,
        )  # fmt: skip
        if not bool(forms.all()):
            raise self.bad_line(_FACE, wanted, int(np.argmin(forms)))
        starts = np.concatenate(([0], breaks[:-1] + 1))
        for form in np.unique(forms).tolist():
            of_form = forms == form
            part = text if bool(of_form.all()) else _joined(text, starts, breaks + 1, of_form)
            per_corner = {1: 1, 2: 2, 3: 2, 4: 3}[form]
            corners = words[of_form]
            values = _numbers(
                part.replace(b"f", b" ").replace(b"/", b" "), np.int64, int(corners.sum()) * per_corner
            )
            if values is None:
                raise self.bad_line(_FACE, wanted, 0)
            table = values.reshape(-1, per_corner)
            columns = [table[:, 0], table[:, 1] if form in (2, 4) else None]
            self._fans(columns, corners, [b[of_form] for b in before], material[of_form], wanted, of_form)

    def _fans(self, columns, corners, before, material, wanted, of_form) -> None:
        """The polygons as fans of triangles around their first corner."""
        index = []
        for column, known in zip(columns, before, strict=True):
            if column is None:
                index.append(None)
                continue
            counted = np.where(column < 0, column + np.repeat(known, corners), column - 1)
            if not bool((counted >= 0).all()):
                line = int(np.repeat(np.arange(len(corners)), corners)[np.argmax(counted < 0)])
                raise self.bad_line(_FACE, wanted, int(np.flatnonzero(of_form)[line]))
            index.append(np.minimum(counted, np.iinfo(np.int32).max).astype(np.int32))
        fans = corners - 2
        firsts = np.repeat(np.cumsum(corners) - corners, fans)
        step = np.arange(int(fans.sum())) - np.repeat(np.cumsum(fans) - fans, fans)
        picked = np.column_stack([firsts, firsts + step + 1, firsts + step + 2])
        self.triangles.append(index[0][picked])
        without = np.full((len(picked), 3), -1, dtype=np.int32)
        self.uv_triangles.append(without if index[1] is None else index[1][picked])
        self.materials.append(np.repeat(material, fans))
        self.count += len(picked)


def _first_unread(text: bytes) -> int:
    """The line of `text` that holds something that is no number."""
    for number, line in enumerate(text.splitlines()):
        try:
            [float(word) for word in line.split()]
        except ValueError:
            return number
    return 0


def _blocks(path: Path, name: str, check: Callable[[int], None]):
    with path.open("rb") as handle:
        rest = b""
        while True:
            read = handle.read(BLOCK_BYTES)
            block = rest + read
            if not block:
                return
            if read:
                end = block.rfind(b"\n") + 1
                if end == 0 and len(block) > MAX_LINE_BYTES:
                    raise refuse("realitymesh.not_a_mesh", name)
                block, rest = block[:end], block[end:]
            else:
                block, rest = block + b"\n", b""
            if block:
                yield block
            check(len(read))


def read_obj(path: Path, name: str, check: Callable[[int], None] = lambda _bytes: None) -> RawMesh:
    """The mesh of an `.obj` file. `check` is called with the bytes of each block."""
    check_file(path)
    library = read_library(path, libraries_of(path))
    lines = _Lines(name)
    for block in _blocks(path, name, check):
        lines.take(block)
    return _mesh_of(lines, library, name)


def _together(parts: list[np.ndarray], empty: np.ndarray) -> np.ndarray:
    """The parts as one array; the list is emptied, so that both are not held for long."""
    found = np.concatenate(parts) if parts else empty
    parts.clear()
    return found


def _mesh_of(lines: _Lines, library: Library, name: str) -> RawMesh:
    mesh = RawMesh(
        _together(lines.positions, np.zeros((0, 3))),
        _together(lines.uvs, np.zeros((0, 2), dtype=np.float32)),
        _together(lines.triangles, np.zeros((0, 3), dtype=np.int32)),
        _together(lines.uv_triangles, np.zeros((0, 3), dtype=np.int32)),
        _together(lines.materials, np.zeros(0, dtype=np.int16)),
        [library.looks.get(used, Look(None)) for used in lines.names],
        library.pictures,
    )
    if not len(mesh.triangles):
        raise refuse("realitymesh.no_triangles", name)
    for used, there in ((mesh.triangles, len(mesh.positions)), (mesh.uv_triangles, len(mesh.uvs))):
        if int(used.max()) >= there:
            raise refuse("realitymesh.bad_index", name, index=int(used.max()) + 1, there=there)
    return mesh


@dataclass(frozen=True)
class Glance:
    """What the head of a file shows: a point of the mesh, and its numbers of vertices and triangles, or
    about how many when the file is longer than the head."""

    bounds: tuple[np.ndarray, np.ndarray]
    counts: dict[str, int]


def glance(path: Path) -> Glance:
    size = check_file(path)
    library = read_library(path, libraries_of(path))
    lines = _Lines(path.name)
    seen = 0
    for block in _blocks(path, path.name, lambda _bytes: None):
        lines.take(block)
        seen += len(block)
        if lines.vertices and seen < size:
            break
    if not lines.vertices:
        raise refuse("realitymesh.no_triangles", path.name)
    positions = np.concatenate(lines.positions)
    whole = seen >= size
    counts = {"pictures": len(library.pictures)}
    if whole:
        counts["triangles"] = lines.count
    elif lines.count:
        counts["triangles_about"] = round(lines.count * size / seen)
    return Glance((positions.min(axis=0), positions.max(axis=0)), counts)
