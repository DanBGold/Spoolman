"""Brother P-touch raster jobs."""

import pytest

from spoolman import ptouch
from spoolman.ptouch import Bitmap, Options, build_job, nearest_tape, packbits, raster_lines


def _unpackbits(data: bytes) -> bytes:
    out = bytearray()
    i = 0
    while i < len(data):
        n = data[i]
        i += 1
        if n < 128:
            out += data[i : i + n + 1]
            i += n + 1
        else:
            out += bytes([data[i]]) * (257 - n)
            i += 1
    return bytes(out)


def _solid(width: int, height: int) -> Bitmap:
    row = bytes([0xFF] * ((width + 7) // 8))
    return Bitmap(width, height, row * height)


@pytest.mark.parametrize(
    "data",
    [b"", b"\x00" * 16, b"\x01\x02\x03", b"\x00\x00\x05\x06\x06\x06\x07", bytes(range(200)), b"\xaa" * 300],
)
def test_packbits_round_trip(data: bytes) -> None:
    assert _unpackbits(packbits(data)) == data


def test_nearest_tape() -> None:
    assert nearest_tape(24) == 24
    assert nearest_tape(12.7) == 12
    assert nearest_tape(25.4) == 24
    assert nearest_tape(4) == 3.5


def test_lines_stay_inside_the_tape() -> None:
    # A solid label as tall as the tape: only the tape's printable pins print.
    first, count = ptouch.TAPES[12]
    lines = raster_lines(_solid(3, 85), 12)
    assert len(lines) == 3
    pins = [p for p in range(128) if lines[0][15 - p // 8] & (1 << (p % 8))]
    assert pins == list(range(first, first + count))


def test_bottom_row_is_the_lowest_pin() -> None:
    # Only the bottom row black, on 24 mm tape (all 128 pins printable).
    label = Bitmap(1, 128, bytes(127) + b"\x80")
    (line,) = raster_lines(label, 24)
    assert line == bytes(15) + b"\x01"


def test_job_commands() -> None:
    label = _solid(10, 128)
    job = build_job([label], 24, Options(copies=2, high_res=True, auto_cut=True, mirror=True))
    assert job.startswith(b"\x00" * 100 + b"\x1b@\x1bia\x01")
    # Two pages (copies): the first ends with a form feed, the last with print-and-feed.
    assert job.count(b"\x1biz") == 2
    assert job.endswith(b"\x1a")
    assert job.count(b"\x0c") >= 1
    info = job.index(b"\x1biz")
    assert job[info + 3 : info + 13] == bytes([0x84, 0, 24, 0, 10, 0, 0, 0, 0, 0])
    assert b"\x1biM\xc0" in job  # auto cut + mirror
    assert b"\x1biA\x01" in job
    assert b"\x1biK\x48" in job  # no chain printing + high resolution
    assert b"\x1bid\x1c\x00" in job  # 28 dots margin in high resolution
    assert b"M\x02" in job


def test_chain_and_special_tape() -> None:
    job = build_job([_solid(4, 32)], 6, Options(auto_cut=False, chain_print=True, special_tape=True))
    assert b"\x1biM\x00" in job
    assert b"\x1biA" not in job
    assert b"\x1biK\x10" in job


def test_blank_lines_are_zero_commands() -> None:
    job = build_job([Bitmap(5, 8, bytes(8))], 24, Options())
    assert job.count(b"Z") >= 5


def test_rejects_unknown_tape() -> None:
    with pytest.raises(ptouch.PtouchError):
        build_job([_solid(1, 1)], 36, Options())


@pytest.mark.parametrize(
    ("names", "expected"),
    [
        (("Brother_PT-D610BT", "", "Local Raw Printer"), True),
        (("label", "Brother P-touch", ""), True),
        (("HP_Color_LaserJet_M479", "HP Color LaserJet", "HP"), False),
        (("Zebra_GK420d", "", "Zebra ZPL"), False),
    ],
)
def test_looks_like_ptouch(names: tuple[str, str, str], expected: bool) -> None:  # noqa: FBT001
    assert ptouch.looks_like_ptouch(*names) is expected
