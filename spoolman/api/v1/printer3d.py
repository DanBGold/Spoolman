"""The connected 3D printers: what Spoolman last saw of them, and sending spools on request."""

from fastapi import APIRouter
from pydantic import BaseModel, Field

from spoolman import printers3d

router = APIRouter(
    prefix="/printer3d",
    tags=["printer3d"],
)


class PrinterState(BaseModel):
    online: bool = Field(description="Whether the printer answered the last time Spoolman looked.")
    state: str = Field(description="Klipper's print state: standby, printing, paused, complete, ...")
    active: str = Field(description='The slot feeding the nozzle, e.g. "CFS 2 slot B".')
    checked: float = Field(description="When Spoolman last looked (Unix time), 0 if never.")
    pending: int = Field(description="Slot writes waiting for the print to finish.")


class PrinterEvent(BaseModel):
    time: float
    printer_id: str
    printer: str
    message: str
    error: bool


class Printer3dStatus(BaseModel):
    printers: dict[str, PrinterState] = Field(description="By printer id, for connected printers.")
    events: list[PrinterEvent] = Field(description="Recent sends, deductions and problems, newest first.")


class SyncResult(BaseModel):
    sent: int = Field(description="How many spools were sent to the printer's slots.")


@router.get(
    "/status",
    name="3D printer status",
    description="What Spoolman last saw of each connected 3D printer, and its recent activity.",
)
async def get_status() -> Printer3dStatus:
    """Report the connected printers and recent activity."""
    printers = {
        pid: PrinterState(
            online=st.online,
            state=st.state,
            active=st.active,
            checked=st.checked,
            pending=len(st.pending),
        )
        for pid, st in printers3d.all_status().items()
    }
    return Printer3dStatus(printers=printers, events=[PrinterEvent(**e) for e in printers3d.events()])


@router.post(
    "/{printer_id}/sync",
    name="Send spools to a 3D printer",
    description="Write the filament of every spool at the printer's CFS slots into those slots now.",
)
async def sync(printer_id: str) -> SyncResult:
    """Send the spools at a printer's slots to it."""
    return SyncResult(sent=await printers3d.sync_printer(printer_id))
