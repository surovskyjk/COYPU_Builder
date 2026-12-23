"""The images of a material (T-278): PNG or JPEG bytes, checked as far as their type, size and dimensions
need.

An image is stored unchanged and never decoded to pixels here. A PNG's chunks are walked with their checksums
and its data is unpacked to be counted, so a cut, damaged or oversized file is refused; a JPEG's segments are
walked to its frame header and its end marker. The client decodes the pixels.
"""

from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass
from typing import Final

from coypu_design.message_keys import MESSAGES
from coypu_kernel.messages import MessageError, keyed

MAX_BYTES: Final = 16_000_000
MAX_SIDE_PX: Final = 4096
PNG: Final = "image/png"
JPEG: Final = "image/jpeg"
SUFFIXES: Final = (".png", ".jpg", ".jpeg")
_PNG_SIGNATURE: Final = b"\x89PNG\r\n\x1a\n"
_CHANNELS: Final = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
_DEPTHS: Final = {0: (1, 2, 4, 8, 16), 2: (8, 16), 3: (1, 2, 4, 8), 4: (8, 16), 6: (8, 16)}
_ADAM7: Final = (
    (0, 0, 8, 8),
    (4, 0, 8, 8),
    (0, 4, 4, 8),
    (2, 0, 4, 4),
    (0, 2, 2, 4),
    (1, 0, 2, 2),
    (0, 1, 1, 2),
)
_FRAMES: Final = frozenset((0xC0, 0xC1, 0xC2))
"""The JPEG frame headers the client reads: baseline, extended and progressive."""
_STEP: Final = 1 << 20

_ROLE_WORDS: Final = {
    "colour": ("color", "colour", "albedo", "basecolor", "basecolour", "diffuse", "col"),
    "normal": ("normal", "normalgl", "nor", "nrm"),
    "roughness": ("roughness", "rough"),
}


@dataclass(frozen=True)
class ImageInfo:
    media_type: str
    width: int
    height: int


def role_of_name(stem: str) -> tuple[str, str | None]:
    """The set's name and the role of an image from its file's stem: `bricks_normal` gives `bricks` and
    `normal`. A stem with no such ending gives itself and None."""
    head, mark, tail = stem.replace("-", "_").replace(" ", "_").rpartition("_")
    for role, words in _ROLE_WORDS.items():
        if tail.lower() in words:
            return (head if mark else ""), role
    return stem, None


def _broken(name: str, reason: str) -> MessageError:
    return keyed(MESSAGES, "material.image_broken", name=name, reason=reason)


def inspect_image(data: bytes, name: str = "image") -> ImageInfo:
    """The type and the dimensions of the image `data`, refused with a keyed `MessageError` when it is not a
    PNG or a JPEG, is too large, or is broken."""
    if len(data) > MAX_BYTES:
        raise keyed(MESSAGES, "material.image_too_large", name=name, limit=MAX_BYTES // 1_000_000)
    if data.startswith(_PNG_SIGNATURE):
        return _png(data, name)
    if data.startswith(b"\xff\xd8\xff"):
        return _jpeg(data, name)
    raise keyed(MESSAGES, "material.image_type", name=name)


def _sides(width: int, height: int, name: str) -> None:
    if width < 1 or height < 1:
        raise _broken(name, "it has no pixels")
    if width > MAX_SIDE_PX or height > MAX_SIDE_PX:
        raise keyed(MESSAGES, "material.image_side", name=name, width=width, height=height, limit=MAX_SIDE_PX)


def _png_bytes(width: int, height: int, bits: int, interlaced: bool) -> int:
    """The length of a PNG's unpacked data: a filter byte and the packed pixels of each row."""

    def rows(w: int, h: int) -> int:
        return h * (1 + (w * bits + 7) // 8) if w > 0 and h > 0 else 0

    if not interlaced:
        return rows(width, height)
    return sum(rows((width - x + dx - 1) // dx, (height - y + dy - 1) // dy) for x, y, dx, dy in _ADAM7)


def _png(data: bytes, name: str) -> ImageInfo:
    at = len(_PNG_SIGNATURE)
    info: ImageInfo | None = None
    expected = 0
    unpacked = 0
    unpack = zlib.decompressobj()
    while True:
        if at + 12 > len(data):
            raise _broken(name, "the file is cut short")
        length, kind = struct.unpack_from(">I4s", data, at)
        end = at + 12 + length
        if end > len(data):
            raise _broken(name, "the file is cut short")
        body = data[at + 8 : end - 4]
        if zlib.crc32(data[at + 4 : end - 4]) != struct.unpack_from(">I", data, end - 4)[0]:
            raise _broken(name, "a part's checksum does not match")
        if info is None:
            if kind != b"IHDR" or length != 13:
                raise _broken(name, "it does not start with its header")
            width, height, depth, colour, _method, _filter, interlace = struct.unpack(">IIBBBBB", body)
            _sides(width, height, name)
            if depth not in _DEPTHS.get(colour, ()) or interlace > 1:
                raise _broken(name, "its header is not valid")
            info = ImageInfo(PNG, width, height)
            expected = _png_bytes(width, height, depth * _CHANNELS[colour], interlace == 1)
        elif kind == b"IDAT":
            unpacked += _unpacked(unpack, body, expected - unpacked, name)
        elif kind == b"IEND":
            if unpacked != expected:
                raise _broken(name, "its pixels are not complete")
            return info
        at = end


def _unpacked(unpack: zlib._Decompress, body: bytes, room: int, name: str) -> int:
    """How many bytes `body` unpacks to, in steps, refused past `room`: a small file cannot fill the
    memory."""
    total = 0
    try:
        while body:
            total += len(unpack.decompress(body, _STEP))
            body = unpack.unconsumed_tail
            if total > room:
                raise _broken(name, "it holds more than its pixels")
    except zlib.error as exc:
        raise _broken(name, "its pixels cannot be unpacked") from exc
    return total


def _jpeg(data: bytes, name: str) -> ImageInfo:
    at = 2
    info: ImageInfo | None = None
    while at + 4 <= len(data):
        if data[at] != 0xFF:
            raise _broken(name, "a part does not start where it should")
        marker = data[at + 1]
        if marker == 0xFF:  # a fill byte
            at += 1
            continue
        length = struct.unpack_from(">H", data, at + 2)[0]
        end = at + 2 + length
        if length < 2 or end > len(data):
            break
        if marker in _FRAMES:
            if length < 8:
                raise _broken(name, "its header is not valid")
            depth, height, width, parts = struct.unpack_from(">BHHB", data, at + 4)
            _sides(width, height, name)
            if depth != 8 or parts not in (1, 3):
                raise _broken(name, "only 8-bit grey and colour JPEG files are read")
            info = ImageInfo(JPEG, width, height)
        elif 0xC3 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            raise _broken(name, "this kind of JPEG is not read: save it again as a baseline one")
        elif marker == 0xDA:  # the pixels: they run to the end marker
            if info is None:
                raise _broken(name, "it has no header")
            if data.rfind(b"\xff\xd9", end) < 0:
                break
            return info
        at = end
    raise _broken(name, "the file is cut short")
