"""The settings API (/api/v1/settings). Each area has its own module in routes/."""

from fastapi import APIRouter

from app.domain.settings.routes.auth_sso import router as auth_sso_router
from app.domain.settings.routes.company import router as company_router
from app.domain.settings.routes.email import router as email_router
from app.domain.settings.routes.eventory import router as eventory_router
from app.domain.settings.routes.first_start import router as first_start_router
from app.domain.settings.routes.integrations import router as integrations_router
from app.domain.settings.routes.inventory_options import router as inventory_options_router
from app.domain.settings.routes.modules import router as modules_router
from app.domain.settings.routes.stagewire import public_router as stagewire_public_router
from app.domain.settings.routes.stagewire import router as stagewire_router
from app.domain.settings.routes.stockwire import router as stockwire_router
from app.domain.settings.routes.system import router as system_router

router = APIRouter()
for _area in (
    system_router,
    modules_router,
    first_start_router,
    inventory_options_router,
    integrations_router,
    auth_sso_router,
    email_router,
    company_router,
    eventory_router,
    stockwire_router,
    stagewire_router,
):
    router.include_router(_area)

# Routes that need no sign-in (Stagewire registration and deep links).
public_router = APIRouter()
public_router.include_router(stagewire_public_router)
