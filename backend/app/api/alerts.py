"""Price alerts a user sets for the real-price coins."""

from datetime import datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from app.api.deps import CurrentUser, SessionDep
from app.intelligence.public_market import PUBLIC_PAIRS
from app.models import PriceAlert
from app.services.alerts import MAX_ACTIVE_ALERTS

router = APIRouter(prefix="/api/v1")


class AlertIn(BaseModel):
    symbol: str = Field(min_length=1, max_length=20)
    direction: Literal["above", "below"]
    price: Decimal = Field(gt=0, max_digits=24, decimal_places=10)
    note: str = Field(default="", max_length=140)


class AlertOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    symbol: str
    direction: str
    price: Decimal
    note: str
    is_active: bool
    created_at: datetime
    triggered_at: datetime | None
    triggered_price: Decimal | None
    delivered: int | None


@router.get("/alerts", response_model=list[AlertOut])
async def list_alerts(session: SessionDep, user: CurrentUser) -> list[PriceAlert]:
    rows = await session.execute(
        select(PriceAlert)
        .where(PriceAlert.user_id == user.id)
        .order_by(PriceAlert.is_active.desc(), PriceAlert.created_at.desc())
        .limit(100)
    )
    return list(rows.scalars().all())


@router.post("/alerts", response_model=AlertOut, status_code=status.HTTP_201_CREATED)
async def create_alert(body: AlertIn, session: SessionDep, user: CurrentUser) -> PriceAlert:
    symbol = body.symbol.upper()
    if symbol not in PUBLIC_PAIRS:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Alarm yalnızca gerçek fiyatlı coinler için kurulabilir.",
        )
    active = await session.scalar(
        select(func.count())
        .select_from(PriceAlert)
        .where(PriceAlert.user_id == user.id, PriceAlert.is_active.is_(True))
    )
    if (active or 0) >= MAX_ACTIVE_ALERTS:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"En fazla {MAX_ACTIVE_ALERTS} etkin alarm kurulabilir; önce birini silin.",
        )
    alert = PriceAlert(
        user_id=user.id,
        symbol=symbol,
        direction=body.direction,
        price=body.price,
        note=body.note.strip(),
    )
    session.add(alert)
    await session.commit()
    await session.refresh(alert)
    return alert


@router.delete("/alerts/{alert_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_alert(alert_id: str, session: SessionDep, user: CurrentUser) -> Response:
    alert = await session.get(PriceAlert, alert_id)
    # Someone else's alert looks exactly like a missing one.
    if alert is None or alert.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "alert not found")
    await session.delete(alert)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
