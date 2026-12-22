"""Send browser notifications (Web Push) to the devices of a user."""

from __future__ import annotations

import base64
import json
import logging

import requests
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from pywebpush import WebPushException, webpush
from requests.adapters import HTTPAdapter
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from urllib3.connection import HTTPSConnection
from urllib3.connectionpool import HTTPSConnectionPool

from app.config import settings
from app.domain.auth.models import PushSubscription
from app.domain.settings.models import AppSetting
from app.domain.settings.outbound import (
    _validate_connected_outbound_socket,
    _validate_outbound_integration_url,
)

logger = logging.getLogger(__name__)

VAPID_SETTING_KEY = "notifications.vapid_keys"
# How long the push service keeps a message for a device that is switched off.
TTL_SECONDS = 24 * 60 * 60
TIMEOUT_SECONDS = 10
# Push services refuse messages over 4 KB, and a notification shows only a few lines.
MAX_TITLE_BYTES = 400
MAX_BODY_BYTES = 2500


class _PublicHTTPSConnection(HTTPSConnection):
    """Checks the address after connecting: a second DNS lookup could give an internal one."""

    def _new_conn(self):
        sock = super()._new_conn()
        _validate_connected_outbound_socket(sock)
        return sock


class _PublicHTTPSConnectionPool(HTTPSConnectionPool):
    ConnectionCls = _PublicHTTPSConnection


class _PublicHTTPSAdapter(HTTPAdapter):
    def init_poolmanager(self, *args, **kwargs):
        super().init_poolmanager(*args, **kwargs)
        self.poolmanager.pool_classes_by_scheme = {"https": _PublicHTTPSConnectionPool}


def push_session() -> requests.Session:
    session = requests.Session()
    session.trust_env = False  # a proxy would hide the address that is checked
    session.max_redirects = 0  # a redirect could lead past the check
    session.mount("https://", _PublicHTTPSAdapter())
    return session


def _shorten(text: str, limit: int) -> str:
    data = text.encode()
    if len(data) <= limit:
        return text
    return data[: limit - 3].decode(errors="ignore") + "…"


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
    data = json.dumps(
        {
            **message,
            "title": _shorten(message.get("title", ""), MAX_TITLE_BYTES),
            "body": _shorten(message.get("body", ""), MAX_BODY_BYTES),
        },
        ensure_ascii=False,
    )
    session = push_session()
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
                data=data,
                vapid_private_key=private_key,
                vapid_claims={"sub": settings.web_push_vapid_subject},
                ttl=TTL_SECONDS,
                timeout=TIMEOUT_SECONDS,
                requests_session=session,
            )
            delivered = True
        except Exception as exc:  # noqa: BLE001 - one bad device must not stop the others
            response = exc.response if isinstance(exc, WebPushException) else None
            if response is not None and response.status_code in (404, 410):
                # The browser has dropped the subscription, so it will never work again.
                db.delete(subscription)
            else:
                logger.warning("Web push failed for user %s: %s", user_id, exc)
    return delivered
