"""Room-scoped realtime delivery and the WebSocket heartbeat and subscription protocol."""
import asyncio
import json
from datetime import date

import pytest
from starlette.websockets import WebSocketDisconnect

from app.domain.jobs.models import Job
from app.domain.realtime.hub import RealtimeHub
from app.domain.warehouse.valkey import override_valkey
from tests.test_warehouse_packing import FakeValkey


class FakeWebSocket:
    def __init__(self):
        self.messages = []

    async def accept(self):
        return None

    async def send_json(self, event):
        self.messages.append(event)


def test_room_events_reach_only_subscribed_sockets():
    hub = RealtimeHub()
    in_room = FakeWebSocket()
    outside = FakeWebSocket()
    asyncio.run(hub.connect(in_room, {"job:7"}))
    asyncio.run(hub.connect(outside))

    asyncio.run(hub.broadcast({"topic": "packing.updated", "payload": {}, "rooms": ["job:7", "warehouse"]}))
    asyncio.run(hub.broadcast({"topic": "inventory.updated", "payload": {}}))

    assert [m["topic"] for m in in_room.messages] == ["packing.updated", "inventory.updated"]
    assert [m["topic"] for m in outside.messages] == ["inventory.updated"]


def test_subscribe_and_unsubscribe_change_delivery():
    hub = RealtimeHub()
    socket = FakeWebSocket()
    asyncio.run(hub.connect(socket))

    asyncio.run(hub.broadcast({"topic": "packing.updated", "payload": {}, "rooms": ["job:3"]}))
    assert socket.messages == []

    asyncio.run(hub.subscribe(socket, "job:3"))
    asyncio.run(hub.broadcast({"topic": "packing.updated", "payload": {}, "rooms": ["job:3"]}))
    assert len(socket.messages) == 1

    asyncio.run(hub.unsubscribe(socket, "job:3"))
    asyncio.run(hub.broadcast({"topic": "packing.updated", "payload": {}, "rooms": ["job:3"]}))
    assert len(socket.messages) == 1


def test_websocket_ping_and_room_subscription_over_a_display_token(client, db_session):
    override_valkey(FakeValkey())
    try:
        job = Job(job_code="WS-JOB", start_date=date(2026, 12, 10), end_date=date(2026, 12, 11), status="confirmed")
        db_session.add(job)
        db_session.commit()

        pairing = client.post("/api/v1/displays/pairings").json()
        display = client.post("/api/v1/displays/claim", json={"code": pairing["code"], "name": "Socket TV"}).json()
        token = client.get(
            f"/api/v1/displays/pairings/{pairing['pairing_id']}", params={"secret": pairing["secret"]}
        ).json()["token"]
        client.put(f"/api/v1/displays/{display['id']}", json={"mode": "packing", "job_id": job.id})

        with client.websocket_connect(f"/api/v1/realtime/ws?token={token}") as websocket:
            websocket.send_text(json.dumps({"type": "ping"}))
            assert websocket.receive_json() == {"type": "pong"}

            websocket.send_text(json.dumps({"type": "subscribe", "room": f"job:{job.id}"}))
            assert websocket.receive_json() == {"type": "subscribed", "room": f"job:{job.id}"}

            # A display may not listen to jobs it is not assigned to.
            websocket.send_text(json.dumps({"type": "subscribe", "room": "job:999"}))
            assert websocket.receive_json() == {"type": "denied", "room": "job:999"}

            websocket.send_text(json.dumps({"type": "subscribe", "room": "not a room"}))
            websocket.send_text(json.dumps({"type": "ping"}))
            assert websocket.receive_json() == {"type": "pong"}

        assert display["id"]
    finally:
        override_valkey(None)


def test_revoking_a_display_closes_its_open_socket(client, db_session):
    override_valkey(FakeValkey())
    try:
        pairing = client.post("/api/v1/displays/pairings").json()
        display = client.post("/api/v1/displays/claim", json={"code": pairing["code"], "name": "Open"}).json()
        token = client.get(
            f"/api/v1/displays/pairings/{pairing['pairing_id']}", params={"secret": pairing["secret"]}
        ).json()["token"]

        with client.websocket_connect(f"/api/v1/realtime/ws?token={token}") as websocket:
            websocket.send_text(json.dumps({"type": "ping"}))
            assert websocket.receive_json() == {"type": "pong"}
            client.delete(f"/api/v1/displays/{display['id']}")
            # The revoke event reaches the display's own room first.
            assert websocket.receive_json()["payload"]["action"] == "revoke"
            websocket.send_text(json.dumps({"type": "ping"}))
            with pytest.raises(WebSocketDisconnect):
                websocket.receive_json()
    finally:
        override_valkey(None)


def test_websocket_rejects_a_revoked_display_token(client, db_session):
    override_valkey(FakeValkey())
    try:
        pairing = client.post("/api/v1/displays/pairings").json()
        display = client.post("/api/v1/displays/claim", json={"code": pairing["code"], "name": "Gone"}).json()
        token = client.get(
            f"/api/v1/displays/pairings/{pairing['pairing_id']}", params={"secret": pairing["secret"]}
        ).json()["token"]
        client.delete(f"/api/v1/displays/{display['id']}")

        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect(f"/api/v1/realtime/ws?token={token}") as websocket:
                websocket.receive_json()
    finally:
        override_valkey(None)
