"""Dataclass ⇄ JSON codec for the `.coypub` project file (ADR 0005 addendum, T-145).

Values are stored as JSON, with numpy arrays moved to named blobs. The codec never names a class from
the file: every object carries a `$type` tag, looked up in the closed `REGISTRY` below. An unknown tag is
refused. The declared type of a field comes from the static type hints of the class that holds it.

Pure: `encode` and `decode` work on values. Reading and writing the rows is `coypub.py`'s job.
"""

from __future__ import annotations

import dataclasses
import enum
import hashlib
import json
import types
import typing
from collections.abc import Callable, Iterable, Mapping
from typing import Any

import numpy as np

from coypu_kernel.geometry.alignment import Alignment
from coypu_kernel.geometry.arc import CircularArc
from coypu_kernel.geometry.bloss import BlossCurve
from coypu_kernel.geometry.cant import CantProfile
from coypu_kernel.geometry.clothoid import Clothoid
from coypu_kernel.geometry.cubic_parabola import CubicParabola
from coypu_kernel.geometry.horizontal import HorizontalAlignment, HorizontalSegment
from coypu_kernel.geometry.line import Line
from coypu_kernel.geometry.vertical import VerticalAlignment, VerticalCurve
from coypu_kinematics.run import KinematicsRun, Stop
from coypu_kinematics.trainset_def import Trainset
from coypu_kinematics.vehicle import CarSpec
from coypu_model.sources import (
    BBoxClip,
    ChangedObject,
    ChangeReport,
    CorridorClip,
    FileOrigin,
    ImportSettings,
    ObjectRecord,
    ProviderOrigin,
    SourceDataset,
)

TYPE_KEY = "$type"
BLOB_KEY = "$blob"

REGISTRY: dict[str, type] = {
    "Alignment": Alignment,
    "HorizontalAlignment": HorizontalAlignment,
    "Line": Line,
    "CircularArc": CircularArc,
    "Clothoid": Clothoid,
    "BlossCurve": BlossCurve,
    "CubicParabola": CubicParabola,
    "VerticalAlignment": VerticalAlignment,
    "VerticalCurve": VerticalCurve,
    "CantProfile": CantProfile,
    "KinematicsRun": KinematicsRun,
    "Stop": Stop,
    "Trainset": Trainset,
    "CarSpec": CarSpec,
    "SourceDataset": SourceDataset,
    "ImportSettings": ImportSettings,
    "CorridorClip": CorridorClip,
    "BBoxClip": BBoxClip,
    "FileOrigin": FileOrigin,
    "ProviderOrigin": ProviderOrigin,
    "ObjectRecord": ObjectRecord,
    "ChangedObject": ChangedObject,
    "ChangeReport": ChangeReport,
}
"""Every class a project file may hold. A tag names one of these keys and nothing else is ever imported."""

PROTOCOLS: dict[type, tuple[type, ...]] = {
    HorizontalSegment: (Line, CircularArc, Clothoid, BlossCurve, CubicParabola),
}
"""Protocol-typed fields and the registered classes that satisfy them."""

ARRAY_DTYPES: frozenset[str] = frozenset({"<f8", "<f4", "<i8", "<i4", "|u1", "|b1"})
"""The blob dtypes the file may hold, little-endian, as `dtype.str`."""

_NAME_OF: dict[type, str] = {cls: name for name, cls in REGISTRY.items()}
_HINTS: dict[type, dict[str, Any]] = {}


class CodecError(ValueError):
    """A value in a project file that the codec refuses. The message names the object or the rule."""


def _hints(cls: type) -> dict[str, Any]:
    if cls not in _HINTS:
        _HINTS[cls] = typing.get_type_hints(cls)
    return _HINTS[cls]


def _init_fields(cls: type) -> tuple[dataclasses.Field, ...]:
    return tuple(f for f in dataclasses.fields(cls) if f.init)


def _is_optional(args: tuple[Any, ...]) -> bool:
    return type(None) in args


ARRAY_ID_PREFIX = "arr:"
"""The prefix of an array's blob id: `arr:` and the SHA-256 of its dtype, shape and bytes (ADR 0013 §1).
The id is the content, so two equal arrays are one blob, and a change set names the array without carrying
it."""


def array_id(arr: np.ndarray) -> str:
    """The blob id of `arr`, which must be little-endian and contiguous (`_Encoder.array` makes it so)."""
    digest = hashlib.sha256()
    digest.update(arr.dtype.str.encode("ascii"))
    digest.update(json.dumps(list(arr.shape)).encode("ascii"))
    digest.update(arr.tobytes())
    return ARRAY_ID_PREFIX + digest.hexdigest()


DOC_KEY = "$doc"
"""The key of a reference to a nested object stored as a blob of its own: `{"$doc": "arr:<sha256>"}`."""
SPLIT_BYTES = 512
"""A nested object whose JSON is longer than this is stored as a blob of its own when an encoding splits
(T-166 B2): an alignment's geometry is then named by its content in the entity row, so a rename images a
short row and a change set never carries the geometry (ADR 0013 §1)."""


def document_blob(obj: Any) -> np.ndarray:
    """The JSON of `obj` as the bytes of a blob (`|u1`), written the same way for the same object."""
    text = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    return np.frombuffer(text.encode("utf-8"), dtype=np.uint8)


def document_json(arr: np.ndarray) -> Any:
    """The object a document blob holds."""
    try:
        return json.loads(np.ascontiguousarray(arr, dtype=np.uint8).tobytes().decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
        raise CodecError("a nested object in the project file is not valid JSON") from None


class _Encoder:
    def __init__(self, split: bool = False):
        self.blobs: dict[str, np.ndarray] = {}
        self.split = split
        self.depth = 0

    def value(self, item: Any) -> Any:
        if item is None:
            return None
        if isinstance(item, enum.Enum):
            return self.value(item.value)
        if isinstance(item, (bool, np.bool_)):
            return bool(item)
        if isinstance(item, (int, np.integer)):
            return int(item)
        if isinstance(item, (float, np.floating)):
            return float(item)
        if isinstance(item, str):
            return str(item)
        if isinstance(item, np.ndarray):
            return self.array(item)
        if isinstance(item, (tuple, list)):
            return [self.value(x) for x in item]
        if isinstance(item, Mapping) and all(isinstance(k, str) for k in item):
            return {k: self.value(v) for k, v in item.items()}
        name = _NAME_OF.get(type(item))
        if name is None:
            raise TypeError(f"the project codec cannot store a {type(item).__name__}")
        out: dict[str, Any] = {TYPE_KEY: name}
        nested = self.depth > 0
        self.depth += 1
        try:
            for f in _init_fields(type(item)):
                out[f.name] = self.value(getattr(item, f.name))
        finally:
            self.depth -= 1
        if self.split and nested:
            stored = document_blob(out)
            if stored.size > SPLIT_BYTES:
                blob_id = array_id(stored)
                self.blobs[blob_id] = stored
                return {DOC_KEY: blob_id}
        return out

    def array(self, arr: np.ndarray) -> dict[str, str]:
        stored = np.ascontiguousarray(arr, dtype=arr.dtype.newbyteorder("<"))
        if stored.dtype.str not in ARRAY_DTYPES:
            raise TypeError(f"the project codec cannot store an array of dtype {arr.dtype.str}")
        blob_id = array_id(stored)
        self.blobs[blob_id] = stored
        return {BLOB_KEY: blob_id}


def encode(value: Any, *, split: bool = False) -> tuple[Any, dict[str, np.ndarray]]:
    """`value` as a JSON-compatible object and the blobs it refers to, keyed by their content id. With
    `split`, each nested object longer than `SPLIT_BYTES` is a blob of its own too (`DOC_KEY`)."""
    encoder = _Encoder(split)
    return encoder.value(value), encoder.blobs


def blob_refs(json_obj: Any) -> set[str]:
    """The blob ids a JSON value refers to, found anywhere in it (ADR 0013 §1): the arrays and the nested
    objects it names. A nested object's own references are inside its blob (`references`)."""
    return set().union(*references(json_obj))


def references(json_obj: Any) -> tuple[set[str], set[str]]:
    """The array ids and the nested-object ids a JSON value names, found anywhere in it."""
    arrays: set[str] = set()
    documents: set[str] = set()
    stack = [json_obj]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            if len(item) == 1 and isinstance(item.get(BLOB_KEY), str):
                arrays.add(item[BLOB_KEY])
            elif len(item) == 1 and isinstance(item.get(DOC_KEY), str):
                documents.add(item[DOC_KEY])
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
    return arrays, documents


class _Decoder:
    def __init__(self, blobs: Mapping[str, np.ndarray]):
        self.blobs = blobs

    def decode(self, hint: Any, obj: Any) -> Any:
        if isinstance(obj, Mapping) and len(obj) == 1 and isinstance(obj.get(DOC_KEY), str):
            stored = self.blobs.get(obj[DOC_KEY])
            if stored is None:
                raise CodecError("a nested-object reference names no blob in the project file")
            obj = document_json(stored)
        origin = typing.get_origin(hint)
        args = typing.get_args(hint)
        if origin is typing.Union or origin is types.UnionType:
            return self._union(args, obj)
        if hint in PROTOCOLS:
            return self._tagged(obj, PROTOCOLS[hint])
        if obj is None:
            raise CodecError("a value is null where the project file needs one")
        if isinstance(hint, type) and dataclasses.is_dataclass(hint):
            return self._tagged(obj, (hint,))
        if isinstance(hint, type) and issubclass(hint, enum.Enum):
            try:
                return hint(obj)
            except ValueError as exc:
                raise CodecError(f"invalid {hint.__name__} value in the project file") from exc
        if hint is bool:
            if not isinstance(obj, bool):
                raise CodecError("a boolean is needed in the project file")
            return obj
        if hint is int:
            if isinstance(obj, bool) or not isinstance(obj, int):
                raise CodecError("an integer is needed in the project file")
            return obj
        if hint is float:
            if isinstance(obj, bool) or not isinstance(obj, (int, float)):
                raise CodecError("a number is needed in the project file")
            return float(obj)
        if hint is str:
            if not isinstance(obj, str):
                raise CodecError("a string is needed in the project file")
            return obj
        if hint is np.ndarray:
            return self._array(obj)
        if origin is tuple:
            return self._sequence(args, obj, tuple)
        if origin is list:
            return self._sequence(args, obj, list)
        if origin is dict:
            return self._mapping(args, obj)
        raise TypeError(f"the project codec has no rule for {hint!r}")

    def _union(self, args: tuple[Any, ...], obj: Any) -> Any:
        members = tuple(a for a in args if a is not type(None))
        if obj is None:
            if _is_optional(args):
                return None
            raise CodecError("a value is null where the project file needs one")
        if len(members) == 1:
            return self.decode(members[0], obj)
        return self._tagged(obj, members)

    def _tagged(self, obj: Any, allowed: tuple[type, ...]) -> Any:
        if not isinstance(obj, Mapping) or not isinstance(obj.get(TYPE_KEY), str):
            raise CodecError("an object without a type tag is in the project file")
        name = obj[TYPE_KEY]
        cls = REGISTRY.get(name)
        if cls is None:
            raise CodecError(f"unknown object type '{name}' in the project file")
        if cls not in allowed:
            raise CodecError(f"object type '{name}' is not allowed here in the project file")
        return self._object(cls, obj)

    def _object(self, cls: type, obj: Mapping[str, Any]) -> Any:
        name = _NAME_OF[cls]
        hints = _hints(cls)
        kwargs: dict[str, Any] = {}
        for f in _init_fields(cls):
            if f.name not in obj:
                if f.default is dataclasses.MISSING and f.default_factory is dataclasses.MISSING:
                    raise CodecError(f"'{name}' in the project file lacks '{f.name}'")
                continue
            kwargs[f.name] = self.decode(hints[f.name], obj[f.name])
        try:
            return cls(**kwargs)
        except (TypeError, ValueError):
            raise CodecError(f"'{name}' in the project file is not valid") from None

    def _array(self, obj: Any) -> np.ndarray:
        if not isinstance(obj, Mapping) or not isinstance(obj.get(BLOB_KEY), str):
            raise CodecError("an array reference is needed in the project file")
        arr = self.blobs.get(obj[BLOB_KEY])
        if arr is None:
            raise CodecError("an array reference names no blob in the project file")
        return arr

    def _sequence(self, args: tuple[Any, ...], obj: Any, container: Callable[[Iterable], Any]) -> Any:
        if not isinstance(obj, list):
            raise CodecError("a list is needed in the project file")
        if len(args) == 2 and args[1] is Ellipsis:
            return container(self.decode(args[0], item) for item in obj)
        if len(args) != len(obj):
            raise CodecError("a tuple in the project file has the wrong length")
        return container(self.decode(hint, item) for hint, item in zip(args, obj, strict=True))

    def _mapping(self, args: tuple[Any, ...], obj: Any) -> dict[str, Any]:
        if not isinstance(obj, Mapping) or not all(isinstance(k, str) for k in obj):
            raise CodecError("an object is needed in the project file")
        value_hint = args[1]
        return {k: self.decode(value_hint, v) for k, v in obj.items()}


def decode(cls: Any, json_obj: Any, blobs: Mapping[str, np.ndarray] | None = None) -> Any:
    """The value of type `cls` (a registered class or any hint the codec knows) from `json_obj` and its blobs.
    Refuses anything else with `CodecError`."""
    return _Decoder(blobs or {}).decode(cls, json_obj)


def unregistered_types(roots: Iterable[Any]) -> list[str]:
    """Every type reachable from the type hints of `roots` that the codec cannot store: anything that is not a
    scalar, a container, an enumeration, a numpy array, a protocol with registered members, or a registered
    dataclass. Empty when the registry covers the project model. Only `init` fields are walked, as they are
    the ones stored."""
    missing: list[str] = []
    seen: set[Any] = set()

    def walk(hint: Any) -> None:
        if hint is Ellipsis or hint is type(None) or hint in seen:
            return
        seen.add(hint)
        if hint in (bool, int, float, str, np.ndarray):
            return
        origin = typing.get_origin(hint)
        if origin in (typing.Union, types.UnionType, tuple, list, dict):
            for arg in typing.get_args(hint):
                walk(arg)
            return
        if isinstance(hint, type) and issubclass(hint, enum.Enum):
            return
        if hint in PROTOCOLS:
            for member in PROTOCOLS[hint]:
                walk(member)
            return
        if isinstance(hint, type) and hint in _NAME_OF and dataclasses.is_dataclass(hint):
            hints = _hints(hint)
            for f in _init_fields(hint):
                walk(hints[f.name])
            return
        missing.append(getattr(hint, "__name__", repr(hint)))

    for root in roots:
        walk(root)
    return missing
