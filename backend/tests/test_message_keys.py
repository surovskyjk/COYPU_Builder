"""The keyed-message wire shape (ADR 0019, T-168 Part B).

Every warning list in the protocol has a parallel list of keyed references. The keyed fields default to empty,
so an older client still reads the English. The keyed templates of the server, io-gis and design packages
are not declared yet, so those tables are not checked.
"""

from __future__ import annotations

import inspect

import msgspec

from coypu_protocol import messages


def _protocol_structs() -> list[type[msgspec.Struct]]:
    return [
        cls
        for _, cls in inspect.getmembers(messages, inspect.isclass)
        if issubclass(cls, msgspec.Struct) and cls.__module__ == messages.__name__
    ]


def _with_warnings() -> list[type[msgspec.Struct]]:
    return [cls for cls in _protocol_structs() if "warnings" in cls.__struct_fields__]


def test_error_info_keeps_its_english_and_defaults_the_key_and_args() -> None:
    info = messages.ErrorInfo(code="E_BAD_PARAMS", message="a sentence")
    assert info.key == ""
    assert info.args == {}
    encoded = msgspec.json.decode(msgspec.json.encode(info))
    assert encoded == {"code": "E_BAD_PARAMS", "message": "a sentence", "key": "", "args": {}}


def test_error_info_carries_a_key_and_named_args() -> None:
    info = messages.ErrorInfo(code="E_X", message="m", key="import.no_crs", args={"count": 3, "scale": 2.5})
    assert (info.key, info.args) == ("import.no_crs", {"count": 3, "scale": 2.5})


def test_message_ref_holds_a_key_raw_args_and_the_english() -> None:
    ref = messages.MessageRef(key="import.no_crs", args={"count": 3}, message="a sentence")
    assert (ref.key, ref.args, ref.message) == ("import.no_crs", {"count": 3}, "a sentence")


def test_every_warning_list_has_a_parallel_list_of_keyed_references() -> None:
    with_warnings = _with_warnings()
    assert len(with_warnings) >= 10
    for cls in with_warnings:
        names = cls.__struct_fields__
        assert "warning_refs" in names, cls.__name__
        assert names.index("warning_refs") == names.index("warnings") + 1, cls.__name__


def test_warning_refs_default_to_empty_so_existing_results_still_decode() -> None:
    for cls in _with_warnings():
        fields = {field.name: field for field in msgspec.structs.fields(cls)}
        assert fields["warning_refs"].default == (), cls.__name__
