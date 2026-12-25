"""Brother P-touch raster jobs."""

from pathlib import Path

import pytest

from spoolman import ptouch
from spoolman.ptouch import HEADER_SIZE, Bitmap, Options, build_job, nearest_tape, raster_lines

# What Brother's Windows driver sent for a one-label job on 24 mm tape (standard quality, auto
# cut, no chain printing), captured with "print to file": a black box and the word TEST.
DRIVER_LABEL = Path(__file__).parent / "fixtures" / "ptouch_d610bt_driver_label.prn"


def _solid(width: int, height: int) -> Bitmap:
    row = bytes([0xFF] * ((width + 7) // 8))
    return Bitmap(width, height, row * height)


def _driver_lines(job: bytes) -> list[bytes]:
    start = job.index(b"M\x00", HEADER_SIZE) + 2
    lines, i = [], start
    while job[i] == ord("G"):
        n = job[i + 1] + job[i + 2] * 256
        lines.append(job[i + 3 : i + 3 + n])
        i += 3 + n
    return lines


def _bitmap_from_lines(lines: list[bytes]) -> Bitmap:
    """Rebuild the 128-row label that prints as these raster lines (pin 127 = top row)."""
    width = len(lines)
    row_bytes = (width + 7) // 8
    data = bytearray(row_bytes * 128)
    for x, line in enumerate(lines):
        for pin in range(128):
            if line[15 - pin // 8] & (1 << (pin % 8)):
                y = 127 - pin
                data[y * row_bytes + x // 8] |= 0x80 >> (x % 8)
    return Bitmap(width, 128, bytes(data))


def test_matches_the_windows_driver() -> None:
    driver = DRIVER_LABEL.read_bytes()
    label = _bitmap_from_lines(_driver_lines(driver))
    ours = build_job([label], 24, Options(auto_cut=True))
    assert len(ours) == len(driver)
    # Two bytes differ between the driver's own jobs: a header flag and a job counter.
    differ = [i for i in range(len(ours)) if ours[i] != driver[i]]
    assert set(differ) <= {40, HEADER_SIZE + 4 + 4 + 14}


@pytest.mark.parametrize("high_res", [False, True])
def test_matches_the_windows_driver_on_12mm(high_res: bool) -> None:  # noqa: FBT001
    # A black box on 12 mm tape, from the same driver.
    name = "ptouch_d610bt_driver_12mm_high.prn" if high_res else "ptouch_d610bt_driver_12mm.prn"
    driver = DRIVER_LABEL.with_name(name).read_bytes()
    ours = build_job([_bitmap_from_lines(_driver_lines(driver))], 12, Options(high_res=high_res))
    assert len(ours) == len(driver)
    differ = [i for i in range(len(ours)) if ours[i] != driver[i]]
    assert set(differ) <= {40, HEADER_SIZE + 4 + 4 + 14}


# The code and width the driver puts in the header for each of its tapes.
@pytest.mark.parametrize(
    ("tape", "code", "width"),
    [(3.5, 7, 4), (6, 1, 6), (9, 2, 9), (12, 3, 12), (18, 4, 18), (24, 5, 24)],
)
def test_header_names_the_tape(tape: float, code: int, width: int) -> None:
    job = build_job([_solid(4, 20)], tape, Options())
    assert (job[8], job[55]) == (code, width)
    assert job[job.index(b"\x1biz") + 5] == width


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


def test_top_row_is_the_highest_pin() -> None:
    # Only the top row black, on 24 mm tape (all 128 pins printable): the driver puts the top
    # of the label on pin 127, the first bit sent.
    label = Bitmap(1, 128, b"\x80" + bytes(127))
    (line,) = raster_lines(label, 24)
    assert line == b"\x80" + bytes(15)


def test_each_copy_is_a_block_of_its_own() -> None:
    job = build_job([_solid(10, 128)], 24, Options(copies=2))
    block = len(job) // 2
    assert job[:block] == job[block:]
    assert int.from_bytes(job[4:8], "little") == block
    assert job[:4] == HEADER_SIZE.to_bytes(4, "little")
    assert job.count(b"\x0c") >= 2


def test_options() -> None:
    job = build_job([_solid(10, 128)], 24, Options(high_res=True, auto_cut=True, mirror=True))
    info = job.index(b"\x1biz")
    assert job[info + 3 : info + 13] == bytes([0x86, 0x09, 24, 0, 10, 0, 0, 0, 0, 0])
    assert b"\x1biM\xc0" in job  # auto cut + mirror
    assert b"\x1biK\x48" in job  # no chain printing + high resolution
    assert b"\x1bid\x1c\x00" in job  # 28 dots margin in high resolution
    assert job[56] == 0x09

    job = build_job([_solid(4, 32)], 6, Options(auto_cut=False, chain_print=True, special_tape=True))
    assert b"\x1biM\x00" in job
    assert b"\x1biK\x10" in job
    assert job[55] == 6


def _lines_in(job: bytes) -> int:
    info = job.index(b"\x1biz")
    return int.from_bytes(job[info + 7 : info + 11], "little")


def test_feed_margin_is_part_of_the_label() -> None:
    # A 1" label (180 columns) with blank edges prints as 1" of tape: the 14-line feed before and
    # after comes out of its blank ends, as Brother's driver does.
    w = 180
    rb = (w + 7) // 8
    data = bytearray(rb * 128)
    for y in range(128):
        for x in range(30, 150):
            data[y * rb + x // 8] |= 0x80 >> (x % 8)
    job = build_job([Bitmap(w, 128, bytes(data))], 24, Options())
    assert _lines_in(job) == 180 - 2 * 14
    # In high resolution the feed is 28 lines of the 360 a 1" label has.
    job = build_job([_solid(2 * w, 128)], 24, Options(high_res=True))
    assert _lines_in(job) == 360  # printing right to the edges: nothing is trimmed
    blank_ends = Bitmap(2 * w, 128, bytes(len(_solid(2 * w, 128).data)))
    assert _lines_in(build_job([blank_ends], 24, Options(high_res=True))) == 360 - 2 * 28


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
