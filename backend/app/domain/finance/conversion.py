"""Amounts in the company's default currency.

An amount in another currency is converted once, when it is added, and then stays the same when the
rates change. What was entered is kept next to it with the rate. When the rate is missing, the amount
waits in its own currency until there is one (``convert_waiting``).
"""

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.finance.models import FinancialTransaction
from app.domain.inventory.models import Device
from app.domain.purchasing.service import (
    FX_RATES_KEY,
    convert,
    converted_money,
    exchange_rate,
    load_fx_rates,
)
from app.domain.realtime.events import emit_realtime_event
from app.domain.settings.accessors import get_company_profile_currency
from app.domain.settings.models import AppSetting


# What the amount columns hold.
MAX_AMOUNT = Decimal("9999999999.99")
MAX_PURCHASE_PRICE = Decimal("99999999.99")


def _still_converted(value: Any, original: Any, rate: Any) -> bool:
    """False when the converted amount was changed afterwards, by hand or by undoing a change."""
    if value is None or original is None or rate is None:
        return False
    return converted_money(original, rate) == Decimal(str(value)).quantize(Decimal("0.01"))


def original_values(tx: FinancialTransaction) -> dict[str, Any]:
    known = _still_converted(tx.amount, tx.original_amount, tx.exchange_rate)
    return {
        "original_amount": tx.original_amount if known else None,
        "original_currency": tx.original_currency if known else None,
        "exchange_rate": tx.exchange_rate if known else None,
    }


def original_purchase_price(device: Device) -> dict[str, Any]:
    waiting = device.purchase_price is None and device.purchase_price_rate is None
    known = waiting or _still_converted(
        device.purchase_price, device.purchase_price_original, device.purchase_price_rate
    )
    return {
        "purchase_price_original": device.purchase_price_original if known else None,
        "purchase_price_original_currency": device.purchase_price_original_currency if known else None,
        "purchase_price_rate": device.purchase_price_rate if known else None,
    }


def save_in_default_currency(db: Session, tx: FinancialTransaction) -> None:
    """Convert a new amount. Without a rate it waits in its own currency."""
    currency = get_company_profile_currency(db).strip().upper()
    tx.original_amount = tx.original_currency = tx.exchange_rate = None
    tx.awaiting_rate = len(currency) == 3 and tx.currency.upper() != currency
    if tx.awaiting_rate:
        _convert_transaction(tx, currency, load_fx_rates(db))


def _convert_transaction(tx: FinancialTransaction, currency: str, fx: dict[str, Any] | None) -> bool:
    if tx.currency.upper() == currency:  # the default currency was changed to this one
        tx.awaiting_rate = False
        return True
    amount = Decimal(str(tx.amount or 0)).quantize(Decimal("0.01"))  # as the column saves it
    rate = exchange_rate(tx.currency.upper(), currency, fx)
    if rate is None or converted_money(amount, rate) > MAX_AMOUNT:
        return False
    tx.original_amount, tx.original_currency, tx.exchange_rate = amount, tx.currency.upper(), rate
    tx.amount, tx.currency, tx.awaiting_rate = converted_money(amount, rate), currency, False
    return True


def convert_waiting(db: Session) -> None:
    """Convert what was added before there was a rate for it.

    Amounts that were saved in the default currency are left alone when that setting is changed. The
    totals convert them, and nothing is lost when the setting is changed back.
    """
    currency = get_company_profile_currency(db).strip().upper()
    fx = load_fx_rates(db)
    if fx is None or len(currency) != 3:
        return
    transactions = db.scalars(
        select(FinancialTransaction)
        .where(FinancialTransaction.awaiting_rate.is_(True))
        .with_for_update(skip_locked=True)
    ).all()
    changed = [_convert_transaction(tx, currency, fx) for tx in transactions]

    devices = db.scalars(
        select(Device)
        .where(
            Device.purchase_price.is_(None),
            Device.purchase_price_rate.is_(None),
            Device.purchase_price_original.is_not(None),
        )
        .with_for_update(skip_locked=True)
    ).all()
    priced = 0
    for device in devices:
        rate = exchange_rate(device.purchase_price_original_currency, currency, fx)
        if rate is None or converted_money(device.purchase_price_original, rate) > MAX_PURCHASE_PRICE:
            continue
        device.purchase_price_rate = rate
        device.purchase_price = converted_money(device.purchase_price_original, rate)
        priced += 1
    db.commit()
    if any(changed):
        emit_realtime_event("finance.updated", {"entity": "transaction", "action": "convert", "id": None})
    if priced:
        emit_realtime_event("inventory.updated", {"entity": "device", "action": "convert", "id": None})


class DefaultCurrency:
    """Totals in the default currency. Remembers which rates were missing.

    Transactions are normally saved in the default currency already. The others, such as those from
    before the default currency was changed, are converted with the latest rates.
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
