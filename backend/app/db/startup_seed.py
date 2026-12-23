"""Defaults that every start adds when they are missing."""

import logging

logger = logging.getLogger(__name__)


def seed_defaults() -> None:
    """Default report, quote and notification templates. Safe to run any number of times."""
    from app.db.session import SessionLocal
    from app.domain.notifications.seed import seed_notification_defaults
    from app.domain.quotes.templates import ensure_default_quote_template
    from app.domain.reports.seed import seed_report_templates

    with SessionLocal() as db:
        count = seed_report_templates(db)
        if count:
            logger.info("Seeded %d default report templates", count)
        # Ensure the default Quote template exists/is up to date (letterhead
        # opt-out, daily-rate labour layout, Swedish translation).
        ensure_default_quote_template(db)
        seed_notification_defaults(db)
