"""Logos for the centre of label QR codes, uploaded by the user."""

import logging
import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from spoolman.api.v1.models import Message
from spoolman.database import models
from spoolman.database.database import get_db_session

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/label-logo",
    tags=["label logo"],
)

# Each logo is one row, so there is no limit on how many; this caps a single image (the
# client scales logos to at most 600 px, which is far below it).
MAX_DATA_URL_LENGTH = 2_000_000
ALLOWED_PREFIXES = ("data:image/png;base64,", "data:image/jpeg;base64,", "data:image/webp;base64,")


class LabelLogo(BaseModel):
    id: str = Field(description="Unique id; vendors' label_logo and label designs refer to it.")
    name: str = Field(description="Name shown in the logo pickers.")
    data_url: str = Field(description="The image as a data: URL.")

    @staticmethod
    def from_db(item: models.LabelLogo) -> "LabelLogo":
        """Convert a database row."""
        return LabelLogo(id=item.id, name=item.name, data_url=item.data_url)


class LabelLogoParameters(BaseModel):
    name: str = Field(min_length=1, max_length=128, description="Name shown in the logo pickers.")
    data_url: str = Field(
        max_length=MAX_DATA_URL_LENGTH,
        description="The image as a PNG, JPEG or WebP data: URL.",
    )


@router.get(
    "",
    name="List label logos",
    description="All uploaded label logos, oldest first.",
)
async def find(db: Annotated[AsyncSession, Depends(get_db_session)]) -> list[LabelLogo]:
    """List all uploaded logos."""
    rows = (await db.execute(select(models.LabelLogo).order_by(models.LabelLogo.registered))).scalars().all()
    return [LabelLogo.from_db(r) for r in rows]


@router.post(
    "",
    name="Add label logo",
    description="Upload a logo for label QR codes.",
    response_model=LabelLogo,
    responses={400: {"model": Message}},
)
async def create(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    body: LabelLogoParameters,
) -> LabelLogo | JSONResponse:
    """Store a new logo."""
    if not body.data_url.startswith(ALLOWED_PREFIXES):
        return JSONResponse(
            status_code=400,
            content=Message(message="The logo must be a PNG, JPEG or WebP image.").model_dump(),
        )
    item = models.LabelLogo(
        id=str(uuid.uuid4()),
        registered=datetime.utcnow().replace(microsecond=0),
        name=body.name,
        data_url=body.data_url,
    )
    db.add(item)
    await db.commit()
    logger.info("Added label logo %r (%s, %d characters).", item.name, item.id, len(item.data_url))
    return LabelLogo.from_db(item)


class LabelLogoUpdateParameters(BaseModel):
    name: str = Field(min_length=1, max_length=128, description="New name shown in the logo pickers.")


@router.patch(
    "/{logo_id}",
    name="Rename label logo",
    description="Rename a logo. Its id, and so everything using it, stays the same.",
    response_model=LabelLogo,
    responses={404: {"model": Message}},
)
async def rename(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    logo_id: str,
    body: LabelLogoUpdateParameters,
) -> LabelLogo | JSONResponse:
    """Rename a logo."""
    item = await db.get(models.LabelLogo, logo_id)
    if item is None:
        return JSONResponse(status_code=404, content=Message(message=f"No label logo {logo_id}.").model_dump())
    old = item.name
    item.name = body.name.strip() or old
    await db.commit()
    logger.info("Renamed label logo %r to %r (%s).", old, item.name, logo_id)
    return LabelLogo.from_db(item)


@router.delete(
    "/{logo_id}",
    name="Delete label logo",
    description="Delete a logo. Vendors using it (as QR or label logo) are left with none.",
    response_model=Message,
    responses={404: {"model": Message}},
)
async def delete(
    db: Annotated[AsyncSession, Depends(get_db_session)],
    logo_id: str,
) -> Message | JSONResponse:
    """Delete a logo and clear it from vendors."""
    item = await db.get(models.LabelLogo, logo_id)
    if item is None:
        return JSONResponse(status_code=404, content=Message(message=f"No label logo {logo_id}.").model_dump())
    await db.delete(item)
    await db.execute(update(models.Vendor).where(models.Vendor.label_logo == logo_id).values(label_logo=None))
    await db.execute(
        update(models.Vendor).where(models.Vendor.label_vendor_logo == logo_id).values(label_vendor_logo=None),
    )
    await db.commit()
    logger.info("Deleted label logo %r (%s).", item.name, logo_id)
    return Message(message="Success!")
