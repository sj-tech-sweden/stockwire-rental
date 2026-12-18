from datetime import date, datetime

from pydantic import BaseModel


class ProjectBase(BaseModel):
    name: str
    description: str | None = None
    company_id: int | None = None
    venue_id: int | None = None
    start_date: date | None = None
    end_date: date | None = None
    notes: str | None = None
    status: str = "active"
    productionplanner_auto_sync: bool = False


class ProjectCreate(ProjectBase):
    pass


class ProjectUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    company_id: int | None = None
    venue_id: int | None = None
    start_date: date | None = None
    end_date: date | None = None
    notes: str | None = None
    status: str | None = None
    productionplanner_auto_sync: bool | None = None


class ProjectRead(ProjectBase):
    id: int
    created_at: datetime
    updated_at: datetime
    productionplanner_project_id: str | None = None

    model_config = {"from_attributes": True}
