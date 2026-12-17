"""Reading an Eventory instance's settings and turning them into request headers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.integrations.eventory.protocol import set_headers


def fetch_token(api_url: str, token_endpoint: str, username: str, password: str) -> str:
    """Get an OAuth token for an instance. The implementation, with its outbound-request
    safety checks, still lives in the settings router and is looked up at call time."""
    from app.domain.settings import router as settings_router

    return settings_router._fetch_eventory_token(api_url, token_endpoint, username, password)


@dataclass(frozen=True)
class InstanceConnection:
    """The connection fields of one configured Eventory instance, stripped."""

    api_url: str
    api_key: str
    username: str
    password: str
    token_endpoint: str

    @classmethod
    def from_instance(cls, instance: dict[str, Any]) -> InstanceConnection:
        def field(name: str) -> str:
            return str(instance.get(name) or "").strip()

        return cls(
            api_url=field("api_url"),
            api_key=field("api_key"),
            username=field("username"),
            password=field("password"),
            token_endpoint=field("token_endpoint"),
        )

    def headers(self, *, content_type: bool = True) -> dict[str, str]:
        """Auth headers for a request. Raises when the token request fails."""
        oauth_token = ""
        if self.username and self.password:
            oauth_token = fetch_token(self.api_url, self.token_endpoint, self.username, self.password)
        headers = {"Accept": "application/json"}
        if content_type:
            headers["Content-Type"] = "application/json"
        set_headers(headers, oauth_token, self.api_key)
        return headers


def find_instance(db: Session, instance_id: str) -> dict[str, Any] | None:
    """The configured Eventory instance with this id, or None."""
    from app.domain.settings.models import AppSetting
    from app.domain.settings.router import INTEGRATIONS_KEY, _parse_integrations

    setting = db.scalar(select(AppSetting).where(AppSetting.key == INTEGRATIONS_KEY))
    parsed = _parse_integrations(setting.value_json or "{}" if setting else "{}")
    instances = parsed.get("eventory_instances", []) if isinstance(parsed, dict) else []
    if not isinstance(instances, list):
        return None
    return next(
        (i for i in instances if isinstance(i, dict) and str(i.get("id") or "").strip() == str(instance_id).strip()),
        None,
    )
