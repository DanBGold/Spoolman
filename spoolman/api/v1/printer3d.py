"""The connected 3D printers: what Spoolman last saw of them, and sending spools on request."""

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from spoolman import printers3d
from spoolman.database.database import get_db_session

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


class OccupantsRequest(BaseModel):
    spool_id: int | None = Field(default=None, description="The spool being moved; leave out for a new spool.")
    extra: dict[str, str | None] = Field(
        default_factory=dict,
        description="The spool extra fields being changed, as in a spool update (null clears a field).",
    )


class Occupant(BaseModel):
    id: int
    name: str = Field(description="The spool's manufacturer and filament name.")
    location: str = Field(description="The spool's location text.")


class OccupantsResult(BaseModel):
    printer: str = Field(description="Name of the 3D printer whose slot it is; empty if it isn't a printer slot.")
    location_fields: list[str] = Field(description="Keys of the extra fields that make up a location.")
    spools: list[Occupant] = Field(description="Unarchived spools already in that slot.")


@router.post(
    "/occupants",
    name="Find spools in a 3D printer slot",
    description="Which other spools are in the printer slot a spool is about to be put in. Changes nothing.",
)
async def find_occupants(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    body: OccupantsRequest,
) -> OccupantsResult:
    """Look up the spools a move into a printer slot would push out."""
    printer, spools = await printers3d.occupants(db, body.extra, body.spool_id)
    return OccupantsResult(
        printer=printer.name if printer else "",
        location_fields=await printers3d.location_keys(db),
        spools=[
            Occupant(
                id=s.id,
                name=" ".join(x for x in (s.filament.vendor.name if s.filament.vendor else None, s.filament.name) if x),
                location=s.location or "",
            )
            for s in spools
        ],
    )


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
