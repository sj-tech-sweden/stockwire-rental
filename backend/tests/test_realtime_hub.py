import asyncio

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
