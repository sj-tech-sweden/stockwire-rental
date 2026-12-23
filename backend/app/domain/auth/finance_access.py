"""Who may see money, and how amounts are kept from everyone else.

Admins and managers see everything. For other roles, pages that are only about money answer
403 (``require_finance``), and amounts inside other answers, such as a product's price, are
blanked by ``FinanceRedactionMiddleware``. A price field with a new name must be added to
``MONEY_FIELDS``; ``tests/test_roles.py`` fails until it is.
"""

import json
import re
from typing import Any

from fastapi import Depends, HTTPException, Request, status
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.domain.auth.deps import get_current_user
from app.domain.auth.models import User

FINANCE_ROLES = {"admin", "manager"}

MONEY_FIELDS = frozenset(
    {
        # Products, devices and suppliers
        "rental_price",
        "daily_rate",
        "replace_cost",
        "crew_hourly_rate",
        "unit_cost",
        "unit_price",
        "purchase_price",
        "purchase_price_original",
        "purchase_price_original_currency",
        "purchase_price_rate",
        "sold_price",
        "freight_cost",
        "min_unit_cost",
        "max_unit_cost",
        # Jobs and returns
        "sales_price",
        "invoice_paid",
        "invoice_paid_at",
        "charge_amount",
        "suggested_charge",
        "estimated_value",
        # Crew
        "hourly_rate",
        "hourly_rate_override",
        "default_hourly_rate",
        "default_daily_rate",
        "crew_member_hourly_rate",
        "crew_member_daily_rate",
        # Purchasing
        "converted_unit_cost",
        "line_total",
        "total_base",
        "grand_total_base",
        "freight_base",
        # Maintenance, stocktakes and reports
        "cost",
        "maintenance_cost",
        "cost_per_device",
        "lost_value",
        "found_value",
        "net_value",
        "revenue",
        "period_revenue",
        "priced_revenue",
        "payback",
        # Quotes
        "subtotal",
        "vat_amount",
        "vat_rate",
        "default_markup_pct",
    }
)
# Names that mean money in a report, but something else in other answers.
REPORT_MONEY_FIELDS = MONEY_FIELDS | {"value", "rate", "total", "remaining"}

# Uploaded or generated files that are about money. The category is free text, so match
# the usual words in English and Swedish instead of exact names.
_FINANCE_FILE_CATEGORY = re.compile(
    r"quot|invoice|purchase[\s_-]*order|receipt|offert|faktur|ink[oö]psorder|kvitto", re.IGNORECASE
)


def is_finance_file_category(category: str | None) -> bool:
    return bool(_FINANCE_FILE_CATEGORY.search(category or ""))


def report_amounts(request: Request) -> None:
    """Router dependency for answers that also use plain names, such as ``value``, for amounts."""
    request.state.money_fields = REPORT_MONEY_FIELDS


def can_see_finances(user: User | None) -> bool:
    return user is not None and user.role in FINANCE_ROLES


def require_finance(current_user: User = Depends(get_current_user)) -> User:
    if not can_see_finances(current_user):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Finance access required")
    return current_user


def redact(data: Any, fields: frozenset[str] | set[str] = MONEY_FIELDS) -> Any:
    """Return ``data`` with every amount set to None. The change history of an amount is left out."""
    if isinstance(data, dict):
        return {
            key: None if key in fields else redact(value, fields)
            for key, value in data.items()
            if not (
                key in fields and isinstance(value, dict) and {"before", "after"} & value.keys()
            )
        }
    if isinstance(data, (list, tuple)):
        return [redact(item, fields) for item in data]
    return data


class FinanceRedactionMiddleware:
    """Blank the amounts in JSON answers to users who may not see money.

    ``get_current_user`` sets ``request.state.hide_finances`` while the request runs.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        state = scope.setdefault("state", {})
        start: Message | None = None
        body = bytearray()

        async def redacting_send(message: Message) -> None:
            nonlocal start
            if message["type"] == "http.response.start":
                content_type = Headers(raw=message["headers"]).get("content-type", "")
                if state.get("hide_finances") and content_type.startswith("application/json"):
                    start = message
                    return
            elif message["type"] == "http.response.body" and start is not None:
                body.extend(message.get("body", b""))
                if message.get("more_body"):
                    return
                payload = bytes(body)
                if payload:
                    fields = state.get("money_fields", MONEY_FIELDS)
                    payload = json.dumps(
                        redact(json.loads(payload), fields),
                        ensure_ascii=False,
                        separators=(",", ":"),
                    ).encode("utf-8")
                    MutableHeaders(raw=start["headers"])["content-length"] = str(len(payload))
                await send(start)
                await send({"type": "http.response.body", "body": payload})
                return
            await send(message)

        await self.app(scope, receive, redacting_send)
