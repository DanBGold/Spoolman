"""Send filament details to 3D printers, and count the filament they use.

The 3D printers are listed in the ``printers_3d`` setting (Utilities > 3D printers). A printer
stands at a location made of the spool extra fields flagged ``location``, in field order:

1. room -- the printer type (e.g. "K2 Plus"),
2. rack -- the printer number among printers of that type,
3. shelf -- the CFS box (1-4, or 0 for the spool holder on the back),
4. container -- the slot in that box (1-4, or A-D).

A printer with an address and the ``creality_k`` connection (a Creality K-series printer with a
CFS, such as the K2 Plus) is talked to in two ways:

* When a spool is moved into one of its slots, or the spool's filament changes, the slot's
  material (type, brand, name, colour, temperature range) is written over the printer's own
  WebSocket on port 9999, the way Creality Print does it (``modifyMaterial``). Slots holding a
  spool with an RFID tag are left alone: the printer takes those details from the tag. Writes
  wait while the printer prints.
* When a spool leaves the spool holder (moved, archived or deleted) and no other spool is there,
  the holder's material is written blank. CFS slots are not: the CFS senses that a slot is empty.
* Every few seconds the printer's Moonraker (port 7125) is asked which slot feeds the nozzle and
  how much filament the current print has used; the difference since the last look is taken
  off the spool at that slot.

The protocol on port 9999 is not documented by Creality; it follows the community notes in
https://github.com/DaviBe92/k2-websocket-re.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from collections import deque
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import httpx
import sqlalchemy

from spoolman.database import models
from spoolman.database import setting as db_setting
from spoolman.exceptions import ItemNotFoundError
from spoolman.extra_field_registry import EntityType, get_extra_fields
from spoolman.settings import parse_setting

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from scheduler.asyncio.scheduler import Scheduler
    from sqlalchemy.ext.asyncio import AsyncSession

    from spoolman.api.v1.models import Spool

logger = logging.getLogger(__name__)

CONNECTION_CREALITY = "creality_k"
WS_PORT = 9999
MOONRAKER_PORT = 7125
POLL_SECONDS = 5
SLOT_LETTERS = "ABCD"
BUSY_STATES = {"printing", "paused"}
# Klipper reports filament used in mm; anything bigger than this between two looks five seconds
# apart is not filament (a counter from an earlier job, say) and is not taken off a spool.
MAX_DELTA_MM = 20000.0


# -- Printers and locations ---------------------------------------------------------------------


@dataclass(frozen=True)
class Printer:
    """A 3D printer from the printers_3d setting."""

    id: str
    name: str
    room: str
    rack: str
    address: str
    connection: str

    @property
    def connected(self) -> bool:
        """Whether Spoolman talks to this printer."""
        return self.connection == CONNECTION_CREALITY and bool(self.address)


@dataclass(frozen=True)
class SlotRef:
    """A CFS slot of a printer: box 0 is the spool holder, boxes 1-4 the CFS units; slot 0-3."""

    printer: Printer
    box: int
    slot: int

    def label(self) -> str:
        """How the slot is named to people, e.g. "CFS 2 slot B" or "spool holder"."""
        if self.box == 0:
            return "spool holder"
        return f"CFS {self.box} slot {SLOT_LETTERS[self.slot]}"


def parse_printers(raw: object) -> list[Printer]:
    """Read the printers_3d setting's value, skipping anything that isn't a printer."""
    if not isinstance(raw, list):
        return []
    out: list[Printer] = []
    for item in raw:
        if not isinstance(item, dict) or not item.get("id"):
            continue

        def text(key: str, item: dict[str, Any] = item) -> str:
            value = item.get(key)
            return str(value).strip() if isinstance(value, (str, int)) else ""

        out.append(
            Printer(
                id=text("id"),
                name=text("name"),
                room=text("room"),
                rack=text("rack"),
                address=text("address"),
                connection=text("connection"),
            ),
        )
    return out


def _json_text(raw: str | None) -> str:
    """Return the text of an extra field value (stored as JSON), or "" when unset or not text."""
    if raw is None:
        return ""
    try:
        value = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return ""
    if isinstance(value, bool) or value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip() if isinstance(value, (str, int, float)) else ""


def parse_box(text: str) -> int | None:
    """Return the CFS box number in the shelf field: 0 (spool holder) to 4."""
    return int(text) if text.isdigit() and 0 <= int(text) <= 4 else None  # noqa: PLR2004


def parse_slot(text: str) -> int | None:
    """Return the slot index 0-3 in the container field: 1-4 or A-D."""
    t = text.upper()
    if len(t) == 1 and t in SLOT_LETTERS:
        return SLOT_LETTERS.index(t)
    if t.isdigit() and 1 <= int(t) <= 4:  # noqa: PLR2004
        return int(t) - 1
    return None


def slot_of(extra: dict[str, str], keys: list[str], printers: list[Printer]) -> SlotRef | None:
    """Return the connected printer slot a spool's location extra fields point at, if any."""
    if len(keys) < 4:  # noqa: PLR2004
        return None
    room, rack, shelf, container = (_json_text(extra.get(k)) for k in keys[:4])
    printer = next((p for p in printers if p.connected and p.room == room and p.rack == rack), None)
    if printer is None:
        return None
    box = parse_box(shelf)
    if box == 0:
        # The spool holder has one place, whatever the slot field says.
        return SlotRef(printer=printer, box=0, slot=0)
    slot = parse_slot(container)
    if box is None or slot is None:
        return None
    return SlotRef(printer=printer, box=box, slot=slot)


@dataclass(frozen=True)
class Place:
    """A slot of any listed printer, connected or not; slots written "B" and "2" are the same."""

    printer_id: str
    shelf: str
    container: str


def place_of(extra: dict[str, str], keys: list[str], printers: list[Printer]) -> Place | None:
    """Return the printer slot a spool's location fields name, or None if they don't name one.

    A printer's room and rack without a slot (or spool holder) is no particular place in it, and
    may hold any number of spools.
    """
    if len(keys) < 4:  # noqa: PLR2004
        return None
    room, rack, shelf, container = (_json_text(extra.get(k)) for k in keys[:4])
    printer = next((p for p in printers if room and p.room == room and p.rack == rack), None)
    if printer is None:
        return None
    if shelf == "0":
        return Place(printer.id, "0", "")
    if not container:
        return None
    slot = parse_slot(container)
    return Place(printer.id, shelf, container if slot is None else str(slot + 1))


# -- What a slot is told -----------------------------------------------------------------------

# Nozzle temperature ranges by material, used when the filament has no extruder temperature.
# They match the ranges the printer shows for its own materials.
_TEMP_RANGES: list[tuple[str, int, int]] = [
    ("PETG", 220, 270),
    ("PLA", 190, 240),
    ("ABS", 240, 280),
    ("ASA", 240, 280),
    ("TPU", 200, 240),
    ("PC", 260, 300),
    ("PA", 250, 300),
    ("NYLON", 250, 300),
    ("PVA", 190, 220),
    ("HIPS", 220, 250),
]


def _color(hex_value: str | None, multi: str | None) -> str | None:
    """#rrggbb from the filament's colour, or its first colour when it has several."""
    candidate = hex_value or (multi.split(",")[0] if multi else None)
    if not candidate:
        return None
    c = candidate.strip().lstrip("#")[:6]
    if len(c) != 6 or any(ch not in "0123456789abcdefABCDEF" for ch in c):  # noqa: PLR2004
        return None
    return "#" + c.lower()


def material_payload(spool: Spool, ref: SlotRef) -> dict[str, Any] | None:
    """Build the modifyMaterial message body for a spool in a slot; None when its type is unknown."""
    f = spool.filament
    material = (f.material or "").strip()
    if not material:
        return None
    payload: dict[str, Any] = {"boxId": ref.box, "id": ref.slot, "type": material}
    if f.vendor is not None and f.vendor.name:
        payload["vendor"] = f.vendor.name
    payload["name"] = (f.name or material)[:32]
    color = _color(f.color_hex, f.multi_color_hexes)
    if color:
        payload["color"] = color
    temps: tuple[int, int] | None = None
    if f.settings_extruder_temp:
        temps = (f.settings_extruder_temp - 30, f.settings_extruder_temp + 20)
    else:
        upper = material.upper()
        temps = next(((lo, hi) for key, lo, hi in _TEMP_RANGES if key in upper), None)
    if temps:
        payload["minTemp"] = max(150, temps[0])
        payload["maxTemp"] = min(350, max(temps[1], payload["minTemp"]))
    return payload


# -- Which slot is feeding, and how much was used ---------------------------------------------


def active_slot(box_status: dict[str, Any] | None) -> tuple[int, int] | None:
    """Return the (box, slot) feeding the nozzle per Moonraker's `box` object, or None if unknown.

    Each CFS unit is ``T1``..``T4``, whose ``filament`` is the letter of the loaded slot ("A"-"D")
    or "None". With no CFS slot loaded the printer feeds from the spool holder: box 0.
    """
    if not isinstance(box_status, dict):
        return None
    for n in range(1, 5):
        unit = box_status.get(f"T{n}")
        if isinstance(unit, dict):
            letter = str(unit.get("filament", "")).upper()
            if len(letter) == 1 and letter in SLOT_LETTERS:
                return (n, SLOT_LETTERS.index(letter))
    return (0, 0)


@dataclass
class UsageState:
    """What the last look at a printer's print found."""

    filename: str
    used: float
    state: str = ""


def usage_delta(prev: UsageState | None, filename: str, used: float, state: str) -> float:
    """Return the filament used (mm) since the previous look; 0 for the first look or when idle.

    Klipper's print_stats.filament_used counts from 0 for every print, so a different file or a
    smaller count means a new print, whose whole count is new filament. The look right after a
    print ends still counts what that print used since the look before.
    """
    if prev is None:
        return 0.0
    finishing = prev.state in BUSY_STATES and filename == prev.filename
    if state not in BUSY_STATES and not finishing:
        return 0.0
    delta = used if (filename != prev.filename or used < prev.used) else used - prev.used
    return delta if 0 < delta <= MAX_DELTA_MM else 0.0


# -- Talking to the printer ---------------------------------------------------------------------


@dataclass
class PrinterStatus:
    """What Spoolman last learnt about a printer, shown on the 3D printers page."""

    online: bool = False
    state: str = ""
    active: str = ""
    checked: float = 0.0
    # Slots to bring up to date once the print ends -> the spool to prefer there, if known.
    pending: dict[tuple[int, int], int | None] = field(default_factory=dict)


_status: dict[str, PrinterStatus] = {}
_usage: dict[str, UsageState] = {}
_events: deque[dict[str, Any]] = deque(maxlen=40)
# The slot and filament each spool was last seen with, so a spool update that changes neither
# (filament being used, a comment edited) doesn't rewrite the slot.
_seen: dict[int, tuple[SlotRef | None, int]] = {}
_started = False
# Whether any printer is connected, as of the last look (every few seconds), so spool changes
# cost nothing when no printer is.
_any_connected = False
_poll_lock = asyncio.Lock()
# Slots whose spool changed, by printer id, box and slot -> the spool that moved in, if any.
_dirty: dict[tuple[str, int, int], int | None] = {}
_printer_locks: dict[str, asyncio.Lock] = {}
# How long to let changes settle before writing a slot, so moving a spool field by field, or
# swapping two spools, writes each slot once, with what is there in the end.
SETTLE_SECONDS = 1.0
# The connected printers and location fields that _seen was filled in for.
_primed_for: tuple[list[Printer], list[str]] | None = None


def _event(printer: Printer | None, message: str, *, error: bool = False) -> None:
    (logger.warning if error else logger.info)("3D printer %s: %s", printer.name if printer else "-", message)
    _events.appendleft(
        {
            "time": time.time(),
            "printer_id": printer.id if printer else "",
            "printer": printer.name if printer else "",
            "message": message,
            "error": error,
        },
    )


def events() -> list[dict[str, Any]]:
    """Recent sends, deductions and problems, newest first."""
    return list(_events)


def status(printer_id: str) -> PrinterStatus:
    """Return the printer's last known status."""
    return _status.setdefault(printer_id, PrinterStatus())


def all_status() -> dict[str, PrinterStatus]:
    """Every printer Spoolman has looked at, by id."""
    return dict(_status)


@contextlib.asynccontextmanager
async def _cfs_socket(address: str) -> AsyncIterator[Any]:
    import websockets  # noqa: PLC0415 - only needed when a printer is connected

    async with websockets.connect(
        f"ws://{address}:{WS_PORT}",
        subprotocols=["wsslicer"],  # type: ignore[list-item]
        ping_interval=None,
        open_timeout=5,
        close_timeout=2,
    ) as ws:
        yield ws


async def _await_key(ws: Any, key: str, timeout: float = 6.0) -> Any:  # noqa: ANN401
    """Read messages until one carries `key` (answering heartbeats), and return its value."""
    loop = asyncio.get_running_loop()
    end = loop.time() + timeout
    while (left := end - loop.time()) > 0:
        try:
            msg = await asyncio.wait_for(ws.recv(), left)
        except TimeoutError:
            break
        if not isinstance(msg, str) or not msg.startswith("{"):
            continue
        try:
            data = json.loads(msg)
        except json.JSONDecodeError:
            continue
        if data.get("ModeCode") == "heart_beat":
            await ws.send("ok")
            continue
        if key in data:
            return data[key]
        if "err" in data and isinstance(data["err"], dict) and data["err"].get("errcode"):
            raise RuntimeError(f"printer error {data['err']}")
    raise TimeoutError(f"no {key} from printer")


def find_slot(boxes_info: Any, box: int, slot: int) -> dict[str, Any] | None:  # noqa: ANN401
    """Return the slot entry from a boxsInfo reply."""
    if not isinstance(boxes_info, dict):
        return None
    for b in boxes_info.get("materialBoxs") or []:
        if isinstance(b, dict) and b.get("id") == box:
            for m in b.get("materials") or []:
                if isinstance(m, dict) and m.get("id") == slot:
                    return m
    return None


async def read_boxes(address: str) -> Any:  # noqa: ANN401
    """Read the printer's boxsInfo: every CFS unit and slot with what it holds."""
    async with _cfs_socket(address) as ws:
        await ws.send(json.dumps({"method": "get", "params": {"boxsInfo": 1}}))
        return await _await_key(ws, "boxsInfo")


def blank_payload(ref: SlotRef) -> dict[str, Any]:
    """Build the modifyMaterial body that empties a slot.

    The printer has no command to clear a slot; these are the values its own blank slots have.
    """
    return {
        "boxId": ref.box,
        "id": ref.slot,
        "rfid": "0",
        "type": "",
        "vendor": "",
        "name": "",
        "color": "",
        "minTemp": 0,
        "maxTemp": 0,
    }


async def write_slot(address: str, payload: dict[str, Any]) -> str:
    """Write a slot's material; returns "written", or why it wasn't ("rfid", "missing", "blank").

    A payload without a type empties the slot; "blank" means it already was.

    The printer merges the message into the slot. Slots read from an RFID tag (state 2) are not
    editable and are skipped.
    """
    async with _cfs_socket(address) as ws:
        await ws.send(json.dumps({"method": "get", "params": {"boxsInfo": 1}}))
        current = find_slot(await _await_key(ws, "boxsInfo"), payload["boxId"], payload["id"])
        if current is None:
            return "missing"
        if current.get("state") == 2:  # noqa: PLR2004
            return "rfid"
        if not payload["type"] and not str(current.get("type", "")).strip():
            return "blank"
        await ws.send(json.dumps({"method": "set", "params": {"modifyMaterial": payload}}, separators=(",", ":")))
        # Give the printer a moment, then read the slot back to see the write took.
        await asyncio.sleep(1.5)
        await ws.send(json.dumps({"method": "get", "params": {"boxsInfo": 1}}))
        after = find_slot(await _await_key(ws, "boxsInfo"), payload["boxId"], payload["id"]) or {}
        if str(after.get("type", "")).strip() != payload["type"]:
            raise RuntimeError(f"the slot still reads {after.get('type')!r} after the write")
        return "written"


async def _moonraker(address: str, client: httpx.AsyncClient) -> dict[str, Any]:
    r = await client.get(f"http://{address}:{MOONRAKER_PORT}/printer/objects/query?box&print_stats")
    r.raise_for_status()
    return r.json()["result"]["status"]


# -- Database ----------------------------------------------------------------------------------


@contextlib.asynccontextmanager
async def _session() -> AsyncIterator[AsyncSession]:
    from spoolman.database.database import get_db_session  # noqa: PLC0415 - avoids an import cycle

    gen = get_db_session()
    db = await gen.__anext__()
    try:
        yield db
    finally:
        with contextlib.suppress(StopAsyncIteration):
            await gen.__anext__()


async def load_printers(db: AsyncSession) -> list[Printer]:
    """Return the 3D printers from the setting."""
    definition = parse_setting("printers_3d")
    try:
        raw = (await db_setting.get(db, definition)).value
    except ItemNotFoundError:
        raw = definition.default
    try:
        return parse_printers(json.loads(raw))
    except json.JSONDecodeError:
        return []


async def location_keys(db: AsyncSession) -> list[str]:
    """Return the location extra field keys in order: room, rack, CFS box, slot."""
    fields = sorted(
        (f for f in await get_extra_fields(db, EntityType.spool) if f.location),
        key=lambda f: (f.order, f.key),
    )
    return [f.key for f in fields]


async def spools_at(db: AsyncSession, ref: SlotRef, keys: list[str]) -> list[int]:
    """Ids of the unarchived spools whose location is this slot."""
    stmt = (
        sqlalchemy.select(models.Spool.id)
        .where(sqlalchemy.or_(models.Spool.archived.is_(None), models.Spool.archived.is_(False)))
        .where(models.Spool.id.in_(_field_match(keys[0], [ref.printer.room])))
        .where(models.Spool.id.in_(_field_match(keys[1], [ref.printer.rack])))
        .where(models.Spool.id.in_(_field_match(keys[2], [str(ref.box)])))
        .order_by(models.Spool.id)
    )
    if ref.box != 0:
        stmt = stmt.where(
            models.Spool.id.in_(_field_match(keys[3], [str(ref.slot + 1), SLOT_LETTERS[ref.slot]])),
        )
    return list((await db.execute(stmt)).scalars().all())


def _field_match(key: str, texts: list[str]) -> sqlalchemy.Select[tuple[int]]:
    values: list[str] = []
    for t in texts:
        values += [json.dumps(t), json.dumps(t.lower())]
        if t.isdigit():
            values.append(json.dumps(int(t)))
    return sqlalchemy.select(models.SpoolField.spool_id).where(
        models.SpoolField.key == key,
        models.SpoolField.value.in_(values),
    )


# -- Sending -----------------------------------------------------------------------------------


async def send_spool(spool: Spool, ref: SlotRef) -> None:
    """Write a spool's filament into its slot, or queue it while the printer prints."""
    st = status(ref.printer.id)
    if st.state in BUSY_STATES:
        st.pending[(ref.box, ref.slot)] = spool.id
        _event(ref.printer, f"Spool #{spool.id} waits for the print to finish before going to the {ref.label()}.")
        return
    payload = material_payload(spool, ref)
    if payload is None:
        _event(ref.printer, f"Spool #{spool.id} has no material type, so the {ref.label()} was not set.", error=True)
        return
    try:
        result = await write_slot(ref.printer.address, payload)
    except Exception as exc:  # noqa: BLE001 - the printer may be off or answer oddly; report it
        _event(ref.printer, f"Couldn't set the {ref.label()} for spool #{spool.id}: {exc}", error=True)
        return
    if result == "written":
        desc = " ".join(str(payload[k]) for k in ("vendor", "name") if k in payload)
        _event(ref.printer, f"Set the {ref.label()} to spool #{spool.id}: {desc} {payload.get('color', '')}".rstrip())
    elif result == "rfid":
        _event(ref.printer, f"The {ref.label()} holds an RFID-tagged spool; the printer reads it from the tag.")
    else:
        _event(ref.printer, f"The printer has no {ref.label()}.", error=True)


async def clear_slot(ref: SlotRef) -> None:
    """Tell the printer a slot is empty."""
    try:
        result = await write_slot(ref.printer.address, blank_payload(ref))
    except Exception as exc:  # noqa: BLE001 - the printer may be off or answer oddly; report it
        _event(ref.printer, f"Couldn't empty the {ref.label()}: {exc}", error=True)
        return
    if result == "rfid":
        _event(
            ref.printer,
            f"The {ref.label()} still holds an RFID-tagged spool; the printer empties it when you take the spool out.",
        )
    elif result == "missing":
        _event(ref.printer, f"The printer has no {ref.label()}.", error=True)
    else:
        _event(ref.printer, f"The {ref.label()} is empty.")


async def update_slot(ref: SlotRef, preferred: int | None = None) -> None:
    """Make a slot match the spool that is there now.

    With none there, the spool holder is emptied; a CFS slot is left alone, as the CFS senses that
    it is empty. `preferred` is the spool that was just moved in; it wins if several are there.
    """
    st = status(ref.printer.id)
    async with _session() as db:
        ids = await spools_at(db, ref, await location_keys(db))
    if not ids and ref.box != 0:
        st.pending.pop((ref.box, ref.slot), None)
        return
    if st.state in BUSY_STATES:
        st.pending[(ref.box, ref.slot)] = preferred
        what = f"the {ref.label()}" + (f" with spool #{preferred}" if preferred is not None else "")
        _event(ref.printer, f"Waiting for the print to finish before updating {what}.")
        return
    if not ids:
        await clear_slot(ref)
    else:
        await _send_by_id(preferred if preferred in ids else ids[-1], ref)


async def _update_when_settled(ref: SlotRef, moved_in: int | None) -> None:
    key = (ref.printer.id, ref.box, ref.slot)
    if moved_in is None:
        _dirty.setdefault(key, None)
    else:
        _dirty[key] = moved_in
    await asyncio.sleep(SETTLE_SECONDS)
    async with _printer_locks.setdefault(ref.printer.id, asyncio.Lock()):
        if key in _dirty:  # else a change right after this one already took care of it
            await update_slot(ref, _dirty.pop(key))


async def _send_by_id(spool_id: int, ref: SlotRef) -> None:
    from spoolman.api.v1.models import Spool as SpoolModel  # noqa: PLC0415
    from spoolman.database import spool as db_spool  # noqa: PLC0415

    async with _session() as db:
        try:
            item = await db_spool.get_by_id(db, spool_id)
        except ItemNotFoundError:
            return
        model = SpoolModel.from_db(item)
    await send_spool(model, ref)


async def sync_printer(printer_id: str) -> int:
    """Send every spool at a printer's slots now. Returns how many were sent."""
    async with _session() as db:
        printers = await load_printers(db)
        keys = await location_keys(db)
        printer = next((p for p in printers if p.id == printer_id), None)
        if printer is None or not printer.connected or len(keys) < 4:  # noqa: PLR2004
            return 0
        targets: list[tuple[int, SlotRef]] = []
        for box in range(5):
            for slot in range(1 if box == 0 else 4):
                ref = SlotRef(printer=printer, box=box, slot=slot)
                ids = await spools_at(db, ref, keys)
                if ids:
                    targets.append((ids[-1], ref))
    for spool_id, ref in targets:
        await _send_by_id(spool_id, ref)
    if not targets:
        _event(printer, "No spools are at this printer's slots.")
    return len(targets)


def _remember(spool: Spool, ref: SlotRef | None) -> tuple[bool, SlotRef | None]:
    """Record where a spool is.

    Returns whether its slot or filament changed since last seen, and the slot it left, if any.
    """
    key = (ref, spool.filament.id)
    before = _seen.get(spool.id)
    _seen[spool.id] = key
    left = before[0] if before is not None and before[0] != ref else None
    return before != key, left


async def occupants(
    db: AsyncSession,
    extra: dict[str, str | None],
    spool_id: int | None,
) -> tuple[Printer | None, list[Spool]]:
    """Return the other spools already at the printer slot a spool is about to be put in.

    `extra` holds the location fields being changed; the rest come from the spool, if it exists.
    """
    from spoolman.api.v1.models import Spool as SpoolModel  # noqa: PLC0415
    from spoolman.database import spool as db_spool  # noqa: PLC0415

    printers = await load_printers(db)
    keys = await location_keys(db)
    values: dict[str, str] = {}
    if spool_id is not None:
        values = dict(SpoolModel.from_db(await db_spool.get_by_id(db, spool_id)).extra)
    for k, v in extra.items():
        if v is None:
            values.pop(k, None)
        else:
            values[k] = v
    place = place_of(values, keys, printers)
    if place is None:
        return None, []
    printer = next(p for p in printers if p.id == place.printer_id)
    stmt = (
        sqlalchemy.select(models.Spool.id)
        .where(sqlalchemy.or_(models.Spool.archived.is_(None), models.Spool.archived.is_(False)))
        .where(models.Spool.id.in_(_field_match(keys[0], [printer.room])))
        .where(models.Spool.id.in_(_field_match(keys[1], [printer.rack])))
        .order_by(models.Spool.id)
    )
    if spool_id is not None:
        stmt = stmt.where(models.Spool.id != spool_id)
    found = []
    for other_id in (await db.execute(stmt)).scalars().all():
        other = SpoolModel.from_db(await db_spool.get_by_id(db, other_id))
        if place_of(other.extra, keys, printers) == place:
            found.append(other)
    return printer, found


async def on_spool_changed(spool: Spool, *, deleted: bool = False) -> None:
    """Handle a spool change: update the printer slot it moved into, and the one it left."""
    if not _started:
        return
    try:
        if deleted:
            gone = _seen.pop(spool.id, None)
            if gone is not None and gone[0] is not None:
                await _update_when_settled(gone[0], None)
            return
        async with _session() as db:
            printers = await load_printers(db)
            keys = await location_keys(db)
        ref = None if spool.archived else slot_of(spool.extra, keys, printers)
        changed, left = _remember(spool, ref)
        updates = []
        if left is not None:
            updates.append(_update_when_settled(left, None))
        if changed and ref is not None:
            updates.append(_update_when_settled(ref, spool.id))
        await asyncio.gather(*updates)
    except Exception:
        logger.exception("Failed to send spool %s to a 3D printer", spool.id)


def notify(spool: Spool, *, deleted: bool = False) -> None:
    """Hand a spool change to on_spool_changed without holding up the request."""
    if not (_started and _any_connected):
        return
    task = asyncio.get_running_loop().create_task(on_spool_changed(spool, deleted=deleted))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


_tasks: set[asyncio.Task[None]] = set()


# -- Watching printers -------------------------------------------------------------------------


async def _prime(printers: list[Printer], keys: list[str]) -> None:
    """Note where every spool is, so only later moves write slots.

    Done at startup and again whenever the printers or location fields change.
    """
    from spoolman.api.v1.models import Spool as SpoolModel  # noqa: PLC0415
    from spoolman.database import spool as db_spool  # noqa: PLC0415

    async with _session() as db:
        items, _ = await db_spool.find(db=db)
        for item in items:
            model = SpoolModel.from_db(item)
            _remember(model, None if model.archived else slot_of(model.extra, keys, printers))


async def _poll_printer(printer: Printer, keys: list[str], client: httpx.AsyncClient) -> None:
    st = status(printer.id)
    try:
        data = await _moonraker(printer.address, client)
    except Exception:  # noqa: BLE001 - an unreachable printer is normal (switched off)
        if st.online:
            _event(printer, "Not reachable.", error=True)
        st.online = False
        st.checked = time.time()
        return
    if not st.online:
        _event(printer, "Connected.")
    st.online = True
    st.checked = time.time()
    stats = data.get("print_stats") or {}
    state = str(stats.get("state", ""))
    filename = str(stats.get("filename", ""))
    used = float(stats.get("filament_used") or 0.0)
    active = active_slot(data.get("box"))
    st.state = state
    st.active = SlotRef(printer, *active).label() if active else ""

    delta = usage_delta(_usage.get(printer.id), filename, used, state)
    _usage[printer.id] = UsageState(filename=filename, used=used, state=state)
    if delta and active:
        await _deduct(SlotRef(printer, *active), keys, delta)

    if st.pending and state not in BUSY_STATES:
        pending, st.pending = st.pending, {}
        async with _printer_locks.setdefault(printer.id, asyncio.Lock()):
            for (box, slot), spool_id in pending.items():
                await update_slot(SlotRef(printer, box, slot), spool_id)


async def _deduct(ref: SlotRef, keys: list[str], mm: float) -> None:
    from spoolman.database import spool as db_spool  # noqa: PLC0415

    async with _session() as db:
        ids = await spools_at(db, ref, keys)
        if not ids:
            return
        await db_spool.use_length(db, ids[-1], mm)


async def poll() -> None:
    """Look at every connected printer once."""
    if _poll_lock.locked():
        return
    global _any_connected, _primed_for  # noqa: PLW0603
    async with _poll_lock:
        try:
            async with _session() as db:
                printers = [p for p in await load_printers(db) if p.connected]
                keys = await location_keys(db)
            _any_connected = bool(printers) and len(keys) >= 4  # noqa: PLR2004
            if not printers or len(keys) < 4:  # noqa: PLR2004
                return
            if _primed_for != (printers, keys):
                await _prime(printers, keys)
                _primed_for = (printers, keys)
            async with httpx.AsyncClient(timeout=3) as client:
                await asyncio.gather(*(_poll_printer(p, keys, client) for p in printers))
        except Exception:
            logger.exception("Failed to check 3D printers")


def schedule_tasks(scheduler: Scheduler) -> None:
    """Start watching the connected printers."""
    import datetime  # noqa: PLC0415

    global _started  # noqa: PLW0603
    _started = True

    scheduler.once(datetime.timedelta(seconds=0), poll)  # type: ignore[arg-type]
    scheduler.cyclic(datetime.timedelta(seconds=POLL_SECONDS), poll)  # type: ignore[arg-type]
