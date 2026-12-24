"""Print from the Spoolman server to a printer attached to its host.

The browser sends the same self-contained HTML it would print itself (labels, reports);
the server turns it into a PDF with a Gotenberg (headless Chromium) service and submits
it to the host's CUPS scheduler over its local socket. Printing then works the same from
any device, including phones that have no way to reach the printer.

Configuration (environment):
- ``SPOOLMAN_PDF_RENDERER_URL``: Gotenberg base URL, e.g. ``http://gotenberg:3000``.
  Printing is unavailable while unset.
- ``SPOOLMAN_CUPS_SOCKET``: path of the CUPS socket inside the container
  (default ``/run/cups/cups.sock``; mount the host's socket there).
"""

from __future__ import annotations

import logging
import os
import re
import struct
from dataclasses import dataclass, field
from pathlib import Path

import httpx

logger = logging.getLogger(__name__)

DEFAULT_CUPS_SOCKET = "/run/cups/cups.sock"

# IPP operation ids and value tags (RFC 8010 / CUPS).
OP_PRINT_JOB = 0x0002
OP_CUPS_GET_PRINTERS = 0x4002

TAG_OPERATION = 0x01
TAG_JOB = 0x02
TAG_END = 0x03
TAG_PRINTER = 0x04

TAG_INTEGER = 0x21
TAG_BOOLEAN = 0x22
TAG_ENUM = 0x23
TAG_TEXT = 0x41
TAG_NAME = 0x42
TAG_KEYWORD = 0x44
TAG_URI = 0x45
TAG_CHARSET = 0x47
TAG_LANGUAGE = 0x48
TAG_MIME = 0x49

PRINTER_STATES = {3: "idle", 4: "printing", 5: "stopped"}


class PrintingError(Exception):
    """Printing is unavailable or a step failed; the message is shown to the user."""


def renderer_url() -> str | None:
    """Gotenberg base URL, or None when printing is not set up."""
    url = os.getenv("SPOOLMAN_PDF_RENDERER_URL", "").strip()
    return url.rstrip("/") or None


def cups_socket() -> str:
    """Path of the CUPS socket."""
    return os.getenv("SPOOLMAN_CUPS_SOCKET", "").strip() or DEFAULT_CUPS_SOCKET


def unavailable_reason() -> str | None:
    """Why printing can't work right now, or None when it is set up."""
    if renderer_url() is None:
        return "Printing is not set up on the server (SPOOLMAN_PDF_RENDERER_URL is not set)."
    if not Path(cups_socket()).exists():
        return f"The print system (CUPS) is not reachable: {cups_socket()} not found in the container."
    return None


# --- IPP encoding -------------------------------------------------------------------------


def _attr(tag: int, name: str, value: bytes) -> bytes:
    n = name.encode()
    return struct.pack(">BH", tag, len(n)) + n + struct.pack(">H", len(value)) + value


def _attrs(tag: int, name: str, values: list[bytes]) -> bytes:
    """One attribute with one or more values (extra values have an empty name)."""
    out = _attr(tag, name, values[0])
    for v in values[1:]:
        out += struct.pack(">BHH", tag, 0, len(v)) + v
    return out


def _int(v: int) -> bytes:
    return struct.pack(">i", v)


def encode_request(
    operation: int,
    request_id: int,
    operation_attrs: list[tuple[int, str, list[bytes]]],
    job_attrs: list[tuple[int, str, list[bytes]]] | None = None,
) -> bytes:
    """Encode an IPP 2.0 request (header and attribute groups, no document data)."""
    out = struct.pack(">BBHI", 2, 0, operation, request_id)
    out += bytes([TAG_OPERATION])
    out += _attr(TAG_CHARSET, "attributes-charset", b"utf-8")
    out += _attr(TAG_LANGUAGE, "attributes-natural-language", b"en")
    for tag, name, values in operation_attrs:
        out += _attrs(tag, name, values)
    if job_attrs:
        out += bytes([TAG_JOB])
        for tag, name, values in job_attrs:
            out += _attrs(tag, name, values)
    out += bytes([TAG_END])
    return out


@dataclass
class IppResponse:
    """A decoded IPP response: status and attribute groups in order."""

    status: int
    groups: list[tuple[int, dict[str, list[object]]]] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        """Successful (0x0000-0x00ff) status."""
        return self.status < 0x0100  # noqa: PLR2004

    def first(self, group_tag: int) -> dict[str, list[object]]:
        """Attributes of the first group with this tag (empty when missing)."""
        return next((attrs for tag, attrs in self.groups if tag == group_tag), {})


def _decode_value(tag: int, raw: bytes) -> object:
    if tag in (TAG_INTEGER, TAG_ENUM) and len(raw) == 4:  # noqa: PLR2004
        return struct.unpack(">i", raw)[0]
    if tag == TAG_BOOLEAN and len(raw) == 1:
        return raw != b"\x00"
    if 0x40 <= tag <= 0x5F:  # noqa: PLR2004 - character-string value tags
        return raw.decode("utf-8", errors="replace")
    return raw


def decode_response(data: bytes) -> IppResponse:
    """Decode an IPP response body."""
    if len(data) < 8:  # noqa: PLR2004
        raise PrintingError("The print system sent an invalid reply.")
    _, _, status, _ = struct.unpack(">BBHI", data[:8])
    resp = IppResponse(status=status)
    pos = 8
    current: dict[str, list[object]] | None = None
    last_name = ""
    while pos < len(data):
        tag = data[pos]
        pos += 1
        if tag == TAG_END:
            break
        if tag < 0x10:  # noqa: PLR2004 - a new attribute group
            current = {}
            resp.groups.append((tag, current))
            continue
        name_len = struct.unpack(">H", data[pos : pos + 2])[0]
        pos += 2
        name = data[pos : pos + name_len].decode("utf-8", errors="replace")
        pos += name_len
        value_len = struct.unpack(">H", data[pos : pos + 2])[0]
        pos += 2
        value = _decode_value(tag, data[pos : pos + value_len])
        pos += value_len
        if current is None:
            continue
        if name:
            last_name = name
            current.setdefault(name, []).append(value)
        elif last_name:
            current[last_name].append(value)
    return resp


# --- CUPS -----------------------------------------------------------------------------------


@dataclass
class Printer:
    """A print queue on the host."""

    name: str
    description: str
    location: str
    model: str
    state: str
    accepting: bool
    is_default: bool = False


def _cups_client() -> httpx.AsyncClient:
    transport = httpx.AsyncHTTPTransport(uds=cups_socket())
    return httpx.AsyncClient(transport=transport, base_url="http://localhost", timeout=60)


async def _ipp(path: str, body: bytes) -> IppResponse:
    try:
        async with _cups_client() as client:
            r = await client.post(path, content=body, headers={"Content-Type": "application/ipp"})
    except httpx.HTTPError as e:
        raise PrintingError(f"Could not reach the print system (CUPS): {e}") from e
    if r.status_code != 200:  # noqa: PLR2004
        raise PrintingError(f"The print system (CUPS) answered HTTP {r.status_code}.")
    return decode_response(r.content)


def _text(attrs: dict[str, list[object]], name: str) -> str:
    values = attrs.get(name) or [""]
    return str(values[0])


async def list_printers() -> list[Printer]:
    """List the host's print queues (CUPS-Get-Printers)."""
    wanted = [
        b"printer-name",
        b"printer-info",
        b"printer-location",
        b"printer-make-and-model",
        b"printer-state",
        b"printer-is-accepting-jobs",
        b"printer-type",
    ]
    body = encode_request(
        OP_CUPS_GET_PRINTERS,
        1,
        [(TAG_KEYWORD, "requested-attributes", wanted)],
    )
    resp = await _ipp("/", body)
    # 0x0406 (client-error-not-found): no printers at all.
    if resp.status == 0x0406:  # noqa: PLR2004
        return []
    if not resp.ok:
        raise PrintingError(f"The print system could not list printers (IPP status 0x{resp.status:04x}).")
    printers = []
    for tag, attrs in resp.groups:
        if tag != TAG_PRINTER or "printer-name" not in attrs:
            continue
        state = attrs.get("printer-state", [3])[0]
        ptype = attrs.get("printer-type", [0])[0]
        printers.append(
            Printer(
                name=_text(attrs, "printer-name"),
                description=_text(attrs, "printer-info") or _text(attrs, "printer-name"),
                location=_text(attrs, "printer-location"),
                model=_text(attrs, "printer-make-and-model"),
                state=PRINTER_STATES.get(state if isinstance(state, int) else 3, "unknown"),
                accepting=bool(attrs.get("printer-is-accepting-jobs", [True])[0]),
                # CUPS_PRINTER_DEFAULT
                is_default=bool(isinstance(ptype, int) and ptype & 0x20000),
            ),
        )
    return printers


_ROLL_LABEL_PRINTER = re.compile(r"\b(?:zebra|zpl|epl2?|cpcl)\b", re.IGNORECASE)
_PAGE_SIZE = re.compile(r"@page\s*\{[^}]*?\bsize:\s*([\d.]+)mm\s+([\d.]+)mm", re.IGNORECASE)
# What the CUPS label driver accepts (36-576 pt wide, 36-3600 pt long), in mm.
_MIN_LABEL_MM = 12.7
_MAX_LABEL_WIDTH_MM = 203.2
_MAX_LABEL_LENGTH_MM = 1270.0


def is_roll_label_printer(printer: Printer) -> bool:
    """Whether the queue is a roll label printer that must be told the label size (Zebra and alike)."""
    text = f"{printer.name} {printer.description} {printer.model}".replace("_", " ")
    return _ROLL_LABEL_PRINTER.search(text) is not None


def label_media(html: str) -> str | None:
    """CUPS media name for the document's own @page size, or None to use the queue's default.

    A label driver sets the printer up for the job's media, not for the PDF's page size, so
    without this every label prints at whatever size the queue was created with.
    """
    match = _PAGE_SIZE.search(html)
    if match is None:
        return None
    try:
        width, length = float(match[1]), float(match[2])
    except ValueError:
        return None
    if not (_MIN_LABEL_MM <= width <= _MAX_LABEL_WIDTH_MM and _MIN_LABEL_MM <= length <= _MAX_LABEL_LENGTH_MM):
        return None
    size = f"{round(width, 3):g}x{round(length, 3):g}mm"
    return f"custom_{size}_{size}"


async def print_pdf(
    printer: str,
    pdf: bytes,
    *,
    title: str,
    copies: int = 1,
    first_page_first: bool = False,
    media: str | None = None,
) -> int:
    """Submit a PDF to a print queue; returns the CUPS job id.

    CUPS prints face-up printers (e.g. the Epson ET-1910) last page first so the output
    stacks in order. `first_page_first` overrides that (CUPS' outputorder=normal) for jobs
    where the first sheet matters more than the stack, such as label sheets whose first
    page skips positions already used on a part-used sheet loaded on top of the tray.
    `media` overrides the queue's default paper size (see `label_media`).
    """
    job_attrs = [(TAG_INTEGER, "copies", [_int(max(1, copies))])]
    if media:
        job_attrs.append((TAG_KEYWORD, "media", [media.encode()]))
    if first_page_first:
        job_attrs.append((TAG_NAME, "outputorder", [b"normal"]))
    return await _submit(printer, pdf, title=title, document_format=b"application/pdf", job_attrs=job_attrs)


async def print_raw(printer: str, data: bytes, *, title: str) -> int:
    """Submit printer-ready data (e.g. P-touch raster commands) unchanged; returns the job id."""
    return await _submit(printer, data, title=title, document_format=b"application/vnd.cups-raw", job_attrs=[])


async def _submit(
    printer: str,
    data: bytes,
    *,
    title: str,
    document_format: bytes,
    job_attrs: list[tuple[int, str, list[bytes]]],
) -> int:
    body = encode_request(
        OP_PRINT_JOB,
        2,
        [
            (TAG_URI, "printer-uri", [f"ipp://localhost/printers/{printer}".encode()]),
            (TAG_NAME, "requesting-user-name", [b"spoolman"]),
            (TAG_NAME, "job-name", [title.encode()[:255] or b"Spoolman"]),
            (TAG_MIME, "document-format", [document_format]),
        ],
        job_attrs or None,
    )
    resp = await _ipp(f"/printers/{printer}", body + data)
    if not resp.ok:
        message = _text(resp.first(TAG_OPERATION), "status-message")
        raise PrintingError(
            f"The printer queue {printer!r} refused the job (IPP status 0x{resp.status:04x}"
            + (f": {message}" if message else "")
            + ").",
        )
    job_id = resp.first(TAG_JOB).get("job-id", [0])[0]
    return job_id if isinstance(job_id, int) else 0


# --- HTML -> PDF ----------------------------------------------------------------------------


async def html_to_pdf(html: str) -> bytes:
    """Render a self-contained HTML document to PDF, honouring its CSS @page size/margins."""
    url = renderer_url()
    if url is None:
        raise PrintingError("Printing is not set up on the server (SPOOLMAN_PDF_RENDERER_URL is not set).")
    form = {
        "preferCssPageSize": "true",
        "printBackground": "true",
        # The document's @page rules own the margins; Chromium's defaults would add more.
        "marginTop": "0",
        "marginBottom": "0",
        "marginLeft": "0",
        "marginRight": "0",
    }
    try:
        async with httpx.AsyncClient(timeout=180) as client:
            r = await client.post(
                f"{url}/forms/chromium/convert/html",
                data=form,
                files={"files": ("index.html", html.encode("utf-8"), "text/html")},
            )
    except httpx.HTTPError as e:
        raise PrintingError(f"Could not reach the PDF renderer: {e}") from e
    if r.status_code != 200:  # noqa: PLR2004
        raise PrintingError(f"The PDF renderer failed (HTTP {r.status_code}): {r.text[:200]}")
    return r.content
