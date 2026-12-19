"""Tests for sending filament details to 3D printers and counting their filament use."""

import asyncio
import json
from types import SimpleNamespace
from typing import Any

import pytest
import websockets

from spoolman import printers3d
from spoolman.printers3d import (
    Printer,
    SlotRef,
    UsageState,
    active_slot,
    find_slot,
    material_payload,
    parse_printers,
    slot_of,
    usage_delta,
)

KEYS = ["room", "rack", "shelf", "container"]
K2 = Printer(id="p1", name="K2 #1", room="K2 Plus", rack="1", address="127.0.0.1", connection="creality_k")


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
        "color": "#000000",
        "minTemp": 190,
        "maxTemp": 240,
    }
    # Extruder temperature sets the range; first colour of a multi-colour filament; no vendor.
    p = material_payload(
        _spool(vendor=None, color_hex=None, multi_color_hexes="FF8800,00FF00", settings_extruder_temp=250),
        ref,
    )
    assert p is not None
    assert (p["color"], p["minTemp"], p["maxTemp"]) == ("#ff8800", 220, 270)
    assert "vendor" not in p
    # PETG is not mistaken for PLA-free; unknown material gives no temperatures.
    p = material_payload(_spool(material="PETG"), ref)
    assert p is not None
    assert (p["minTemp"], p["maxTemp"]) == (220, 270)
    p = material_payload(_spool(material="Wood"), ref)
    assert p is not None
    assert "minTemp" not in p
    assert material_payload(_spool(material=None), ref) is None


def test_active_slot() -> None:
    box = {"T1": {"filament": "None"}, "T2": {"filament": "B"}, "T3": {"filament": "None"}}
    assert active_slot(box) == (2, 1)
    assert active_slot({"T1": {"filament": "None"}}) == (0, 0)
    assert active_slot(None) is None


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
        boxes = await printers3d.read_boxes("127.0.0.1")
        assert find_slot(boxes, 1, 0)["type"] == "PETG"  # type: ignore[index]
    finally:
        server.close()
        await server.wait_closed()


@pytest.mark.asyncio
async def test_send_waits_while_printing(monkeypatch: pytest.MonkeyPatch) -> None:
    written: list[dict[str, Any]] = []

    async def fake_write(_address: str, payload: dict[str, Any]) -> str:
        written.append(payload)
        return "written"

    monkeypatch.setattr(printers3d, "write_slot", fake_write)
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
