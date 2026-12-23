from fastapi import APIRouter

from app.api.v1.health import router as health_router
from app.api.v1.metrics import router as metrics_router
from app.domain.audit.router import router as audit_router
from app.domain.auth.invitations import router as invitations_router
from app.domain.auth.router import router as auth_router
from app.domain.backups.router import router as backups_router
from app.domain.custom_fields.router import router as custom_fields_router
from app.domain.customers.router import companies_router, persons_router
from app.domain.crew.router import router as crew_router
from app.domain.reports.router import router as reports_router
from app.domain.reports.warehouse_router import router as warehouse_reports_router
from app.domain.finance.router import router as finance_router
from app.domain.cases.router import router as cases_router
from app.domain.history.router import router as history_router
from app.domain.integrations.router import router as integrations_router
from app.domain.integrations.sync_log_router import router as sync_log_router
from app.domain.inventory.sites_router import router as sites_router
from app.domain.inventory.transfers_router import router as transfers_router
from app.domain.route_planner.router import router as route_planner_router
from app.domain.calendar_feeds.router import router as calendar_feeds_router
from app.assistant.router import router as assistant_router
from app.domain.warehouse.display_router import router as displays_router
from app.domain.warehouse.router import router as warehouse_router
from app.domain.warehouse_leds.router import router as warehouse_leds_router
from app.domain.inventory.router import router as inventory_router
from app.domain.inventory.public_router import router as public_products_router
from app.domain.inventory.public_router import stockwire_router
from app.domain.inventory.vendor_router import plugin_router as vendor_catalog_router
from app.domain.inventory.vendor_router import router as vendor_products_router
from app.domain.inventory.vendor_router import sources_router as vendor_sources_router
from app.domain.jobs.router import partner_subrental_router, router as jobs_router
from app.domain.jobs.returns_router import router as returns_router
from app.domain.inventory.stocktake_router import router as stocktake_router
from app.domain.notifications.router import router as notifications_router
from app.domain.partners.router import links_router as partner_links_router
from app.domain.partners.router import partner_router as partner_api_router
from app.domain.partners.router import public_router as partner_pairing_router
from app.domain.purchasing.router import router as purchasing_router
from app.domain.projects.router import router as projects_router
from app.domain.quotes.router import router as quotes_router
from app.domain.realtime.router import router as realtime_router
from app.domain.settings.router import public_router as settings_public_router
from app.domain.settings.router import router as settings_router
from app.domain.storage.router import router as storage_router
from app.domain.venues.router import router as venues_router

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health_router)
api_router.include_router(metrics_router)
api_router.include_router(auth_router)
api_router.include_router(invitations_router)
api_router.include_router(audit_router)
api_router.include_router(backups_router)
api_router.include_router(inventory_router)
api_router.include_router(sites_router)
api_router.include_router(transfers_router)
api_router.include_router(public_products_router)
api_router.include_router(stockwire_router)
api_router.include_router(vendor_products_router)
api_router.include_router(vendor_catalog_router)
api_router.include_router(vendor_sources_router)
api_router.include_router(custom_fields_router)
api_router.include_router(companies_router)
api_router.include_router(persons_router)
api_router.include_router(crew_router)
api_router.include_router(warehouse_reports_router)
api_router.include_router(reports_router)
api_router.include_router(jobs_router)
api_router.include_router(returns_router)
api_router.include_router(stocktake_router)
api_router.include_router(partner_subrental_router)
api_router.include_router(partner_pairing_router)
api_router.include_router(partner_api_router)
api_router.include_router(partner_links_router)
api_router.include_router(cases_router)
api_router.include_router(history_router)
api_router.include_router(notifications_router)
api_router.include_router(purchasing_router)
api_router.include_router(projects_router)
api_router.include_router(realtime_router)
api_router.include_router(venues_router)
api_router.include_router(finance_router)
api_router.include_router(settings_router)
api_router.include_router(settings_public_router)
api_router.include_router(storage_router)
api_router.include_router(integrations_router)
api_router.include_router(sync_log_router)
api_router.include_router(route_planner_router)
api_router.include_router(warehouse_router)
api_router.include_router(displays_router)
api_router.include_router(warehouse_leds_router)
api_router.include_router(calendar_feeds_router)
api_router.include_router(assistant_router)
api_router.include_router(quotes_router)
