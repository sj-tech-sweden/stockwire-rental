"""Send browser notifications (Web Push) to the devices of a user."""

from __future__ import annotations

import base64
import json
import logging

import requests
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import HTTPException
from pywebpush import WebPushException, webpush
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.domain.auth.models import PushSubscription
from app.domain.settings.models import AppSetting
from app.domain.settings.outbound import _validate_outbound_integration_url

logger = logging.getLogger(__name__)

VAPID_SETTING_KEY = "notifications.vapid_keys"
# How long the push service keeps a message for a device that is switched off.
TTL_SECONDS = 24 * 60 * 60
TIMEOUT_SECONDS = 10


def _encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode()


def generate_vapid_keys() -> dict[str, str]:
    key = ec.generate_private_key(ec.SECP256R1())
    public = key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    return {
        "public_key": _encode(public),
        "private_key": _encode(key.private_numbers().private_value.to_bytes(32, "big")),
    }


def get_vapid_keys(db: Session) -> dict[str, str]:
    """Keys from the environment, or a pair that is made once and kept in the database."""
    if settings.web_push_vapid_public_key and settings.web_push_vapid_private_key:
        return {
            "public_key": settings.web_push_vapid_public_key,
            "private_key": settings.web_push_vapid_private_key,
        }
    stored = select(AppSetting.value_json).where(AppSetting.key == VAPID_SETTING_KEY)
    value = db.scalar(stored)
    if value is None:
        value = json.dumps(generate_vapid_keys())
        try:
            with db.begin_nested():
                db.add(AppSetting(key=VAPID_SETTING_KEY, value_json=value))
        except IntegrityError:
            # Another request made the keys at the same moment.
            value = db.scalar(stored)
    return json.loads(value)


def send_to_user(db: Session, user_id: int, message: dict[str, str]) -> bool | None:
    """Send to every device of the user. ``None`` when there is no device, else if one got it."""
    subscriptions = db.scalars(select(PushSubscription).where(PushSubscription.user_id == user_id)).all()
    if not subscriptions:
        return None
    private_key = get_vapid_keys(db)["private_key"]
    session = requests.Session()
    session.max_redirects = 0  # a redirect could lead past the address check below
    delivered = False
    for subscription in subscriptions:
        try:
            # The address comes from the browser of a user, so it must not lead into our network.
            _validate_outbound_integration_url(subscription.endpoint, allow_custom_public_host=True)
            webpush(
                subscription_info={
                    "endpoint": subscription.endpoint,
                    "keys": {"p256dh": subscription.p256dh_key, "auth": subscription.auth_key},
                },
                data=json.dumps(message),
                vapid_private_key=private_key,
                vapid_claims={"sub": settings.web_push_vapid_subject},
                ttl=TTL_SECONDS,
                timeout=TIMEOUT_SECONDS,
                requests_session=session,
            )
            delivered = True
        except WebPushException as exc:
            if exc.response is not None and exc.response.status_code in (404, 410):
                # The browser has dropped the subscription, so it will never work again.
                db.delete(subscription)
            else:
                logger.warning("Web push failed for user %s: %s", user_id, exc)
        except (HTTPException, ValueError, requests.RequestException) as exc:
            logger.warning("Web push failed for user %s: %s", user_id, exc)
    return delivered
