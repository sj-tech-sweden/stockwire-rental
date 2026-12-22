"""The inventory API (/api/v1/inventory). Each area has its own module in routes/."""

from fastapi import APIRouter

from app.domain.inventory.routes.categories import router as categories_router
from app.domain.inventory.routes.defects import router as defects_router
from app.domain.inventory.routes.devices import router as devices_router
from app.domain.inventory.routes.imports import router as imports_router
from app.domain.inventory.routes.maintenance import router as maintenance_router
from app.domain.inventory.routes.models3d import router as models3d_router
from app.domain.inventory.routes.products import router as products_router
from app.domain.inventory.routes.scanning import router as scanning_router
from app.domain.inventory.routes.stock import router as stock_router
from app.domain.inventory.routes.suppliers import router as suppliers_router
from app.domain.inventory.routes.zones import router as zones_router

router = APIRouter()
for _area in (
    imports_router,
    zones_router,
    categories_router,
    products_router,
    devices_router,
    maintenance_router,
    defects_router,
    scanning_router,
    suppliers_router,
    stock_router,
    models3d_router,
):
    router.include_router(_area)
