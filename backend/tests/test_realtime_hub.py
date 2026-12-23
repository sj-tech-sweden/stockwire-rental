import asyncio
import threading

from app.domain.realtime import events
from app.domain.realtime.hub import RealtimeHub


class FakeWebSocket:
    def __init__(self):
        self.messages = []

    async def accept(self):
        return None

    async def send_json(self, event):
        self.messages.append(event)


def test_broadcast_delivers_clean_event_to_local_sockets():
    hub = RealtimeHub()
    socket = FakeWebSocket()
    asyncio.run(hub.connect(socket))

    asyncio.run(hub.broadcast({"topic": "history.updated", "payload": {"id": 1}}))

    assert len(socket.messages) == 1
    assert socket.messages[0]["topic"] == "history.updated"
    assert "_origin" not in socket.messages[0]


def test_disconnect_removes_socket():
    hub = RealtimeHub()
    socket = FakeWebSocket()
    asyncio.run(hub.connect(socket))
    asyncio.run(hub.disconnect(socket))
    asyncio.run(hub.broadcast({"topic": "x", "payload": {}}))
    assert socket.messages == []


class StuckWebSocket(FakeWebSocket):
    """A phone on bad wifi: sends never complete."""

    def __init__(self):
        super().__init__()
        self.closed = False

    async def send_json(self, event):
        await asyncio.sleep(3600)

    async def close(self, code=1000):
        self.closed = True


def test_a_stuck_socket_does_not_hold_up_the_broadcast(monkeypatch):
    from app.domain.realtime import hub as hub_module

    monkeypatch.setattr(hub_module, "SEND_TIMEOUT_SECONDS", 0.05)
    hub = RealtimeHub()
    stuck, healthy = StuckWebSocket(), FakeWebSocket()
    asyncio.run(hub.connect(stuck))
    asyncio.run(hub.connect(healthy))

    async def run():
        loop = asyncio.get_running_loop()
        started = loop.time()
        await hub.broadcast({"topic": "inventory.scan", "payload": {}})
        return loop.time() - started

    elapsed = asyncio.run(run())

    assert elapsed < 1
    assert [m["topic"] for m in healthy.messages] == ["inventory.scan"]
    # The stuck socket is dropped and closed; the client reconnects on its own.
    assert stuck.closed is True
    asyncio.run(hub.broadcast({"topic": "next", "payload": {}}))
    assert [m["topic"] for m in healthy.messages] == ["inventory.scan", "next"]


def test_emitting_from_a_request_thread_never_waits_for_delivery(monkeypatch):
    import time

    import anyio

    from app.domain.realtime import events

    delivered = []

    async def slow_broadcast(event):
        await asyncio.sleep(0.5)
        delivered.append(event["topic"])

    monkeypatch.setattr(events.realtime_hub, "broadcast", slow_broadcast)

    async def main():
        def endpoint():
            started = time.monotonic()
            events.emit_realtime_event("jobs.updated", {"id": 1})
            return time.monotonic() - started

        elapsed = await anyio.to_thread.run_sync(endpoint)
        await asyncio.sleep(0.7)
        return elapsed

    elapsed = anyio.run(main)

    assert elapsed < 0.2
    assert delivered == ["jobs.updated"]


def test_an_event_from_a_background_thread_reaches_the_sockets(monkeypatch):
    hub = RealtimeHub()
    monkeypatch.setattr(events, "realtime_hub", hub)
    monkeypatch.setattr(hub, "_listen", lambda: asyncio.sleep(60))
    socket = FakeWebSocket()

    async def run():
        await hub.start_pubsub()
        await hub.connect(socket)
        thread = threading.Thread(target=events.emit_realtime_event, args=("settings.updated", {"entity": "fx_rates"}))
        thread.start()
        while not socket.messages:
            await asyncio.sleep(0.01)
        await hub.stop_pubsub()

    asyncio.run(asyncio.wait_for(run(), timeout=5))
    assert socket.messages[0]["payload"] == {"entity": "fx_rates"}
    # The app has stopped: nothing to send to, and no error.
    events.emit_realtime_event("settings.updated", {})
