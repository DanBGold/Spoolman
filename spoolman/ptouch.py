"""Print labels on a Brother P-touch tape printer (e.g. PT-D610BT) in its own raster language.

Brother publishes no Linux driver for these printers on ARM, and a Windows-shared P-touch only
passes data straight through to the printer (a "raw" queue). So Spoolman builds the printer's
raster commands itself. They copy what Brother's own Windows driver for the PT-D610BT sends
(captured with "print to file"): each label is a block of its own, with the driver's header and
setup commands, uncompressed raster lines, and a form feed. The option bits (auto cut, mirror,
chain printing, special tape, high resolution) are the ones in Brother's raster command reference
for the 128-pin, 180 dpi PT models.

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

# Tape width (mm) -> the driver's own code for it in the block header. It has to agree with the
# width byte: with another tape's code there, the job errors in the queue and nothing prints.
TAPE_CODES: dict[float, int] = {3.5: 7, 6: 1, 9: 2, 12: 3, 18: 4, 24: 5}

# Feed margin before/after each label: 14 dots = 2 mm at 180 dpi (the printer's minimum).
MARGIN_DOTS = 14

# The block header the Windows driver puts before each label (74 bytes, naming its port
# component), and its setup commands whose meaning Brother doesn't document.
HEADER_SIZE = 74
HEADER_NAME = "BSP21Ar.dll".encode("utf-16-le") + b"\x00\x00"
DRIVER_MAGIC = bytes.fromhex("1b69554a000c208810e73fe600005d000000")  # ESC i U J ...
DRIVER_SETUP = b"\x1bip\x00" + b"\x1biL\x00\x01\x01" + b"\x1biC\x01\xff\xff\xff"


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


def _width_byte(tape_mm: float) -> int:
    return 4 if tape_mm == 3.5 else int(tape_mm)  # noqa: PLR2004 - 3.5 mm is reported as 4


def _block_header(length: int, tape_mm: float, *, high_res: bool) -> bytes:
    header = bytearray(HEADER_SIZE)
    header[0:4] = HEADER_SIZE.to_bytes(4, "little")
    header[4:8] = length.to_bytes(4, "little")  # the whole block, header included
    header[8:16] = bytes([TAPE_CODES[tape_mm], 1, 1, 1, 1, 0, 0, 0])
    header[16 : 16 + len(HEADER_NAME)] = HEADER_NAME
    header[55] = _width_byte(tape_mm)
    header[56] = 0x09 if high_res else 0x01
    header[70] = 0x01 if high_res else 0x00
    return bytes(header)


def _trim_feed(lines: list[bytes], margin: int) -> list[bytes]:
    """Drop up to `margin` blank raster lines from each end of a label.

    The printer feeds `margin` lines of blank tape before and after every label, and Brother's
    driver counts that feed as part of the label's length, so a 1" label is 1" of tape. Doing the
    same keeps labels at their designed length; printing within the margin only makes it longer.
    """
    blank = bytes(LINE_BYTES)
    start = 0
    while start < min(margin, len(lines)) and lines[start] == blank:
        start += 1
    end = len(lines)
    while end > start and len(lines) - end < margin and lines[end - 1] == blank:
        end -= 1
    return lines[start:end] or lines[:1]


def _label_block(lines: list[bytes], tape_mm: float, options: Options) -> bytes:
    various = (0x40 if options.auto_cut else 0) | (0x80 if options.mirror else 0)
    advanced = (
        (0 if options.chain_print else 0x08)  # 0x08: no chain printing (feed and cut the last label)
        | (0x10 if options.special_tape else 0)  # special tape: never cut
        | (0x40 if options.high_res else 0)
    )
    margin = MARGIN_DOTS * (2 if options.high_res else 1)
    lines = _trim_feed(lines, margin)
    # Print information: valid flags (0x04 width, 0x80 recover; + 0x02 media in high
    # resolution, media 0x09), width, length (0 = continuous), raster line count, first page.
    info = bytes([0x86, 0x09] if options.high_res else [0x84, 0x00]) + bytes([_width_byte(tape_mm), 0x00])
    body = bytearray(b"\x1bia\x01" + b"\x1bi!\x01" + DRIVER_MAGIC)
    body += b"\x1biz" + info + len(lines).to_bytes(4, "little") + b"\x00\x00"
    body += b"\x1biM" + bytes([various]) + b"\x1biK" + bytes([advanced]) + DRIVER_SETUP
    body += b"\x1bid" + margin.to_bytes(2, "little")
    body += b"M\x00"  # no compression
    for line in lines:
        body += b"G" + len(line).to_bytes(2, "little") + line
    body += b"\x0c"
    return _block_header(HEADER_SIZE + len(body), tape_mm, high_res=options.high_res) + bytes(body)


def build_job(labels: list[Bitmap], tape_mm: float, options: Options) -> bytes:
    """Build the complete print job: every label, repeated `options.copies` times."""
    if tape_mm not in TAPES:
        raise PtouchError(f"Unsupported tape width: {tape_mm} mm.")
    if not labels:
        raise PtouchError("Nothing to print.")
    blocks = []
    for label in labels:
        block = _label_block(raster_lines(label, tape_mm), tape_mm, options)
        blocks += [block] * max(1, options.copies)
    return b"".join(blocks)


def looks_like_ptouch(*names: str) -> bool:
    """Whether a print queue (by name, description or model) is a Brother P-touch."""
    text = " ".join(names).lower().replace("_", " ")
    return (
        "p-touch" in text
        or "ptouch" in text
        or any(word.startswith("pt-") and any(c.isdigit() for c in word) for word in text.split())
    )
