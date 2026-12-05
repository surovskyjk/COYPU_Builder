"""The binary tail of a frame (ADR 0003): how each blob is described in its header."""

from __future__ import annotations

import numpy as np

from coypu_builder.server.codec import pack_blobs, unpack_blob


def test_one_byte_blobs_are_described_as_little_endian_u1_and_round_trip():
    refs, tail = pack_blobs({"a": np.zeros(3, np.uint8)})
    (ref,) = refs
    assert ref.dtype == "<u1"
    values = np.arange(6, dtype=np.uint8).reshape(2, 3)
    refs, tail = pack_blobs({"b": values})
    assert refs[0].dtype == "<u1" and refs[0].shape == (2, 3)
    assert np.array_equal(unpack_blob(tail, refs[0]), values)


def test_multi_byte_blobs_keep_their_byte_order_prefix():
    refs, tail = pack_blobs({"f": np.arange(3, dtype="<f4"), "i": np.arange(2, dtype="<i4")})
    assert [r.dtype for r in refs] == ["<f4", "<i4"]
    assert np.array_equal(unpack_blob(tail, refs[0]), np.arange(3, dtype="<f4"))


def test_the_golden_frame_decodes_to_its_blob_and_encodes_back_byte_for_byte():
    """The client's encoder is pinned to this frame: `shared/golden/ipc_blob_frame.json` is made by
    `tools/make_golden.py` from this codec, and the GDScript test reads the same file (T-146, Part B)."""
    import base64
    import json
    from pathlib import Path

    from coypu_builder.protocol.messages import Envelope
    from coypu_builder.server.codec import decode_frame, encode_frame, pack_blobs

    golden = json.loads(
        (Path(__file__).resolve().parents[2] / "shared" / "golden" / "ipc_blob_frame.json").read_text(
            encoding="utf-8"
        )
    )
    frame = base64.b64decode(golden["frame"])
    png = base64.b64decode(golden["png"])
    envelope, tail = decode_frame(frame)
    assert envelope.method == "view.capture_result"
    assert envelope.params["part"] == 0 and envelope.params["parts"] == 1
    (ref,) = envelope.blobs
    assert (ref.name, ref.dtype, ref.shape) == ("png", "<u1", (256,))
    assert tail[ref.offset : ref.offset + ref.length] == png
    refs, rebuilt_tail = pack_blobs({"png": np.frombuffer(png, dtype=np.uint8)})
    again = Envelope(
        v=envelope.v,
        id=envelope.id,
        type=envelope.type,
        method=envelope.method,
        params=envelope.params,
        blobs=refs,
    )
    assert encode_frame(again, rebuilt_tail) == frame
