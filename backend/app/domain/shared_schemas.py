from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, Field

# A price, cost or rate someone fills in.
NonNegative = Annotated[Decimal, Field(ge=0)]


class ProductionPlannerSyncResponse(BaseModel):
    success: bool
    message: str
    productionplanner_project_id: str | None = None
    productionplanner_url: str | None = None
