from __future__ import annotations

from datetime import UTC, date, datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from slowapi import Limiter
from slowapi.util import get_remote_address
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.db.session import get_db
from app.domain.auth.deps import get_current_user, require_editor
from app.domain.auth.models import User
from app.domain.jobs.models import Job
from app.domain.realtime.events import emit_realtime_event
from app.domain.warehouse.display_data import (
    default_preset_layout,
    display_extras,
    ensure_default_preset,
    normalize_preset_layout,
)
from app.domain.warehouse.displays import (
    active_packing_session,
    claim_pairing,
    create_pairing,
    display_read,
    ensure_mode,
    find_display_by_token,
    notify_display,
    notify_presets_changed,
    poll_pairing,
    touch_display,
)
from app.domain.warehouse.models import DashboardPreset, Display
from app.domain.warehouse.packing import build_snapshot
from app.domain.warehouse.schemas import PackingSnapshot, WarehouseDashboardRead, WidgetLayoutItem
from app.domain.warehouse.service import build_dashboard

router = APIRouter(prefix="/displays", tags=["displays"])
# Pairing is unauthenticated, so it is throttled per client address.
limiter = Limiter(key_func=get_remote_address, enabled=settings.app_env != "test")


class PairingCreated(BaseModel):
    pairing_id: str
    secret: str
    code: str
    expires_in: int


class PairingStatus(BaseModel):
    status: str
    token: str | None = None
    display_id: int | None = None


class ClaimRequest(BaseModel):
    code: str = Field(min_length=6, max_length=6)
    name: str = Field(min_length=1, max_length=120)

    @field_validator("code")
    @classmethod
    def _digits(cls, value: str) -> str:
        if not value.isdigit():
            raise ValueError("The linking code is 6 digits")
        return value


class DisplayUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    mode: str | None = None
    job_id: int | None = None
    clear_job: bool = False
    preset_id: int | None = None
    clear_preset: bool = False
    options: dict[str, bool] | None = None


class DisplayRead(BaseModel):
    id: int
    name: str
    mode: str
    job_id: int | None = None
    layout: list[WidgetLayoutItem]
    preset_id: int | None = None
    preset_name: str | None = None
    options: dict[str, bool]
    created_at: datetime
    last_seen_at: datetime | None = None
    online: bool


class DisplayState(BaseModel):
    display: DisplayRead
    job_code: str | None = None
    packing_session_id: int | None = None


class PresetRead(BaseModel):
    id: int
    name: str
    layout: list[WidgetLayoutItem]
    assigned_displays: int
    updated_at: datetime | None = None


class PresetWrite(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    layout: list[WidgetLayoutItem] | None = None


class DisplayDashboardRead(WarehouseDashboardRead):
    system_health: str
    inventory_counts: dict[str, int]
    jobs_overview: dict[str, int]
    low_availability: list[dict]
    crew: dict
    led: dict


def get_display_principal(
    x_display_token: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> Display:
    display = find_display_by_token(db, x_display_token)
    if display is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Display is not paired or was revoked")
    return display


def _display_or_404(db: Session, display_id: int) -> Display:
    display = db.get(Display, display_id)
    if display is None or display.revoked_at is not None:
        raise HTTPException(status_code=404, detail="Display not found")
    return display


def _read(display: Display) -> DisplayRead:
    return DisplayRead.model_validate(display_read(display))


def _preset_read(db: Session, preset: DashboardPreset) -> PresetRead:
    assigned = db.scalar(
        select(func.count()).select_from(Display).where(Display.preset_id == preset.id, Display.revoked_at.is_(None))
    ) or 0
    return PresetRead(
        id=preset.id,
        name=preset.name,
        layout=normalize_preset_layout(preset.layout),
        assigned_displays=int(assigned),
        updated_at=preset.updated_at,
    )


@router.post("/pairings", response_model=PairingCreated)
@limiter.limit("10/minute")
def start_pairing(request: Request) -> PairingCreated:
    return PairingCreated(**create_pairing())


@router.get("/pairings/{pairing_id}", response_model=PairingStatus)
def read_pairing(pairing_id: str, secret: str = Query(min_length=8, max_length=128)) -> PairingStatus:
    return PairingStatus(**poll_pairing(pairing_id, secret))


@router.post("/claim", response_model=DisplayRead, status_code=status.HTTP_201_CREATED)
def claim_display(
    payload: ClaimRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_editor),
) -> DisplayRead:
    display = claim_pairing(db, payload.code, payload.name, current_user)
    return _read(display)


@router.get("", response_model=list[DisplayRead])
def list_displays(db: Session = Depends(get_db), _: User = Depends(get_current_user)) -> list[DisplayRead]:
    rows = db.scalars(select(Display).where(Display.revoked_at.is_(None)).order_by(Display.id)).all()
    return [_read(row) for row in rows]


@router.put("/{display_id}", response_model=DisplayRead)
def update_display(
    display_id: int,
    payload: DisplayUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_editor),
) -> DisplayRead:
    display = _display_or_404(db, display_id)
    if payload.name is not None:
        display.name = payload.name.strip()
    if payload.mode is not None:
        display.mode = ensure_mode(payload.mode)
    if payload.clear_preset:
        display.preset_id = None
    elif payload.preset_id is not None:
        if db.get(DashboardPreset, payload.preset_id) is None:
            raise HTTPException(status_code=404, detail="Preset not found")
        display.preset_id = payload.preset_id
    if payload.clear_job:
        display.job_id = None
    elif payload.job_id is not None:
        if db.get(Job, payload.job_id) is None:
            raise HTTPException(status_code=404, detail="Job not found")
        display.job_id = payload.job_id
    if payload.options is not None:
        display.options = {**(display.options or {}), **payload.options}
    db.commit()
    db.refresh(display)
    notify_display(display, "update")
    return _read(display)


@router.delete("/{display_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_display(display_id: int, db: Session = Depends(get_db), _: User = Depends(require_editor)) -> Response:
    display = _display_or_404(db, display_id)
    display.revoked_at = datetime.now(UTC)
    db.commit()
    notify_display(display, "revoke")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/presets", response_model=list[PresetRead])
def list_presets(db: Session = Depends(get_db), _: User = Depends(get_current_user)) -> list[PresetRead]:
    ensure_default_preset(db)
    db.commit()
    presets = db.scalars(select(DashboardPreset).order_by(DashboardPreset.name)).all()
    return [_preset_read(db, preset) for preset in presets]


@router.post("/presets", response_model=PresetRead, status_code=status.HTTP_201_CREATED)
def create_preset(payload: PresetWrite, db: Session = Depends(get_db), _: User = Depends(require_editor)) -> PresetRead:
    name = (payload.name or "").strip()
    if not name:
        raise HTTPException(status_code=422, detail="A preset needs a name")
    if db.scalar(select(DashboardPreset).where(DashboardPreset.name == name)) is not None:
        raise HTTPException(status_code=409, detail="A preset with this name already exists")
    layout = (
        normalize_preset_layout([item.model_dump(mode="json") for item in payload.layout])
        if payload.layout is not None
        else default_preset_layout()
    )
    preset = DashboardPreset(name=name, layout=layout)
    db.add(preset)
    db.commit()
    emit_realtime_event("displays.updated", {"entity": "preset", "action": "create", "id": preset.id})
    return _preset_read(db, preset)


@router.put("/presets/{preset_id}", response_model=PresetRead)
def update_preset(preset_id: int, payload: PresetWrite, db: Session = Depends(get_db), _: User = Depends(require_editor)) -> PresetRead:
    preset = db.get(DashboardPreset, preset_id)
    if preset is None:
        raise HTTPException(status_code=404, detail="Preset not found")
    if payload.name is not None:
        name = payload.name.strip()
        clash = db.scalar(select(DashboardPreset).where(DashboardPreset.name == name, DashboardPreset.id != preset.id))
        if clash is not None:
            raise HTTPException(status_code=409, detail="A preset with this name already exists")
        preset.name = name
    if payload.layout is not None:
        preset.layout = normalize_preset_layout([item.model_dump(mode="json") for item in payload.layout])
    db.commit()
    db.refresh(preset)
    notify_presets_changed(db, preset.id)
    return _preset_read(db, preset)


@router.delete("/presets/{preset_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_preset(preset_id: int, db: Session = Depends(get_db), _: User = Depends(require_editor)) -> Response:
    preset = db.get(DashboardPreset, preset_id)
    if preset is None:
        raise HTTPException(status_code=404, detail="Preset not found")
    in_use = db.scalar(
        select(func.count()).select_from(Display).where(Display.preset_id == preset.id, Display.revoked_at.is_(None))
    ) or 0
    if in_use:
        raise HTTPException(status_code=409, detail="Reassign the displays that use this preset first")
    db.delete(preset)
    db.commit()
    emit_realtime_event("displays.updated", {"entity": "preset", "action": "delete", "id": preset_id})
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", response_model=DisplayState)
def display_state(display: Display = Depends(get_display_principal), db: Session = Depends(get_db)) -> DisplayState:
    job = db.get(Job, display.job_id) if display.job_id else None
    session = active_packing_session(db, display)
    return DisplayState(
        display=_read(display),
        job_code=job.job_code if job else None,
        packing_session_id=session.id if session else None,
    )


@router.get("/me/dashboard", response_model=DisplayDashboardRead)
def display_dashboard(display: Display = Depends(get_display_principal), db: Session = Depends(get_db)) -> DisplayDashboardRead:
    today = date.today()
    base = build_dashboard(db, today).model_dump(mode="json")
    show_crew = bool((display.options or {}).get("show_crew", False))
    return DisplayDashboardRead(**base, **display_extras(db, today, show_crew=show_crew))


@router.get("/me/packing", response_model=PackingSnapshot | None)
def display_packing(display: Display = Depends(get_display_principal), db: Session = Depends(get_db)) -> PackingSnapshot | None:
    session = active_packing_session(db, display)
    if session is None:
        return None
    job = db.get(Job, session.job_id)
    return build_snapshot(db, session, job)


@router.post("/me/heartbeat", status_code=status.HTTP_204_NO_CONTENT)
def display_heartbeat(display: Display = Depends(get_display_principal), db: Session = Depends(get_db)) -> Response:
    touch_display(db, display)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
