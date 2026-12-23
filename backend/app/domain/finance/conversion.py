"""Finance totals in the company's default currency."""

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.purchasing.service import FX_RATES_KEY, convert, load_fx_rates
from app.domain.settings.accessors import get_company_profile_currency
from app.domain.settings.models import AppSetting


class DefaultCurrency:
    """Converts amounts with the saved exchange rates and remembers which rates were missing.

    The latest rates are used for every amount, whatever its date: older rates are not saved.
    """

    def __init__(self, db: Session) -> None:
        self._db = db
        self.currency = get_company_profile_currency(db).strip().upper()
        self._fx = load_fx_rates(db)
        self._missing: set[str] = set()
        self._used_rates = False

    def convert(self, amount: Any, currency: str | None) -> Decimal | None:
        """The amount in the default currency, or None when there is no rate for its currency."""
        code = (currency or self.currency).strip().upper()
        money, missing = convert(amount or 0, code, self._fx, self.currency)
        if missing or money is None:
            self._missing.add(code)
            return None
        self._used_rates = self._used_rates or code != self.currency
        return money.quantize(Decimal("0.01"))

    def notes(self) -> dict[str, Any]:
        """What the reader needs to know about the totals."""
        updated_at: datetime | None = None
        if self._used_rates:
            updated_at = self._db.scalar(select(AppSetting.updated_at).where(AppSetting.key == FX_RATES_KEY))
        return {
            "currency": self.currency,
            "missing_rates": sorted(self._missing),
            "rates_updated_at": updated_at,
        }
