"""Renaming and removing the choices of choice-type extra fields."""

import json

import pytest

from spoolman.extra_fields import _choice_changes, _remap_value


def test_choice_changes() -> None:
    changes = _choice_changes(["a", "b", "c"], ["A", "c", "d"], {"a": "A"})
    assert changes == {"a": "A", "b": None}


def test_rename_must_name_existing_and_new_choices() -> None:
    with pytest.raises(ValueError, match="not an existing choice"):
        _choice_changes(["a"], ["b"], {"x": "b"})
    with pytest.raises(ValueError, match="not one of the choices"):
        _choice_changes(["a"], ["b"], {"a": "c"})


def test_remap_single_value() -> None:
    changes = {"a": "A", "b": None}
    assert _remap_value(json.dumps("a"), changes, multi=False) == json.dumps("A")
    assert _remap_value(json.dumps("b"), changes, multi=False) is None
    assert _remap_value(json.dumps("c"), changes, multi=False) == json.dumps("c")


def test_remap_multi_value() -> None:
    changes = {"a": "c", "b": None}
    # Renamed, removed, and merged into a choice the item already had (no duplicate).
    assert _remap_value(json.dumps(["a", "b", "c"]), changes, multi=True) == json.dumps(["c"])
    assert _remap_value(json.dumps(["b"]), changes, multi=True) == "[]"
    assert _remap_value("not json", changes, multi=True) == "not json"


def test_integer_as_character() -> None:
    from spoolman.extra_fields import _integer_as_character  # noqa: PLC0415

    assert _integer_as_character("3") == json.dumps("3")
    assert _integer_as_character("0") == json.dumps("0")
    for bad in ("12", "-1", "true", '"a"', "1.5"):
        with pytest.raises(ValueError):  # noqa: PT011
            _integer_as_character(bad)


def test_character_values() -> None:
    from spoolman.extra_field_registry import (  # noqa: PLC0415
        ExtraFieldParameters,
        ExtraFieldType,
        validate_extra_field_value,
    )

    field = ExtraFieldParameters(name="Shelf", field_type=ExtraFieldType.character)
    validate_extra_field_value(field, json.dumps("3"))
    validate_extra_field_value(field, json.dumps("B"))
    for bad in (json.dumps("12"), json.dumps(""), "3"):
        with pytest.raises(ValueError):  # noqa: PT011
            validate_extra_field_value(field, bad)
