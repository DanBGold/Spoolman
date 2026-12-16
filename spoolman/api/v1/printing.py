"""Print labels and reports on a printer attached to the Spoolman host."""

import json
import logging
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from spoolman import printing
from spoolman.api.v1.models import Message
from spoolman.database import setting as db_setting
from spoolman.database.database import get_db_session
from spoolman.exceptions import ItemNotFoundError
from spoolman.settings import parse_setting

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/print",
    tags=["print"],
)


class PrinterInfo(BaseModel):
    name: str = Field(description="CUPS queue name, used to print.")
    description: str = Field(description="Human-readable name.")
    location: str = Field(description="Where the printer is, as set on the host.")
    model: str = Field(description="Make and model reported by the queue.")
    state: str = Field(description="idle, printing, stopped or unknown.")
    accepting: bool = Field(description="Whether the queue accepts new jobs.")
    is_default: bool = Field(description="Whether this is the host's default printer.")


class PrintStatus(BaseModel):
    available: bool = Field(description="Whether printing from the server works right now.")
    reason: str | None = Field(None, description="Why printing is unavailable, when it is.")
    printers: list[PrinterInfo] = Field(default_factory=list, description="The host's print queues.")
    printer: str | None = Field(
        None,
        description="The printer Spoolman prints to: the print_printer setting, else the host default.",
    )


class PrintRequest(BaseModel):
    html: str = Field(description="A self-contained HTML document; its CSS @page rules set the page size.")
    title: str = Field("Spoolman", max_length=255, description="Job name shown in the print queue.")
    printer: str | None = Field(None, description="Queue to print to; defaults to the configured printer.")
    copies: int = Field(1, ge=1, le=99, description="Number of copies.")
    first_page_first: bool = Field(
        default=False,
        description=(
            "Print page 1 first even on printers that normally print in reverse (face-up output), "
            "e.g. label sheets whose first page skips used positions."
        ),
    )


class PrintResult(BaseModel):
    job_id: int = Field(description="CUPS job id.")
    printer: str = Field(description="Queue the job went to.")
    pages_pdf_bytes: int = Field(description="Size of the rendered PDF sent to the printer.")


async def _configured_printer(db: AsyncSession) -> str:
    definition = parse_setting("print_printer")
    try:
        raw = (await db_setting.get(db, definition)).value
    except ItemNotFoundError:
        raw = definition.default
    value = json.loads(raw)
    return value if isinstance(value, str) else ""


def _pick(configured: str, printers: list[printing.Printer]) -> str | None:
    names = {p.name for p in printers}
    if configured and configured in names:
        return configured
    default = next((p.name for p in printers if p.is_default), None)
    return default or (printers[0].name if printers else None)


@router.get(
    "",
    name="Printing status",
    description="Whether server-side printing is available, the host's printers and the one in use.",
)
async def status(db: Annotated[AsyncSession, Depends(get_db_session)]) -> PrintStatus:
    """Report whether printing works, the host's printers and the one in use."""
    reason = printing.unavailable_reason()
    if reason:
        return PrintStatus(available=False, reason=reason)
    try:
        printers = await printing.list_printers()
    except printing.PrintingError as e:
        return PrintStatus(available=False, reason=str(e))
    chosen = _pick(await _configured_printer(db), printers)
    return PrintStatus(
        available=chosen is not None,
        reason=None if chosen else "No printers are set up on the server.",
        printers=[PrinterInfo(**p.__dict__) for p in printers],
        printer=chosen,
    )


@router.post(
    "",
    name="Print a document",
    description=(
        "Render a self-contained HTML document (a label sheet or report) to PDF and send it to a "
        "printer attached to the Spoolman host."
    ),
    response_model=PrintResult,
    responses={400: {"model": Message}, 503: {"model": Message}},
)
async def print_document(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    body: PrintRequest,
) -> PrintResult | JSONResponse:
    """Render the HTML to PDF and send it to the printer."""
    reason = printing.unavailable_reason()
    if reason:
        return JSONResponse(status_code=503, content=Message(message=reason).model_dump())
    try:
        printers = await printing.list_printers()
        printer = body.printer if body.printer else _pick(await _configured_printer(db), printers)
        if printer is None or printer not in {p.name for p in printers}:
            return JSONResponse(
                status_code=400,
                content=Message(message=f"Unknown printer: {printer or '(none set up)'}").model_dump(),
            )
        pdf = await printing.html_to_pdf(body.html)
        job_id = await printing.print_pdf(
            printer,
            pdf,
            title=body.title,
            copies=body.copies,
            first_page_first=body.first_page_first,
        )
    except printing.PrintingError as e:
        logger.warning("Printing failed: %s", e)
        return JSONResponse(status_code=503, content=Message(message=str(e)).model_dump())
    logger.info("Sent %r to %s as job %d (%d bytes PDF).", body.title, printer, job_id, len(pdf))
    return PrintResult(job_id=job_id, printer=printer, pages_pdf_bytes=len(pdf))
