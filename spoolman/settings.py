"""Settings that can be changed by the user.

All settings are JSON encoded and stored in the database.
"""

import json
from dataclasses import dataclass
from enum import Enum


class SettingType(Enum):
    """The type of a setting."""

    BOOLEAN = "boolean"
    NUMBER = "number"
    STRING = "string"
    ARRAY = "array"
    OBJECT = "object"


@dataclass
class SettingDefinition:
    """A setting that can be changed by the user."""

    key: str
    type: SettingType
    default: str

    def validate_type(self, value: str) -> None:  # noqa: C901
        """Validate that the value has the correct type."""
        obj = json.loads(value)
        if self.type == SettingType.BOOLEAN:
            if not isinstance(obj, bool):
                raise ValueError(f"Setting {self.key} must be a boolean.")
        elif self.type == SettingType.NUMBER:
            if not isinstance(obj, (int, float)):
                raise ValueError(f"Setting {self.key} must be a number.")
        elif self.type == SettingType.STRING:
            if not isinstance(obj, str):
                raise ValueError(f"Setting {self.key} must be a string.")
        elif self.type == SettingType.ARRAY:
            if not isinstance(obj, list):
                raise ValueError(f"Setting {self.key} must be an array.")
        elif self.type == SettingType.OBJECT:  # noqa: SIM102
            if not isinstance(obj, dict):
                raise ValueError(f"Setting {self.key} must be an object.")


SETTINGS: dict[str, SettingDefinition] = {}


def register_setting(key: str, typ: SettingType, default: str) -> None:
    """Register a setting."""
    SETTINGS[key] = SettingDefinition(key, typ, default)


def parse_setting(key: str) -> SettingDefinition:
    """Parse a setting key."""
    if key not in SETTINGS:
        raise ValueError(f"Setting {key} does not exist.")
    return SETTINGS[key]


register_setting("currency", SettingType.STRING, json.dumps("EUR"))
register_setting("round_prices", SettingType.BOOLEAN, json.dumps(obj=False))
register_setting("print_presets", SettingType.ARRAY, json.dumps([]))
register_setting("label_designs", SettingType.ARRAY, json.dumps([]))
# Saved table-report designs for the report generator, stored like label_designs.
register_setting("report_designs", SettingType.ARRAY, json.dumps([]))
# Units the label designer shows lengths in ("metric" = mm, "imperial" = inches).
# Designs are always stored in mm; this only changes display and entry.
register_setting("label_units", SettingType.STRING, json.dumps("metric"))
# Printer (CUPS queue name on the host) for server-side printing; "" = the host's default.
register_setting("print_printer", SettingType.STRING, json.dumps(""))
# What each printer is for: {CUPS queue name: "label" | "report"}; a printer left out takes both.
register_setting("print_printer_roles", SettingType.OBJECT, json.dumps({}))
# Spool ids marked "needs a new label" (e.g. after scanning it into a new location); the label
# designer pre-selects them for printing and drops them once printed.
register_setting("label_print_queue", SettingType.ARRAY, json.dumps([]))
# The print options last used on a Brother P-touch (copies, quality, cutting, mirror), offered
# again in its print dialog next time.
register_setting("ptouch_print_options", SettingType.OBJECT, json.dumps({}))

# The 3D printers (Utilities > 3D printers): each has an id, a name, brand and model, and the
# location it stands at, as the values of the first two location extra fields (room = printer type,
# rack = printer number). Used to send filament details to a printer when a spool moves there.
register_setting("printers_3d", SettingType.ARRAY, json.dumps([]))

register_setting("extra_fields_vendor", SettingType.ARRAY, json.dumps([]))
register_setting("extra_fields_filament", SettingType.ARRAY, json.dumps([]))
register_setting("extra_fields_spool", SettingType.ARRAY, json.dumps([]))
register_setting("base_url", SettingType.STRING, json.dumps(""))

register_setting("locations", SettingType.ARRAY, json.dumps([]))
# When on, a spool's location is built from its extra fields that are flagged "location",
# joined by location_separator, and can no longer be set directly (see spoolman.spool_location).
register_setting("location_from_extra_fields", SettingType.BOOLEAN, json.dumps(obj=False))
register_setting("location_separator", SettingType.STRING, json.dumps(" - "))
register_setting("locations_spoolorders", SettingType.OBJECT, json.dumps({}))

# The dashboard groups spools by a field the user picks (location, lot_nr, material, or a spool
# extra field), so its layout is stored per field rather than per location like the two settings
# above. dashboard_groups maps a field key to its ordered group keys ("" being the unset group);
# dashboard_spoolorders maps a field key to a group key to its ordered spool ids.
register_setting("dashboard_groups", SettingType.OBJECT, json.dumps({}))
register_setting("dashboard_spoolorders", SettingType.OBJECT, json.dumps({}))
