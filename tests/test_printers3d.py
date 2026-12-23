"""Tests for sending filament details to 3D printers and counting their filament use."""

import asyncio
import contextlib
import json
from collections.abc import AsyncIterator, Iterator
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
import websockets

from spoolman import printers3d
from spoolman.printers3d import (
    Printer,
    SlotRef,
    UsageState,
    active_slot,
    active_tool,
    base_type,
    find_slot,
    match_material,
    material_payload,
    parse_materials,
    parse_printers,
    place_of,
    slot_of,
    u1_payload,
    usage_delta,
)

KEYS = ["room", "rack", "shelf", "container"]
K2 = Printer(id="p1", name="K2 #1", room="K2 Plus", rack="1", address="127.0.0.1", connection="creality_k")
U1 = Printer(id="u1", name="U1", room="U1", rack="1", address="127.0.0.1", connection="snapmaker_u1")


def _extra(room: str, rack: str, shelf: str, container: str | None = None) -> dict[str, str]:
    out = {"room": json.dumps(room), "rack": json.dumps(rack), "shelf": json.dumps(shelf)}
    if container is not None:
        out["container"] = json.dumps(container)
    return out


def test_parse_printers() -> None:
    raw = [
        {
            "id": "p1",
            "name": "K2 #1",
            "room": "K2 Plus",
            "rack": 1,
            "address": " 10.0.0.5 ",
            "connection": "creality_k",
        },
        {"name": "no id"},
        "junk",
    ]
    printers = parse_printers(raw)
    assert printers == [Printer("p1", "K2 #1", "K2 Plus", "1", "10.0.0.5", "creality_k")]
    assert printers[0].connected
    assert not parse_printers("x")
    assert not Printer("p", "n", "K3", "1", "", "creality_k").connected
    assert not Printer("p", "n", "K3", "1", "10.0.0.1", "").connected


def test_slot_of() -> None:
    printers = [K2, Printer("p2", "K2 #2", "K2 Plus", "2", "", "creality_k")]
    assert slot_of(_extra("K2 Plus", "1", "2", "B"), KEYS, printers) == SlotRef(K2, 2, 1)
    assert slot_of(_extra("K2 Plus", "1", "1", "4"), KEYS, printers) == SlotRef(K2, 1, 3)
    # The spool holder has one place.
    assert slot_of(_extra("K2 Plus", "1", "0"), KEYS, printers) == SlotRef(K2, 0, 0)
    # Not a slot: no slot, slot out of range, box out of range.
    assert slot_of(_extra("K2 Plus", "1", "2"), KEYS, printers) is None
    assert slot_of(_extra("K2 Plus", "1", "2", "5"), KEYS, printers) is None
    assert slot_of(_extra("K2 Plus", "1", "7", "1"), KEYS, printers) is None
    # A printer without an address isn't connected; another room isn't a printer.
    assert slot_of(_extra("K2 Plus", "2", "1", "1"), KEYS, printers) is None
    assert slot_of(_extra("A", "1", "1", "1"), KEYS, printers) is None
    assert slot_of(_extra("K2 Plus", "1", "1", "1"), KEYS[:3], printers) is None


def test_place_of() -> None:
    u1 = Printer("p3", "U1", "U1", "1", "", "")
    printers = [K2, u1]
    # Slots written as a letter or a number are the same place, on any printer.
    assert place_of(_extra("K2 Plus", "1", "2", "B"), KEYS, printers) == place_of(
        _extra("K2 Plus", "1", "2", "2"), KEYS, printers
    )
    assert place_of(_extra("U1", "1", "1", "1"), KEYS, printers) == printers3d.Place("p3", "1", "1")
    assert place_of(_extra("U1", "1", "1", "1"), KEYS, printers) != place_of(
        _extra("U1", "1", "1", "2"), KEYS, printers
    )
    # The spool holder is one place; a printer without a slot, or another room, is none.
    assert place_of(_extra("K2 Plus", "1", "0"), KEYS, printers) == place_of(
        _extra("K2 Plus", "1", "0", "1"), KEYS, printers
    )
    assert place_of(_extra("K2 Plus", "1", "2"), KEYS, printers) is None
    assert place_of(_extra("A", "1", "1", "1"), KEYS, printers) is None


def _spool(**filament: Any) -> Any:  # noqa: ANN401
    base = {
        "id": 3,
        "name": "Hyper PLA Black",
        "material": "PLA",
        "vendor": SimpleNamespace(name="Creality"),
        "color_hex": "000000",
        "multi_color_hexes": None,
        "settings_extruder_temp": None,
    }
    base.update(filament)
    return SimpleNamespace(id=95, filament=SimpleNamespace(**base))


def test_material_payload() -> None:
    ref = SlotRef(K2, 2, 1)
    assert material_payload(_spool(), ref) == {
        "boxId": 2,
        "id": 1,
        "type": "PLA",
        "vendor": "Creality",
        "name": "Hyper PLA Black",
        "color": "#0000000",
        "minTemp": 190,
        "maxTemp": 240,
    }
    # Extruder temperature sets the range; first colour of a multi-colour filament; no vendor.
    p = material_payload(
        _spool(vendor=None, color_hex=None, multi_color_hexes="FF8800,00FF00", settings_extruder_temp=250),
        ref,
    )
    assert p is not None
    assert (p["color"], p["minTemp"], p["maxTemp"]) == ("#0ff8800", 220, 270)
    assert "vendor" not in p
    # PETG is not mistaken for PLA-free; unknown material gives no temperatures.
    p = material_payload(_spool(material="PETG"), ref)
    assert p is not None
    assert (p["minTemp"], p["maxTemp"]) == (220, 270)
    p = material_payload(_spool(material="Wood"), ref)
    assert p is not None
    assert "minTemp" not in p
    assert material_payload(_spool(material=None), ref) is None


def _entry(code: str, brand: str, name: str, kind: str, temps: tuple[int, int] = (190, 240)) -> dict[str, Any]:
    base = {"id": code, "brand": brand, "name": name, "meterialType": kind, "minTemp": temps[0], "maxTemp": temps[1]}
    return {"base": base, "kvParam": {"pressure_advance": "0.044"}}


MATERIALS = parse_materials(
    [
        _entry("01001", "Creality", "Hyper PLA", "PLA"),
        _entry("04001", "Creality", "CR-PLA", "PLA"),
        _entry("14001", "Creality", "CR-PLA Matte", "PLA"),
        _entry("00001", "Generic", "Generic PLA", "PLA"),
        _entry("00002", "Generic", "Generic PLA-Silk", "PLA"),
        _entry("02001", "Creality", "Hyper PLA-CF", "PLA-CF"),
        _entry("00003", "Generic", "Generic PETG", "PETG", (220, 270)),
        _entry("E2001", "eSUN", "eSUN PETG", "PETG", (230, 260)),
        {"base": {"id": "x"}},
        "junk",
    ],
)


def test_base_type() -> None:
    assert [base_type(x) for x in ("PLA+", "pla", "PLA Silk", "PETG", "PLA-CF", "PA6-CF")] == [
        *("PLA", "PLA", "PLA", "PETG", "PLA-CF", "PA6-CF"),
    ]
    # A reinforced or unknown material isn't passed off as another one.
    assert base_type("PETG-CF", ["PLA", "PETG"]) == "PETG-CF"
    assert base_type("Wood") == "Wood"


def test_match_material() -> None:
    def code(name: str, material: str, vendor: str | None = "Creality") -> str | None:
        spool = _spool(name=name, material=material, vendor=SimpleNamespace(name=vendor) if vendor else None)
        found = match_material(spool, MATERIALS)
        return found.code if found else None

    assert len(MATERIALS) == 8
    assert code("Hyper PLA Gray", "PLA+") == "01001"
    assert code("CR-PLA Matte White", "PLA") == "14001"  # the closest name wins
    assert code("CR PLA White", "PLA") == "04001"  # hyphens don't matter
    assert code("Hyper PLA-CF Black", "PLA-CF") == "02001"
    assert code("PETG Black", "PETG", "eSUN") == "E2001"
    # Another brand's product of the same name, or none given, is the generic material.
    assert code("Hyper PLA Gray", "PLA", "Overture") == "00001"
    assert code("Black", "PLA+", None) == "00001"
    assert code("Rapid PETG", "PETG", "Overture") == "00003"
    assert code("ASA Black", "ASA") is None


def test_material_payload_matched() -> None:
    ref = SlotRef(K2, 1, 3)
    assert material_payload(_spool(material="PLA+", color_hex="9EA2A2"), ref, MATERIALS) == {
        "boxId": 1,
        "id": 3,
        "rfid": "01001",
        "type": "PLA",
        "vendor": "Creality",
        "name": "Hyper PLA",
        "color": "#09ea2a2",
        "minTemp": 190,
        "maxTemp": 240,
        "pressure": 0.044,
    }
    p = material_payload(_spool(material="ASA", name="ASA Black"), ref, MATERIALS)
    assert p is not None
    assert "rfid" not in p
    assert (p["type"], p["name"], p["minTemp"]) == ("ASA", "ASA Black", 240)


def test_u1_places() -> None:
    printers = [K2, U1]
    # The toolhead is the container; whatever the shelf says, it is the same place.
    for shelf in ("1", "-", ""):
        ref = slot_of(_extra("U1", "1", shelf, "2"), KEYS, printers)
        assert ref == SlotRef(U1, 1, 1)
        assert place_of(_extra("U1", "1", shelf, "B"), KEYS, printers) == printers3d.Place("u1", "", "2")
    assert SlotRef(U1, 1, 1).label() == "toolhead 2"
    assert slot_of(_extra("U1", "1", "1", "5"), KEYS, printers) is None
    assert slot_of(_extra("U1", "1", "0"), KEYS, printers) is None
    assert active_tool({"extruder": "extruder"}) == (1, 0)
    assert active_tool({"extruder": "extruder3"}) == (1, 3)
    assert active_tool({"extruder": ""}) is None
    assert active_tool(None) is None


def test_u1_payload() -> None:
    ref = SlotRef(U1, 1, 2)
    assert u1_payload(_spool(name="SnapSpeed PLA Cool White", material="PLA+", color_hex="d9dfe5"), ref) == {
        "CONFIG_EXTRUDER": "2",
        "VENDOR": "Creality",
        "FILAMENT_TYPE": "PLA",
        "FILAMENT_SUBTYPE": "SnapSpeed",
        "FILAMENT_COLOR_RGBA": "D9DFE5FF",
    }
    p = u1_payload(_spool(name="TPU 95A HF", material="TPU", vendor=None, color_hex=None), ref)
    assert p is not None
    assert (p["VENDOR"], p["FILAMENT_SUBTYPE"]) == ("Generic", "95A HF")
    assert "FILAMENT_COLOR_RGBA" not in p
    # Nothing in a name can end the command or start another one.
    p = u1_payload(_spool(vendor=SimpleNamespace(name='A"; M112\nG28 #')), ref)
    assert p is not None
    assert p["VENDOR"] == "A M112 G28"
    assert u1_payload(_spool(material=None), ref) is None


@pytest.mark.asyncio
async def test_write_u1(monkeypatch: pytest.MonkeyPatch) -> None:
    config = {
        "filament_official": [False, True, False, False],
        "filament_type": ["NONE"] * 4,
        "filament_color_rgba": ["FFFFFFFF"] * 4,
    }
    scripts: list[str] = []
    obeys = True

    def answer(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            assert request.url.path == "/printer/gcode/script"
            scripts.append(json.loads(request.content)["script"])
            if obeys:
                config["filament_type"][0], config["filament_color_rgba"][0] = "PLA", "000000FF"
            return httpx.Response(200, json={"result": "ok"})
        return httpx.Response(200, json={"result": {"status": {"print_task_config": config}}})

    real = httpx.AsyncClient
    monkeypatch.setattr(
        printers3d.httpx,
        "AsyncClient",
        lambda **_kw: real(transport=httpx.MockTransport(answer)),
    )
    payload = u1_payload(_spool(), SlotRef(U1, 1, 0))
    assert payload is not None
    assert await printers3d.write_u1("u1", payload) == "written"
    assert scripts == [
        'SET_PRINT_FILAMENT_CONFIG CONFIG_EXTRUDER="0" VENDOR="Creality" FILAMENT_TYPE="PLA" '
        'FILAMENT_SUBTYPE="Basic" FILAMENT_COLOR_RGBA="000000FF"',
    ]
    assert await printers3d.write_u1("u1", {**payload, "CONFIG_EXTRUDER": "1"}) == "rfid"
    assert len(scripts) == 1
    obeys = False
    with pytest.raises(RuntimeError, match="still reads"):
        await printers3d.write_u1("u1", {**payload, "CONFIG_EXTRUDER": "2"})


def test_active_slot() -> None:
    box = {"T1": {"filament": "None"}, "T2": {"filament": "B"}, "T3": {"filament": "None"}}
    assert active_slot(box) == (2, 1)
    assert active_slot({"T1": {"filament": "None"}}) == (0, 0)
    assert active_slot(None) is None
    # A filament rack instead of a CFS: which spool feeds isn't known.
    assert active_slot({"state": "None", "T1": {"filament": "None"}}) is None


def test_usage_delta() -> None:
    prev = UsageState(filename="a.gcode", used=100.0, state="printing")
    assert usage_delta(None, "a.gcode", 150.0, "printing") == 0
    assert usage_delta(prev, "a.gcode", 150.0, "printing") == 50
    # The last stretch of a print that just ended counts; after that, nothing does.
    assert usage_delta(prev, "a.gcode", 150.0, "complete") == 50
    idle = UsageState(filename="a.gcode", used=150.0, state="complete")
    assert usage_delta(idle, "a.gcode", 150.0, "complete") == 0
    assert usage_delta(idle, "a.gcode", 180.0, "standby") == 0
    # A new print counts from 0.
    assert usage_delta(prev, "b.gcode", 30.0, "printing") == 30
    assert usage_delta(prev, "a.gcode", 30.0, "printing") == 30
    # Nothing new, or an implausible jump.
    assert usage_delta(prev, "a.gcode", 100.0, "printing") == 0
    assert usage_delta(prev, "b.gcode", 50000.0, "printing") == 0


def test_find_slot() -> None:
    info = {"materialBoxs": [{"id": 1, "materials": [{"id": 0, "type": "PLA"}, {"id": 1, "type": ""}]}]}
    assert find_slot(info, 1, 1) == {"id": 1, "type": ""}
    assert find_slot(info, 2, 0) is None
    assert find_slot(None, 1, 0) is None


class FakeK2:
    """A stand-in for the printer's port 9999 socket, holding one CFS unit."""

    def __init__(self, slots: list[dict[str, Any]]) -> None:  # noqa: D107
        self.slots = slots
        self.writes: list[dict[str, Any]] = []

    def info(self) -> dict[str, Any]:  # noqa: D102
        return {"boxsInfo": {"materialBoxs": [{"id": 1, "type": 0, "materials": self.slots}]}}

    async def handle(self, ws: Any) -> None:  # noqa: ANN401, D102
        await ws.send(json.dumps({"ModeCode": "heart_beat"}))
        async for msg in ws:
            if msg == "ok":
                continue
            data = json.loads(msg)
            params = data.get("params", {})
            if data.get("method") == "get" and "boxsInfo" in params:
                await ws.send(json.dumps(self.info()))
            elif data.get("method") == "get" and "reqMaterials" in params:
                # As big as the K2 Plus's, which is over the 1 MB a websocket takes by default.
                await ws.send(
                    json.dumps(
                        {"retMaterials": [_entry("01001", "Creality", "Hyper PLA", "PLA")], "x": "x" * 1_200_000}
                    )
                )
            elif data.get("method") == "set" and "modifyMaterial" in params:
                payload = params["modifyMaterial"]
                self.writes.append(payload)
                slot = next(s for s in self.slots if s["id"] == payload["id"])
                slot.update({k: v for k, v in payload.items() if k not in ("boxId", "id")})
                slot["state"] = 1


@pytest.fixture
def fast_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    real = asyncio.sleep
    monkeypatch.setattr(printers3d.asyncio, "sleep", lambda _s: real(0))


async def _serve(fake: FakeK2) -> Any:  # noqa: ANN401
    server = await websockets.serve(fake.handle, "127.0.0.1", 0)
    port = next(iter(server.sockets)).getsockname()[1]
    return server, port


@pytest.mark.asyncio
@pytest.mark.usefixtures("fast_sleep")
async def test_write_slot(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeK2(
        [
            {"id": 0, "type": "", "state": 0},
            {"id": 1, "type": "PLA", "state": 2, "rfid": "01001"},
        ],
    )
    server, port = await _serve(fake)
    monkeypatch.setattr(printers3d, "WS_PORT", port)
    try:
        payload = {"boxId": 1, "id": 0, "type": "PETG", "name": "Hyper PETG", "color": "#ffffff"}
        assert await printers3d.write_slot("127.0.0.1", payload) == "written"
        assert fake.writes == [payload]
        assert fake.slots[0]["type"] == "PETG"
        # An RFID slot is left alone; a missing slot is reported.
        assert await printers3d.write_slot("127.0.0.1", {**payload, "id": 1}) == "rfid"
        assert await printers3d.write_slot("127.0.0.1", {**payload, "id": 3}) == "missing"
        assert len(fake.writes) == 1
        # Emptying: a filled slot is blanked, a blank one left alone, an RFID one is the printer's.
        assert await printers3d.write_slot("127.0.0.1", printers3d.blank_payload(SlotRef(K2, 1, 0))) == "written"
        assert (fake.slots[0]["type"], fake.slots[0]["name"], fake.slots[0]["color"]) == ("", "", "")
        assert await printers3d.write_slot("127.0.0.1", printers3d.blank_payload(SlotRef(K2, 1, 0))) == "blank"
        assert await printers3d.write_slot("127.0.0.1", printers3d.blank_payload(SlotRef(K2, 1, 1))) == "rfid"
        assert await printers3d.write_slot("127.0.0.1", payload) == "written"
        boxes = await printers3d.read_boxes("127.0.0.1")
        assert find_slot(boxes, 1, 0)["type"] == "PETG"  # type: ignore[index]
        assert [m.code for m in await printers3d.printer_materials("127.0.0.1")] == ["01001"]
    finally:
        printers3d._materials.clear()  # noqa: SLF001
        server.close()
        await server.wait_closed()


@pytest.mark.asyncio
async def test_send_waits_while_printing(monkeypatch: pytest.MonkeyPatch) -> None:
    written: list[dict[str, Any]] = []

    async def fake_write(_address: str, payload: dict[str, Any]) -> str:
        written.append(payload)
        return "written"

    async def no_materials(_address: str) -> list[Any]:
        return []

    monkeypatch.setattr(printers3d, "write_slot", fake_write)
    monkeypatch.setattr(printers3d, "printer_materials", no_materials)
    ref = SlotRef(K2, 2, 1)
    st = printers3d.status(K2.id)
    st.state = "printing"
    try:
        await printers3d.send_spool(_spool(), ref)  # type: ignore[arg-type]
        assert not written
        assert st.pending == {(2, 1): 95}
        st.state = "standby"
        st.pending.clear()
        await printers3d.send_spool(_spool(), ref)  # type: ignore[arg-type]
        assert written[0]["boxId"] == 2
        assert printers3d.events()[0]["message"].startswith("Set the CFS 2 slot B to spool #95")
    finally:
        printers3d._status.clear()  # noqa: SLF001


@pytest.fixture
def slot_world(monkeypatch: pytest.MonkeyPatch) -> Iterator[SimpleNamespace]:
    """Spools at locations held in a dict, with the slot writes recorded."""
    world = SimpleNamespace(at={}, log=[])

    @contextlib.asynccontextmanager
    async def session() -> AsyncIterator[None]:
        yield None

    async def printers(_db: object) -> list[Printer]:
        return [K2]

    async def keys(_db: object) -> list[str]:
        return KEYS

    async def spools_at(_db: object, ref: SlotRef, _keys: list[str]) -> list[int]:
        return sorted(i for i, extra in world.at.items() if slot_of(extra, KEYS, [K2]) == ref)

    async def send(spool_id: int, ref: SlotRef) -> None:
        world.log.append((ref.box, ref.slot, spool_id))

    async def clear(ref: SlotRef) -> None:
        world.log.append((ref.box, ref.slot, None))

    for name, fn in {
        "_session": session,
        "load_printers": printers,
        "location_keys": keys,
        "spools_at": spools_at,
        "_send_by_id": send,
        "clear_slot": clear,
    }.items():
        monkeypatch.setattr(printers3d, name, fn)
    monkeypatch.setattr(printers3d, "SETTLE_SECONDS", 0.02)
    monkeypatch.setattr(printers3d, "_started", True)

    async def move(spool_id: int, extra: dict[str, str], *, archived: bool = False, deleted: bool = False) -> None:
        if archived or deleted:
            world.at.pop(spool_id, None)
        else:
            world.at[spool_id] = extra
        spool = SimpleNamespace(id=spool_id, extra=extra, archived=archived, filament=SimpleNamespace(id=1))
        await printers3d.on_spool_changed(spool, deleted=deleted)  # type: ignore[arg-type]

    world.move = move
    yield world
    printers3d._seen.clear()  # noqa: SLF001
    printers3d._dirty.clear()  # noqa: SLF001
    printers3d._status.clear()  # noqa: SLF001
    printers3d._printer_locks.clear()  # noqa: SLF001


@pytest.mark.asyncio
async def test_leaving_a_cfs_slot_sends_nothing(slot_world: SimpleNamespace) -> None:
    w = slot_world
    slot_a, slot_b = _extra("K2 Plus", "1", "2", "A"), _extra("K2 Plus", "1", "2", "B")
    shelf = _extra("A", "1", "1", "1")
    await w.move(1, slot_a)
    assert w.log == [(2, 0, 1)]
    w.log.clear()
    await w.move(1, slot_b)  # slot to slot: only the new one is written
    assert w.log == [(2, 1, 1)]
    w.log.clear()
    await w.move(1, shelf)  # the CFS senses the empty slot itself
    assert w.log == []
    for gone in ({"archived": True}, {"deleted": True}):
        await w.move(1, slot_a)
        w.log.clear()
        await w.move(1, slot_a, **gone)
        assert w.log == []


@pytest.mark.asyncio
async def test_leaving_the_spool_holder_empties_it(slot_world: SimpleNamespace) -> None:
    w = slot_world
    holder, shelf = _extra("K2 Plus", "1", "0"), _extra("A", "1", "1", "1")
    await w.move(1, holder)
    assert w.log == [(0, 0, 1)]
    w.log.clear()
    await w.move(1, shelf)
    assert w.log == [(0, 0, None)]
    w.log.clear()
    await w.move(1, shelf)  # nothing changed
    assert w.log == []
    for gone in ({"archived": True}, {"deleted": True}):
        await w.move(1, holder)
        w.log.clear()
        await w.move(1, holder, **gone)
        assert w.log == [(0, 0, None)]


@pytest.mark.asyncio
async def test_replacing_a_spool_writes_only_the_new_one(slot_world: SimpleNamespace) -> None:
    w = slot_world
    slot = _extra("K2 Plus", "1", "2", "B")
    await w.move(9, slot)
    w.log.clear()
    # The old spool leaves and the new one arrives together: the slot must not end up empty.
    await asyncio.gather(w.move(9, _extra("", "", "")), w.move(1, slot))
    assert w.log == [(2, 1, 1)]


@pytest.mark.asyncio
async def test_passing_through_an_occupied_slot_keeps_it(slot_world: SimpleNamespace) -> None:
    w = slot_world
    await w.move(5, _extra("K2 Plus", "1", "2", "A"))
    await w.move(1, _extra("K2 Plus", "1", "1", "A"))
    await w.move(1, _extra("K2 Plus", "1", "2", "A"))  # shelf edited first...
    w.log.clear()
    await w.move(1, _extra("K2 Plus", "1", "2", "B"))  # ...then the slot
    assert (2, 0, 5) in w.log
    assert (2, 1, 1) in w.log
    assert (2, 0, None) not in w.log


@pytest.mark.asyncio
async def test_emptying_waits_while_printing(slot_world: SimpleNamespace) -> None:
    w = slot_world
    await w.move(1, _extra("K2 Plus", "1", "0"))
    w.log.clear()
    st = printers3d.status(K2.id)
    st.state = "printing"
    await w.move(1, _extra("A", "1", "1", "1"))
    assert w.log == []
    assert st.pending == {(0, 0): None}
    # A spool that waits for a CFS slot and is moved away again leaves nothing waiting.
    await w.move(2, _extra("K2 Plus", "1", "2", "B"))
    assert st.pending == {(0, 0): None, (2, 1): 2}
    await w.move(2, _extra("A", "1", "1", "1"))
    assert st.pending == {(0, 0): None}
