"""MQTT client service for communicating with ESPHome LED controllers."""

from __future__ import annotations

import json
import logging
import threading
import time
from typing import Any

import paho.mqtt.client as mqtt

from app.config import settings

logger = logging.getLogger(__name__)

_client: mqtt.Client | None = None
_lock = threading.Lock()
_status_cache: dict[str, dict[str, Any]] = {}


def _topic(suffix: str) -> str:
    return f"{settings.mqtt_topic_prefix}/{suffix}"


def get_client() -> mqtt.Client | None:
    return _client


def get_controller_status(controller_id: str) -> dict[str, Any] | None:
    return _status_cache.get(controller_id)


def get_all_statuses() -> dict[str, dict[str, Any]]:
    return dict(_status_cache)


def _on_connect(client: mqtt.Client, userdata: Any, flags: dict, rc: int, properties: Any = None) -> None:
    if rc == 0:
        logger.info("MQTT connected to %s:%s", settings.mqtt_broker_host, settings.mqtt_broker_port)
        # A controller's status is <prefix>/<controller>/status, or <prefix>/<warehouse>/<controller>/status
        # at a site with a warehouse id.
        for pattern in ("+/status", "+/+/status"):
            status_topic = _topic(pattern)
            client.subscribe(status_topic)
            logger.info("Subscribed to %s", status_topic)
    else:
        logger.error("MQTT connection failed with code %s", rc)


def _on_disconnect(client: mqtt.Client, userdata: Any, rc: int, properties: Any = None) -> None:
    logger.warning("MQTT disconnected (rc=%s), will auto-reconnect", rc)


def _on_message(client: mqtt.Client, userdata: Any, msg: mqtt.MQTTMessage) -> None:
    try:
        prefix = f"{settings.mqtt_topic_prefix}/"
        if msg.topic.startswith(prefix) and msg.topic.endswith("/status"):
            # Keyed as the publish side names the controller: "<controller>" or "<warehouse>/<controller>".
            controller_id = msg.topic[len(prefix):-len("/status")]
            payload = json.loads(msg.payload.decode())
            _status_cache[controller_id] = payload
            logger.debug("Status update from %s: %s", controller_id, payload.get("status"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        logger.warning("Failed to parse MQTT message on %s: %s", msg.topic, exc)


def start_mqtt_client() -> None:
    global _client
    if not settings.mqtt_enabled:
        logger.info("MQTT is disabled (MQTT_ENABLED=false)")
        return

    with _lock:
        if _client is not None:
            return

        client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=f"stockwire-backend-{int(time.time())}",
        )

        if settings.mqtt_username:
            client.username_pw_set(settings.mqtt_username, settings.mqtt_password)

        if settings.mqtt_tls:
            client.tls_set()

        client.on_connect = _on_connect
        client.on_disconnect = _on_disconnect
        client.on_message = _on_message

        client.reconnect_delay_set(min_delay=1, max_delay=30)

        try:
            client.connect(settings.mqtt_broker_host, settings.mqtt_broker_port, keepalive=60)
        except Exception as exc:
            logger.error("Failed to connect to MQTT broker: %s", exc)
            return

        client.loop_start()
        _client = client
        logger.info("MQTT client started")


def stop_mqtt_client() -> None:
    global _client
    with _lock:
        if _client is not None:
            _client.loop_stop()
            _client.disconnect()
            _client = None
            logger.info("MQTT client stopped")


def _publish_raw(controller_id: str, subtopic: str, payload: str) -> bool:
    if _client is None:
        logger.warning("MQTT client not connected, cannot publish to %s", controller_id)
        return False

    topic = _topic(f"{controller_id}/{subtopic}")
    try:
        info = _client.publish(topic, payload, qos=1)
        logger.info("Published %r to %s", payload, topic)
        return info.rc == mqtt.MQTT_ERR_SUCCESS
    except Exception as exc:
        logger.error("Failed to publish to %s: %s", topic, exc)
        return False


def bin_state_for(color: str | None, pattern: str | None) -> str:
    """Map a colour and pattern from the highlight endpoints to a bin state word.

    The firmware knows four states (see esp_home.py); any other colour is shown
    as orange.
    """
    colour = (color or "").upper()
    if colour == "#000000":
        return "off"
    if (pattern or "").lower() == "breathe":
        return "next"
    if colour == "#00FF00":
        return "return"
    return "later"


def publish_bin_state(controller_id: str, mapping_id: int, state: str) -> bool:
    return _publish_raw(controller_id, f"bin/{int(mapping_id)}", state)


def publish_clear(controller_id: str) -> bool:
    return _publish_raw(controller_id, "cmd", "clear")


def publish_identify(controller_id: str, color: str = "#FFFFFF", duration_seconds: int = 3) -> bool:
    # The firmware strobes white for a fixed three seconds; colour and duration are not sent.
    return _publish_raw(controller_id, "cmd", "identify")
