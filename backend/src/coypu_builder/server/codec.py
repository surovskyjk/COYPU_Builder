"""Binary envelope framing: `[u32 LE header_len][UTF-8 JSON header][blob 0][blob 1]…` (ADR 0003)."""

from __future__ import annotations

import struct
from typing import Any

import msgspec
import numpy as np

from coypu_builder import PROTOCOL_VERSION
from coypu_builder.protocol.messages import BlobRef, Envelope

_HEADER_LEN = struct.Struct("<I")
_encoder = msgspec.json.Encoder()
_decoder = msgspec.json.Decoder(Envelope)


def encode_frame(envelope: Envelope, tail: bytes = b"") -> bytes:
    header = _encoder.encode(envelope)
    return _HEADER_LEN.pack(len(header)) + header + tail


def decode_frame(frame: bytes) -> tuple[Envelope, bytes]:
    if len(frame) < _HEADER_LEN.size:
        raise ValueError("frame shorter than the header-length prefix")
    (header_len,) = _HEADER_LEN.unpack_from(frame, 0)
    start = _HEADER_LEN.size
    envelope = _decoder.decode(frame[start : start + header_len])
    return envelope, frame[start + header_len :]


def _describe(named_arrays: dict[str, np.ndarray]) -> tuple[tuple[BlobRef, ...], list[np.ndarray]]:
    """The `BlobRef` of each array, in order, and the contiguous arrays themselves."""
    refs: list[BlobRef] = []
    arrays: list[np.ndarray] = []
    offset = 0
    for name, array in named_arrays.items():
        array = np.ascontiguousarray(array)
        dtype = array.dtype.str
        if dtype.startswith("|"):  # one-byte types: numpy says `|`, the contract says `<` (T-133)
            dtype = "<" + dtype[1:]
        refs.append(
            BlobRef(name=name, dtype=dtype, shape=tuple(array.shape), offset=offset, length=array.nbytes)
        )
        arrays.append(array)
        offset += array.nbytes
    return tuple(refs), arrays


def pack_blobs(named_arrays: dict[str, np.ndarray]) -> tuple[tuple[BlobRef, ...], bytes]:
    """Concatenate arrays into one tail buffer, little-endian C-order, and describe each as a `BlobRef`."""
    refs, arrays = _describe(named_arrays)
    return refs, b"".join(array.tobytes() for array in arrays)


def frame_size(
    result: dict[str, Any], blobs: dict[str, np.ndarray], *, request_id: str = "", method: str = ""
) -> int:
    """The exact size of the reply frame that `result` and `blobs` make, without building it: the same
    envelope and `BlobRef` header as the real frame, and the blobs' bytes. The request id and method are part
    of the header, so they are given when they are known. By default they are empty, which is a few bytes
    short of a real frame and well inside the slack under the cap."""
    refs, arrays = _describe(blobs)
    envelope = Envelope(
        v=PROTOCOL_VERSION, id=request_id, type="res", method=method, result=result, blobs=refs
    )
    return _HEADER_LEN.size + len(_encoder.encode(envelope)) + sum(array.nbytes for array in arrays)


def unpack_blob(tail: bytes, ref: BlobRef) -> np.ndarray:
    raw = tail[ref.offset : ref.offset + ref.length]
    return np.frombuffer(raw, dtype=np.dtype(ref.dtype)).reshape(ref.shape)
