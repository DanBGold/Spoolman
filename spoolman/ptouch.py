"""Print labels on a Brother P-touch tape printer (e.g. PT-D610BT) in its own raster language.

Brother publishes no Linux driver for these printers on ARM, and a Windows-shared P-touch only
passes data straight through to the printer (a "raw" queue). So Spoolman builds the printer's
raster commands itself, following Brother's raster command reference for the 128-pin, 180 dpi
PT models (PT-E550W/P750W/P710BT, which the PT-D610BT shares its print head with).

The browser sends each label as a 1-bit bitmap: rows top to bottom, each row packed 8 pixels
per byte, most significant bit first, 1 = black. Its height is the label's height at 180 dpi;
its width is the label's length at 180 dpi (360 dpi in high-resolution mode, which doubles the
resolution along the tape). Each column of the bitmap becomes one raster line across the tape.
"""

from __future__ import annotations

from dataclasses import dataclass

DPI = 180
HEAD_PINS = 128
LINE_BYTES = HEAD_PINS // 8

# Tape width (mm) -> (first printable pin, printable pins). The printable area is centred on
# the 128-pin head; pins outside it would print off the tape.
TAPES: dict[float, tuple[int, int]] = {
    3.5: (52, 24),
    6: (48, 32),
    9: (39, 50),
    12: (29, 70),
    18: (8, 112),
    24: (0, 128),
}

# Feed margin before/after each label: 14 dots = 2 mm at 180 dpi (the printer's minimum).
MARGIN_DOTS = 14


class PtouchError(ValueError):
    """The labels or options can't be printed; the message is shown to the user."""


@dataclass
class Bitmap:
    """A label as a 1-bit image (see the module docstring for the layout)."""

    width: int
    height: int
    data: bytes

    @property
    def row_bytes(self) -> int:
        """Bytes per packed row."""
        return (self.width + 7) // 8

    def black(self, x: int, y: int) -> bool:
        """Whether the pixel at column x, row y is black."""
        byte = self.data[y * self.row_bytes + x // 8]
        return bool(byte & (0x80 >> (x % 8)))


@dataclass
class Options:
    """The print options offered when printing to a P-touch."""

    copies: int = 1
    high_res: bool = False
    auto_cut: bool = True
    chain_print: bool = False
    special_tape: bool = False
    mirror: bool = False


def nearest_tape(height_mm: float) -> float:
    """Pick the tape width that a label `height_mm` tall is made for (the closest one)."""
    return min(TAPES, key=lambda w: (abs(w - height_mm), w))


def raster_lines(label: Bitmap, tape_mm: float) -> list[bytes]:
    """One 16-byte raster line per bitmap column, the label centred across the tape.

    Pin p is bit p % 8 of byte 15 - p // 8; the bitmap's bottom row lands on the lowest pin
    (the mapping used by ptouch-print). Pixels outside the tape's printable pins are dropped.
    """
    first, count = TAPES[tape_mm]
    offset = HEAD_PINS // 2 - label.height // 2
    lines = []
    for x in range(label.width):
        line = bytearray(LINE_BYTES)
        for i in range(label.height):
            pin = offset + i
            if first <= pin < first + count and label.black(x, label.height - 1 - i):
                line[LINE_BYTES - 1 - pin // 8] |= 1 << (pin % 8)
        lines.append(bytes(line))
    return lines


def packbits(data: bytes) -> bytes:
    """TIFF PackBits compression (the printer's `M 02` mode)."""
    out = bytearray()
    i = 0
    n = len(data)
    while i < n:
        # A run of 2+ equal bytes (up to 128).
        run = 1
        while i + run < n and run < 128 and data[i + run] == data[i]:  # noqa: PLR2004
            run += 1
        if run > 1:
            out += bytes([257 - run, data[i]])
            i += run
            continue
        # Literal bytes until the next run of 2 equal bytes (up to 128).
        start = i
        while i < n and i - start < 128 and not (i + 1 < n and data[i] == data[i + 1]):  # noqa: PLR2004
            i += 1
        out += bytes([i - start - 1]) + data[start:i]
    return bytes(out)


def build_job(labels: list[Bitmap], tape_mm: float, options: Options) -> bytes:
    """Build the complete print job: every label, repeated `options.copies` times."""
    if tape_mm not in TAPES:
        raise PtouchError(f"Unsupported tape width: {tape_mm} mm.")
    if not labels:
        raise PtouchError("Nothing to print.")
    pages = [raster_lines(label, tape_mm) for label in labels for _ in range(max(1, options.copies))]

    # Invalidate (clears a half-received job), initialize, switch to raster mode.
    out = bytearray(b"\x00" * 100 + b"\x1b@" + b"\x1bia\x01")
    various = (0x40 if options.auto_cut else 0) | (0x80 if options.mirror else 0)
    advanced = (
        (0 if options.chain_print else 0x08)  # 0x08: no chain printing (feed and cut the last label)
        | (0x10 if options.special_tape else 0)  # special tape: never cut
        | (0x40 if options.high_res else 0)
    )
    margin = MARGIN_DOTS * (2 if options.high_res else 1)
    width_byte = 4 if tape_mm == 3.5 else int(tape_mm)  # noqa: PLR2004 - 3.5 mm is reported as 4
    for index, lines in enumerate(pages):
        count = len(lines)
        # Print information: valid flags (0x04 width, 0x80 recover), media type left to the
        # printer, width, length (0 = continuous), raster line count, page (0 first, 1 other).
        out += b"\x1biz" + bytes([0x84, 0x00, width_byte, 0x00]) + count.to_bytes(4, "little")
        out += bytes([0 if index == 0 else 1, 0x00])
        out += b"\x1biM" + bytes([various])
        if options.auto_cut:
            out += b"\x1biA\x01"  # cut after every label
        out += b"\x1biK" + bytes([advanced])
        out += b"\x1bid" + margin.to_bytes(2, "little")
        out += b"M\x02"  # TIFF (PackBits) compression
        for line in lines:
            if not any(line):
                out += b"Z"
            else:
                packed = packbits(line)
                out += b"G" + len(packed).to_bytes(2, "little") + packed
        out += b"\x1a" if index == len(pages) - 1 else b"\x0c"
    return bytes(out)


def looks_like_ptouch(*names: str) -> bool:
    """Whether a print queue (by name, description or model) is a Brother P-touch."""
    text = " ".join(names).lower().replace("_", " ")
    return (
        "p-touch" in text
        or "ptouch" in text
        or any(word.startswith("pt-") and any(c.isdigit() for c in word) for word in text.split())
    )
