"""IPP encoding/decoding and the CUPS client, against a fake CUPS on a unix socket."""

import asyncio
import struct
from pathlib import Path

import pytest

from spoolman import printing
from spoolman.printing import (
    OP_CUPS_GET_PRINTERS,
    OP_PRINT_JOB,
    TAG_ENUM,
    TAG_INTEGER,
    TAG_JOB,
    TAG_KEYWORD,
    TAG_NAME,
    TAG_OPERATION,
    TAG_PRINTER,
    TAG_TEXT,
    decode_response,
    encode_request,
)


def _attr(tag: int, name: str, value: bytes) -> bytes:
    n = name.encode()
    return struct.pack(">BH", tag, len(n)) + n + struct.pack(">H", len(value)) + value


def _response(status: int, groups: list[tuple[int, list[bytes]]]) -> bytes:
    out = struct.pack(">BBHI", 2, 0, status, 1)
    for tag, attrs in groups:
        out += bytes([tag]) + b"".join(attrs)
    return out + b"\x03"


def test_encode_request_layout() -> None:
    data = encode_request(
        OP_CUPS_GET_PRINTERS,
        7,
        [(TAG_KEYWORD, "requested-attributes", [b"printer-name", b"printer-state"])],
        [(TAG_INTEGER, "copies", [struct.pack(">i", 2)])],
    )
    assert data[:8] == struct.pack(">BBHI", 2, 0, OP_CUPS_GET_PRINTERS, 7)
    assert data[8] == TAG_OPERATION
    assert b"attributes-charset" in data
    assert b"utf-8" in data
    # The second value of a multi-valued attribute has an empty name.
    assert struct.pack(">BH", TAG_KEYWORD, 0) + struct.pack(">H", 13) + b"printer-state" in data
    assert bytes([TAG_JOB]) + _attr(TAG_INTEGER, "copies", struct.pack(">i", 2)) in data
    assert data.endswith(b"\x03")


def test_decode_response_groups_and_values() -> None:
    body = _response(
        0x0000,
        [
            (TAG_OPERATION, [_attr(0x47, "attributes-charset", b"utf-8")]),
            (
                TAG_PRINTER,
                [
                    _attr(TAG_NAME, "printer-name", b"HP"),
                    _attr(TAG_ENUM, "printer-state", struct.pack(">i", 3)),
                    _attr(TAG_KEYWORD, "printer-state-reasons", b"none"),
                    struct.pack(">BHH", TAG_KEYWORD, 0, 5) + b"other",
                ],
            ),
            (TAG_PRINTER, [_attr(TAG_NAME, "printer-name", b"Label")]),
        ],
    )
    resp = decode_response(body)
    assert resp.ok
    printers = [attrs for tag, attrs in resp.groups if tag == TAG_PRINTER]
    assert printers[0]["printer-name"] == ["HP"]
    assert printers[0]["printer-state"] == [3]
    assert printers[0]["printer-state-reasons"] == ["none", "other"]
    assert printers[1]["printer-name"] == ["Label"]


def test_unavailable_reasons(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv("SPOOLMAN_PDF_RENDERER_URL", raising=False)
    assert "SPOOLMAN_PDF_RENDERER_URL" in (printing.unavailable_reason() or "")
    monkeypatch.setenv("SPOOLMAN_PDF_RENDERER_URL", "http://gotenberg:3000/")
    monkeypatch.setenv("SPOOLMAN_CUPS_SOCKET", str(tmp_path / "missing.sock"))
    assert "CUPS" in (printing.unavailable_reason() or "")
    assert printing.renderer_url() == "http://gotenberg:3000"


class FakeCups:
    """A minimal CUPS answering CUPS-Get-Printers and Print-Job over a unix socket."""

    def __init__(self) -> None:
        """Start with no jobs."""
        self.jobs: list[tuple[str, bytes, bytes]] = []

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        """Answer one HTTP request carrying an IPP operation."""
        head = await reader.readuntil(b"\r\n\r\n")
        lines = head.decode().split("\r\n")
        path = lines[0].split(" ")[1]
        length = int(next(v for k, _, v in (ln.partition(": ") for ln in lines) if k.lower() == "content-length"))
        body = await reader.readexactly(length)
        op = struct.unpack(">H", body[2:4])[0]
        if op == OP_CUPS_GET_PRINTERS:
            reply = _response(
                0,
                [
                    (TAG_OPERATION, []),
                    (
                        TAG_PRINTER,
                        [
                            _attr(TAG_NAME, "printer-name", b"HP_Color_LaserJet_M479"),
                            _attr(TAG_TEXT, "printer-info", b"HP Color LaserJet"),
                            _attr(TAG_ENUM, "printer-state", struct.pack(">i", 3)),
                            _attr(0x22, "printer-is-accepting-jobs", b"\x01"),
                            _attr(TAG_ENUM, "printer-type", struct.pack(">i", 0x20000)),
                        ],
                    ),
                ],
            )
        elif op == OP_PRINT_JOB:
            end = body.index(b"\x03", body.index(b"copies"))
            self.jobs.append((path, body[:end], body[end + 1 :]))
            reply = _response(
                0, [(TAG_OPERATION, []), (TAG_JOB, [_attr(TAG_INTEGER, "job-id", struct.pack(">i", 42))])]
            )
        else:
            reply = _response(0x0501, [(TAG_OPERATION, [])])
        writer.write(
            b"HTTP/1.1 200 OK\r\nContent-Type: application/ipp\r\n"
            + f"Content-Length: {len(reply)}\r\nConnection: close\r\n\r\n".encode()
            + reply,
        )
        await writer.drain()
        writer.close()


@pytest.mark.asyncio
async def test_list_and_print_via_fake_cups(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    sock = tmp_path / "cups.sock"
    cups = FakeCups()
    server = await asyncio.start_unix_server(cups.handle, path=str(sock))
    monkeypatch.setenv("SPOOLMAN_CUPS_SOCKET", str(sock))
    try:
        printers = await printing.list_printers()
        assert [(p.name, p.description, p.state, p.accepting, p.is_default) for p in printers] == [
            ("HP_Color_LaserJet_M479", "HP Color LaserJet", "idle", True, True),
        ]
        job = await printing.print_pdf("HP_Color_LaserJet_M479", b"%PDF-1.7 test", title="Labels", copies=2)
        assert job == 42
        path, attrs, document = cups.jobs[0]
        assert path == "/printers/HP_Color_LaserJet_M479"
        assert b"ipp://localhost/printers/HP_Color_LaserJet_M479" in attrs
        assert b"application/pdf" in attrs
        assert b"Labels" in attrs
        assert struct.pack(">i", 2) in attrs
        assert document == b"%PDF-1.7 test"
        # Normal jobs leave the page order to the printer; label sheets ask for page 1 first.
        assert b"outputorder" not in attrs
        await printing.print_pdf("HP_Color_LaserJet_M479", b"%PDF", title="Sheet", first_page_first=True)
        _, attrs, document = cups.jobs[1]
        assert bytes([TAG_JOB]) in attrs
        assert _attr(TAG_NAME, "outputorder", b"normal") in attrs
        assert document == b"%PDF"
    finally:
        server.close()
        await server.wait_closed()
