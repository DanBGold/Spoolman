"""Custom/extra fields for spoolman entities."""

import json
import logging

import sqlalchemy
from fastapi.encoders import jsonable_encoder
from sqlalchemy.ext.asyncio import AsyncSession

from spoolman.database import filament as db_filament
from spoolman.database import models
from spoolman.database import setting as db_setting
from spoolman.database import spool as db_spool
from spoolman.database import vendor as db_vendor
from spoolman.exceptions import ItemNotFoundError
from spoolman.extra_field_registry import (
    CONVERTIBLE_TYPES,
    EntityType,
    ExtraField,
    ExtraFieldParameters,
    ExtraFieldType,
    add_or_update_extra_field,
    extra_field_cache,
    get_extra_fields,
    validate_extra_field,
    validate_extra_field_dict,
    validate_extra_field_value,
)
from spoolman.settings import parse_setting

logger = logging.getLogger(__name__)

__all__ = [
    "EntityType",
    "ExtraField",
    "ExtraFieldParameters",
    "ExtraFieldType",
    "add_or_update_extra_field",
    "delete_extra_field",
    "extra_field_cache",
    "get_extra_fields",
    "populate_with_defaults",
    "update_extra_field",
    "validate_extra_field",
    "validate_extra_field_dict",
    "validate_extra_field_value",
]


async def delete_extra_field(db: AsyncSession, entity_type: EntityType, key: str) -> None:
    """Delete an extra field for a specific entity type."""
    extra_fields = await get_extra_fields(db, entity_type)

    # Check if the field exists
    if not any(field.key == key for field in extra_fields):
        raise ItemNotFoundError(f"Extra field with key {key} does not exist.")

    extra_fields = [field for field in extra_fields if field.key != key]

    setting_def = parse_setting(f"extra_fields_{entity_type.name}")
    await db_setting.update(db=db, definition=setting_def, value=json.dumps(jsonable_encoder(extra_fields)))

    # Update cache
    extra_field_cache[entity_type] = extra_fields

    logger.info("Deleted extra field %r for entity type %r.", key, entity_type.name)

    if entity_type == EntityType.vendor:
        await db_vendor.clear_extra_field(db, key)
    elif entity_type == EntityType.filament:
        await db_filament.clear_extra_field(db, key)
    elif entity_type == EntityType.spool:
        await db_spool.clear_extra_field(db, key)
    else:
        raise ValueError(f"Unknown entity type {entity_type.name}.")


FIELD_MODELS = {
    EntityType.vendor: models.VendorField,
    EntityType.filament: models.FilamentField,
    EntityType.spool: models.SpoolField,
}


def _choice_changes(
    old_choices: list[str],
    new_choices: list[str],
    renamed: dict[str, str],
) -> dict[str, str | None]:
    """Map each old choice that changes to its new name, or to None when it is removed."""
    for old, new in renamed.items():
        if old not in old_choices:
            raise ValueError(f"Cannot rename {old!r}: it is not an existing choice.")
        if new not in new_choices:
            raise ValueError(f"Cannot rename {old!r} to {new!r}: {new!r} is not one of the choices.")
    changes: dict[str, str | None] = {}
    for old in old_choices:
        if old in renamed and renamed[old] != old:
            changes[old] = renamed[old]
        elif old not in new_choices:
            changes[old] = None
    return changes


def _remap_value(value: str, changes: dict[str, str | None], *, multi: bool) -> str | None:
    """Apply choice changes to a stored (JSON) value. None means the value goes away."""
    try:
        data = json.loads(value)
    except json.JSONDecodeError:
        return value
    if multi:
        if not isinstance(data, list):
            return value
        out: list[str] = []
        for item in data:
            mapped = changes.get(item, item) if isinstance(item, str) else item
            if mapped is not None and mapped not in out:
                out.append(mapped)
        return json.dumps(out)
    if not isinstance(data, str) or data not in changes:
        return value
    mapped = changes[data]
    return None if mapped is None else json.dumps(mapped)


def _integer_as_character(value: str) -> str:
    """Convert a stored integer value to a one-character value, or raise if it has more digits."""
    try:
        data = json.loads(value)
    except json.JSONDecodeError:
        data = value
    text = str(data)
    if isinstance(data, bool) or not isinstance(data, int) or len(text) != 1:
        raise ValueError(text)
    return json.dumps(text)


async def _convert_to_character(db: AsyncSession, entity_type: EntityType, extra_field: ExtraField) -> ExtraField:
    """Turn an integer field's stored values (and default) into single characters.

    Every value must be a single digit (0-9); otherwise nothing changes and the values that
    don't fit are named in the error.
    """
    model = FIELD_MODELS[entity_type]
    rows = (await db.execute(sqlalchemy.select(model).where(model.key == extra_field.key))).scalars().all()
    bad: set[str] = set()
    converted: list[tuple[models.Base, str]] = []
    for row in rows:
        try:
            converted.append((row, _integer_as_character(row.value)))
        except ValueError as e:  # noqa: PERF203
            bad.add(str(e))
    default = extra_field.default_value
    if default is not None:
        try:
            default = _integer_as_character(default)
        except ValueError:
            try:
                # The client may already send the default as a character.
                validate_extra_field_value(
                    extra_field.model_copy(update={"default_value": None}),
                    default,
                )
            except ValueError as e:
                raise ValueError(f"Default value is not valid: {e}") from None
    if bad:
        raise ValueError(
            "Only fields whose values are all single digits can become Character fields. "
            f"Values with more than one digit: {', '.join(sorted(bad, key=lambda v: (len(v), v)))}.",
        )
    for row, value in converted:
        row.value = value  # type: ignore[attr-defined]
    logger.info(
        "Converting extra field %r for %r from integer to character: %d stored values.",
        extra_field.key,
        entity_type.name,
        len(converted),
    )
    return extra_field.model_copy(update={"default_value": default})


async def _change_type(
    db: AsyncSession,
    entity_type: EntityType,
    extra_field: ExtraField,
    renamed_choices: dict[str, str] | None,
) -> None:
    """Save a field that changes type (integer to character), converting its stored values."""
    if renamed_choices:
        raise ValueError("Only existing choices of a choice field can be renamed.")
    extra_field = await _convert_to_character(db, entity_type, extra_field)
    try:
        await add_or_update_extra_field(db, entity_type, extra_field, allow_type_change=True)
    except ValueError:
        await db.rollback()
        raise


async def update_extra_field(
    db: AsyncSession,
    entity_type: EntityType,
    extra_field: ExtraField,
    renamed_choices: dict[str, str] | None = None,
) -> None:
    """Add or update an extra field, carrying renamed and removed choices over to stored values.

    An integer field can also become a character field when every stored value is a single
    digit; the values are converted to match.
    """
    extra_fields = await get_extra_fields(db, entity_type)
    existing = next((field for field in extra_fields if field.key == extra_field.key), None)
    if existing is not None and (existing.field_type, extra_field.field_type) in CONVERTIBLE_TYPES:
        await _change_type(db, entity_type, extra_field, renamed_choices)
        return
    changes: dict[str, str | None] = {}
    if (
        existing is not None
        and existing.field_type == ExtraFieldType.choice
        and extra_field.field_type == ExtraFieldType.choice
        and existing.choices
        and extra_field.choices
    ):
        changes = _choice_changes(existing.choices, extra_field.choices, renamed_choices or {})
    elif renamed_choices:
        raise ValueError("Only existing choices of a choice field can be renamed.")

    if changes and extra_field.default_value is not None:
        default = _remap_value(extra_field.default_value, changes, multi=bool(extra_field.multi_choice))
        if default == "[]":
            default = None
        extra_field = extra_field.model_copy(update={"default_value": default})

    await add_or_update_extra_field(db, entity_type, extra_field)
    if not changes:
        return

    model = FIELD_MODELS[entity_type]
    rows = (await db.execute(sqlalchemy.select(model).where(model.key == extra_field.key))).scalars().all()
    changed = 0
    for row in rows:
        value = _remap_value(row.value, changes, multi=bool(extra_field.multi_choice))
        if value == row.value:
            continue
        changed += 1
        if value is None or value == "[]":
            await db.delete(row)
        else:
            row.value = value
    await db.commit()
    logger.info(
        "Changed choices of extra field %r for %r (%s); updated %d stored values.",
        extra_field.key,
        entity_type.name,
        ", ".join(f"{old!r} -> {new!r}" for old, new in changes.items()),
        changed,
    )


async def populate_with_defaults(db: AsyncSession, entity_type: EntityType, existing: dict[str, str]) -> None:
    """Populate the given list of extra fields with defaults."""
    extra_fields = await get_extra_fields(db, entity_type)
    for extra_field in extra_fields:
        if extra_field.default_value is None:
            continue
        if extra_field.key in existing:
            continue
        existing[extra_field.key] = extra_field.default_value
