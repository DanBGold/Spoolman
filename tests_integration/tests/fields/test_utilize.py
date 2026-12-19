"""Integration tests for the custom extra fields system."""

import json

import httpx

from ..conftest import URL, assert_httpx_code, assert_httpx_success


def test_add_vendor_with_extra_field():
    """Test adding a vendor with a custom field."""
    result = httpx.post(
        f"{URL}/api/v1/field/vendor/mytextfield",
        json={
            "name": "My text field",
            "field_type": "text",
            "default_value": json.dumps("Hello World"),
        },
    )
    assert_httpx_success(result)

    result = httpx.post(
        f"{URL}/api/v1/vendor",
        json={
            "name": "My Vendor",
            "extra": {
                "mytextfield": '"My Value"',
            },
        },
    )
    assert_httpx_success(result)

    # Verify
    result = httpx.get(f"{URL}/api/v1/vendor/{result.json()['id']}")
    assert_httpx_success(result)
    vendor = result.json()
    assert vendor["name"] == "My Vendor"
    assert vendor["extra"] == {"mytextfield": '"My Value"'}

    # Clean up
    result = httpx.delete(f"{URL}/api/v1/field/vendor/mytextfield")
    assert_httpx_success(result)

    result = httpx.delete(f"{URL}/api/v1/vendor/{vendor['id']}")
    assert_httpx_success(result)


def test_add_vendor_with_invalid_extra_field():
    """Test adding a vendor with an invalid custom field."""
    result = httpx.post(
        f"{URL}/api/v1/vendor",
        json={
            "name": "My Vendor",
            "extra": {
                "somefield": 42,
            },
        },
    )
    assert_httpx_code(result, 422)


def test_add_vendor_with_extra_field_then_delete():
    """Test adding a vendor with an extra field, then delete the field.

    Vendor GET response should then not contain the extra field.
    """
    result = httpx.post(
        f"{URL}/api/v1/field/vendor/mytextfield",
        json={
            "name": "My text field",
            "field_type": "text",
            "default_value": json.dumps("Hello World"),
        },
    )
    assert_httpx_success(result)

    result = httpx.post(
        f"{URL}/api/v1/vendor",
        json={
            "name": "My Vendor",
            "extra": {
                "mytextfield": '"My Value"',
            },
        },
    )
    assert_httpx_success(result)

    # Verify
    result = httpx.get(f"{URL}/api/v1/vendor/{result.json()['id']}")
    assert_httpx_success(result)
    vendor = result.json()
    assert vendor["name"] == "My Vendor"
    assert vendor["extra"] == {"mytextfield": '"My Value"'}

    # Remove field
    result = httpx.delete(f"{URL}/api/v1/field/vendor/mytextfield")
    assert_httpx_success(result)

    # Verify
    result = httpx.get(f"{URL}/api/v1/vendor/{vendor['id']}")
    assert_httpx_success(result)
    vendor = result.json()
    assert vendor["name"] == "My Vendor"
    assert "extra" not in vendor or vendor["extra"] == {}

    result = httpx.delete(f"{URL}/api/v1/vendor/{vendor['id']}")
    assert_httpx_success(result)


def test_update_existing_vendor_with_new_extra_field():
    """Test updating an existing vendor with a new extra field."""
    result = httpx.post(
        f"{URL}/api/v1/vendor",
        json={
            "name": "My Vendor",
        },
    )
    assert_httpx_success(result)
    vendor_id = result.json()["id"]

    result = httpx.post(
        f"{URL}/api/v1/field/vendor/mytextfield",
        json={
            "name": "My text field",
            "field_type": "text",
            "default_value": json.dumps("Hello World"),
        },
    )
    assert_httpx_success(result)

    result = httpx.patch(
        f"{URL}/api/v1/vendor/{vendor_id}",
        json={
            "extra": {
                "mytextfield": '"My Value"',
            },
        },
    )
    assert_httpx_success(result)

    # Verify
    result = httpx.get(f"{URL}/api/v1/vendor/{vendor_id}")
    assert_httpx_success(result)
    vendor = result.json()
    assert vendor["name"] == "My Vendor"
    assert vendor["extra"] == {"mytextfield": '"My Value"'}

    # Clean up
    result = httpx.delete(f"{URL}/api/v1/field/vendor/mytextfield")
    assert_httpx_success(result)

    result = httpx.delete(f"{URL}/api/v1/vendor/{vendor_id}")
    assert_httpx_success(result)


def test_rename_and_remove_choices_updates_vendors():
    """Renaming a choice changes it on every vendor; removing one takes it off them."""
    result = httpx.post(
        f"{URL}/api/v1/field/vendor/mychoices",
        json={"name": "Choices", "field_type": "choice", "choices": ["a", "b", "c"], "multi_choice": False},
    )
    assert_httpx_success(result)
    result = httpx.post(
        f"{URL}/api/v1/field/vendor/mymulti",
        json={"name": "Multi", "field_type": "choice", "choices": ["x", "y", "z"], "multi_choice": True},
    )
    assert_httpx_success(result)

    ids = []
    for single, multi in (("a", ["x", "y"]), ("b", ["y", "z"]), ("c", ["z"])):
        result = httpx.post(
            f"{URL}/api/v1/vendor",
            json={
                "name": f"Choice vendor {single}",
                "extra": {"mychoices": json.dumps(single), "mymulti": json.dumps(multi)},
            },
        )
        assert_httpx_success(result)
        ids.append(result.json()["id"])

    # Rename a -> A, remove b; rename x -> X, remove z.
    result = httpx.post(
        f"{URL}/api/v1/field/vendor/mychoices",
        json={
            "name": "Choices",
            "field_type": "choice",
            "choices": ["A", "c"],
            "multi_choice": False,
            "renamed_choices": {"a": "A"},
        },
    )
    assert_httpx_success(result)
    assert "renamed_choices" not in next(f for f in result.json() if f["key"] == "mychoices")
    result = httpx.post(
        f"{URL}/api/v1/field/vendor/mymulti",
        json={
            "name": "Multi",
            "field_type": "choice",
            "choices": ["X", "y"],
            "multi_choice": True,
            "renamed_choices": {"x": "X"},
        },
    )
    assert_httpx_success(result)

    extras = [httpx.get(f"{URL}/api/v1/vendor/{i}").json()["extra"] for i in ids]
    assert extras[0] == {"mychoices": '"A"', "mymulti": '["X", "y"]'}
    assert extras[1] == {"mymulti": '["y"]'}
    assert extras[2] == {"mychoices": '"c"'}

    # A rename must point at one of the new choices.
    result = httpx.post(
        f"{URL}/api/v1/field/vendor/mychoices",
        json={
            "name": "Choices",
            "field_type": "choice",
            "choices": ["A", "c"],
            "multi_choice": False,
            "renamed_choices": {"c": "missing"},
        },
    )
    assert_httpx_code(result, 400)

    # Clean up
    for i in ids:
        assert_httpx_success(httpx.delete(f"{URL}/api/v1/vendor/{i}"))
    assert_httpx_success(httpx.delete(f"{URL}/api/v1/field/vendor/mychoices"))
    assert_httpx_success(httpx.delete(f"{URL}/api/v1/field/vendor/mymulti"))


def test_convert_integer_field_to_character():
    """An integer field whose values are all single digits can become a character field."""
    result = httpx.post(
        f"{URL}/api/v1/field/vendor/myshelf",
        json={"name": "Shelf", "field_type": "integer", "default_value": "2"},
    )
    assert_httpx_success(result)
    ids = []
    for value in (1, 7, 12):
        result = httpx.post(
            f"{URL}/api/v1/vendor",
            json={"name": f"Shelf vendor {value}", "extra": {"myshelf": json.dumps(value)}},
        )
        assert_httpx_success(result)
        ids.append(result.json()["id"])

    as_character = {"name": "Shelf", "field_type": "character", "default_value": "2"}
    # 12 has two digits: refused, and nothing changes.
    result = httpx.post(f"{URL}/api/v1/field/vendor/myshelf", json=as_character)
    assert_httpx_code(result, 400)
    assert "12" in result.json()["message"]
    assert httpx.get(f"{URL}/api/v1/vendor/{ids[0]}").json()["extra"] == {"myshelf": "1"}
    assert (
        next(f for f in httpx.get(f"{URL}/api/v1/field/vendor").json() if f["key"] == "myshelf")["field_type"]
        == "integer"
    )

    assert_httpx_success(httpx.patch(f"{URL}/api/v1/vendor/{ids[2]}", json={"extra": {"myshelf": "2"}}))
    result = httpx.post(f"{URL}/api/v1/field/vendor/myshelf", json=as_character)
    assert_httpx_success(result)
    field = next(f for f in result.json() if f["key"] == "myshelf")
    assert field["field_type"] == "character"
    assert field["default_value"] == '"2"'
    extras = [httpx.get(f"{URL}/api/v1/vendor/{i}").json()["extra"] for i in ids]
    assert extras == [{"myshelf": '"1"'}, {"myshelf": '"7"'}, {"myshelf": '"2"'}]

    # Character values are exactly one character.
    assert_httpx_code(httpx.patch(f"{URL}/api/v1/vendor/{ids[0]}", json={"extra": {"myshelf": '"AB"'}}), 400)
    assert_httpx_success(httpx.patch(f"{URL}/api/v1/vendor/{ids[0]}", json={"extra": {"myshelf": '"B"'}}))
    # Filtering matches the character exactly.
    result = httpx.get(f"{URL}/api/v1/vendor", params={"extra.myshelf": "7"})
    assert_httpx_success(result)
    assert [v["id"] for v in result.json()] == [ids[1]]

    # There is no way back to integer.
    result = httpx.post(f"{URL}/api/v1/field/vendor/myshelf", json={"name": "Shelf", "field_type": "integer"})
    assert_httpx_code(result, 400)

    for i in ids:
        assert_httpx_success(httpx.delete(f"{URL}/api/v1/vendor/{i}"))
    assert_httpx_success(httpx.delete(f"{URL}/api/v1/field/vendor/myshelf"))
